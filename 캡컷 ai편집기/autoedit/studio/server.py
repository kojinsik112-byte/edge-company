"""엣지 스튜디오 — 자동 편집기 화면 프로그램 (로컬 웹 서버 + 앱 창).

영상은 이 PC 안에서만 처리된다. 브라우저(Edge)를 '앱 모드' 창으로 띄워 일반 프로그램처럼 보인다.

흐름: 영상 끌어다 놓기 → 분석(컷·자막·AI 오타교정) → 자막 편집(글자·띄어쓰기·줄바꿈·
위치·정렬·강조·효과음) → 스타일 고르기 → 완성본(본편+숏츠+썸네일) 만들기.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import shutil
from contextlib import contextmanager
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import ffmpeg as ff
from ..config import Config, DEFAULT_VOCAB
from ..utils import logger

HERE = Path(__file__).resolve().parent
APP_ROOT = HERE.parent.parent  # 캡컷 ai편집기/
PORT = int(os.environ.get("EDGE_STUDIO_PORT", "8817"))


def _code_version() -> str:
    """프로그램 파일이 바뀌면 달라지는 버전 표식 (업데이트 감지용)."""
    import hashlib

    h = hashlib.md5()
    for f in sorted((HERE.parent).rglob("*.py")) + [HERE / "index.html"]:
        try:
            h.update(f"{f.name}:{f.stat().st_mtime_ns}".encode())
        except OSError:
            pass
    return h.hexdigest()[:10]


APP_VERSION = _code_version()


# ───────────────────────────── 경로 ─────────────────────────────


def _desktop() -> Path:
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
        ) as k:
            return Path(winreg.QueryValueEx(k, "Desktop")[0])
    except Exception:  # noqa: BLE001
        return Path.home() / "Desktop"


OUT_ROOT = _desktop() / "캡컷_완성본"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "EdgeStudio"
UPLOADS = DATA_DIR / "uploads"
PREVIEWS = DATA_DIR / "previews"
SETTINGS_FILE = DATA_DIR / "settings.json"
PROJECTS_DIR = DATA_DIR / "projects"   # 작업 파일(_clean/_source/_project.json/자막) — 회장 눈에 안 보이는 곳
EXTRAS_SUFFIX = "_추가자료"              # 바탕화면: <이름>.mp4 한 개 + <이름>_추가자료/ (숏츠·썸네일·업로드 정보)
INFLIGHT_FILE = DATA_DIR / "inflight.json"  # 돌다가 끊긴 분석(앱 종료·정전) 을 엔진이 다시 뜰 때 이어서 돌리기 위한 표식
for _d in (UPLOADS, PREVIEWS, PROJECTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# 엣지컴퍼니 로고는 studio/brand/ 에 같이 들고 다닌다. 서버를 띄우는 방식(바로가기·Claude 앱)에 따라
# LOCALAPPDATA 가 다른 폴더로 잡혀도 로고가 항상 있도록 서버가 보는 DATA_DIR/brand 에 채워 넣는다.
BUNDLED_BRAND = HERE / "brand"
(DATA_DIR / "brand").mkdir(parents=True, exist_ok=True)
from .. import brands as _brands  # noqa: E402

_brands.set_store(DATA_DIR / "brands.json", DATA_DIR / "brand")
for _f in BUNDLED_BRAND.glob("*.png"):
    if not (DATA_DIR / "brand" / _f.name).exists():
        shutil.copy2(_f, DATA_DIR / "brand" / _f.name)


def _brand_file(name: str) -> Path:
    """로고 파일 경로 — DATA_DIR/brand 에 없으면 studio/brand 의 기본 로고."""
    p = DATA_DIR / "brand" / Path(name).name
    return p if p.exists() else BUNDLED_BRAND / Path(name).name


def _safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "영상"
    return name[:80]


def _allowed(p: Path) -> bool:
    """결과·설정·임시 폴더 아래 파일만 내준다.

    절대경로와 resolve() 경로를 둘 다 비교한다 — 샌드박스(MSIX 등)가 %LOCALAPPDATA% 를 다른 실제 경로로
    돌려놓으면 resolve() 한 파일 경로와 폴더 경로가 서로 다르게 나오기 때문.
    """
    def forms(x: Path) -> set:
        out = {str(x.absolute()).lower().rstrip("\\")}
        try:
            out.add(str(x.resolve()).lower().rstrip("\\"))
        except Exception:  # noqa: BLE001
            pass
        return out

    roots = [OUT_ROOT, DATA_DIR, Path(os.environ.get("TEMP", DATA_DIR))]
    root_forms = {r for root in roots for r in forms(root)}
    return any(c.startswith(r + "\\") or c == r for c in forms(p) for r in root_forms)


# ───────────────────────────── 설정 저장 ─────────────────────────────

DEFAULT_SETTINGS: Dict[str, Any] = {
    "cut": "none",            # none / gentle / normal / strong — 기본은 자르지 않음
    "accuracy": "small",      # base / small / medium
    "smart_edit": False,
    "ai_typo_fix": True,
    "vocab": list(DEFAULT_VOCAB),
    "style": "pop",
    "pos": "bottom",
    "align": "center",
    "scale": 100,
    "offset": 0,
    "shorts": 0,
    "shorts_subs": True,
    "channel": "edge",       # 채널 프리셋 edge / acro
    "onboarded": False,      # 첫 실행 안내를 끝냈는지
    "bgm": False,
    "bgm_choice": "",  # mood:<분위기> / file:<내 음악> / ""
    "genre": "promo",
    "color_fix": False,
    "stabilize": False,
    "punch_zoom": False,
    "auto_emph": True,
    "anim": "auto",
    "speed": 1.0,
    "short_frame": "auto",
    "wm_on": True,
    "wm_path": str(DATA_DIR / "brand" / "edge_logo_gold.png"),
    "wm_white": False,
    "wm_pos": "top-right",
    "wm_size": 11,
    "wm_opacity": 0.85,
    "auto_products": False,
    "broll_on": False,
    "broll_dir": "",          # B롤 라이브러리 폴더 (하위 폴더 이름 = 키워드)
    "broll_density": "normal",  # few / normal / many
    "privacy_faces": False,   # 얼굴 자동 가리기 (촬영자 제외)
    "privacy_plates": False,  # 차량 번호판 자동 가리기
    "privacy_keep_main": True,
    "privacy_mode": "blur",   # blur / pixel
    "cards_numbers": True,    # 숫자 인포카드
    "cards_chapters": True,   # 챕터 소제목 카드
    "bleep_on": False,        # 비속어 삐
    "bleep_level": "strong",  # strong(강한 욕만) / all(비속어까지)
    "bleep_mode": "beep",     # beep / mute
    "translate_langs": [],    # 번역 자막 언어 (en/ja/zh/vi/es/id/th)
    "translate_bilingual": "",  # 화면에 같이 굽는 언어 ("" = SRT 만)
    "card_opening": False,
    "card_ending": False,
    "card_theme": "blur",
    "card_title": "",
    "card_subtitle": "",
    "card_company": "엣지컴퍼니",
    "card_phone": "",
    "card_site": "",
    "card_message": "박람회에서 뵙겠습니다",
    "card_logo": str(DATA_DIR / "brand" / "edge_logo_gold.png"),
    "card_qr": "",
    "auto_sfx": False,
    "auto_zoom": False,       # 자동 강조 때 화면도 확대 (기본 끔 — 자주 움직이면 정신없다)
    "auto_highlight": 2,      # 자동 강조 0=끔 1=조금 2=보통 3=많이 (새 영상 분석이 끝나면 한 번 넣는다)
    "sfx_volume": 0.5,
    "sfx_level": 0,
    "bgm_level": 0,
    "master": True,
}


def load_settings() -> Dict[str, Any]:
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig")))  # BOM 이 붙어도 읽는다
    except Exception:  # noqa: BLE001
        pass
    return s


def save_settings(upd: Dict[str, Any]) -> Dict[str, Any]:
    s = load_settings()
    s.update({k: v for k, v in upd.items() if k in DEFAULT_SETTINGS})
    SETTINGS_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return s


def has_api_key() -> bool:
    from ..config import SmartEditConfig
    from ..smart_edit import _resolve_api_key

    return bool(_resolve_api_key(SmartEditConfig()))


def build_config(opts: Dict[str, Any]) -> Config:
    cfg_path = APP_ROOT / "config.yaml"
    cfg = Config.load(cfg_path if cfg_path.exists() else None)
    cut = opts.get("cut", "normal")
    from ..cutpoints import profile as _cut_profile

    prof = _cut_profile(cut if cut != "none" else "normal")
    cfg.silence.enabled = cut != "none"  # 안 자름 = 자막·효과음만
    cfg.silence.level = prof.key
    cfg.silence.speech_pad, cfg.silence.bridge_gap = prof.pad, prof.bridge_gap
    cfg.subtitle.model = opts.get("accuracy", "small")
    cfg.subtitle.ai_typo_fix = bool(opts.get("ai_typo_fix", True))
    cfg.subtitle.vocab = [v for v in opts.get("vocab", DEFAULT_VOCAB) if str(v).strip()]
    cfg.smart_edit.enabled = bool(opts.get("smart_edit", True))
    style = opts.get("style", "pop")
    cfg.subtitle.burn_in = style != "none"
    cfg.subtitle.style = style if style != "none" else "pop"
    cfg.subtitle.pos = opts.get("pos", "bottom")
    cfg.subtitle.align = opts.get("align", "center")
    cfg.subtitle.scale = int(opts.get("scale", 100))
    cfg.subtitle.offset = float(opts.get("offset", 0))
    cfg.subtitle.auto_sfx = bool(opts.get("auto_sfx", True))
    cfg.subtitle.sfx_volume = float(opts.get("sfx_volume", 0.5))
    cfg.subtitle.sfx_gain_db = float(opts.get("sfx_level", 0) or 0)   # -6 작게 / 0 보통 / +4 크게
    cfg.branding.bgm_gain_db = float(opts.get("bgm_level", 0) or 0)   # -4 조용히 / 0 보통 / +3 크게
    cfg.audio.master = bool(opts.get("master", True))
    cfg.subtitle.punch_zoom = bool(opts.get("punch_zoom", False))
    cfg.subtitle.auto_emph = bool(opts.get("auto_emph", False))
    cfg.subtitle.anim = opts.get("anim", "auto") or "auto"
    cfg.video.color = bool(opts.get("color_fix", True))
    cfg.video.stabilize = bool(opts.get("stabilize", False))
    cfg.output.speed = float(opts.get("speed", 1.0) or 1.0)
    cfg.shorts.frame = opts.get("short_frame", "auto")
    wm = cfg.watermark
    wm.enabled = bool(opts.get("wm_on"))
    wm.path = opts.get("wm_path", "")
    if wm.path and not Path(wm.path).exists():  # 다른 데이터 폴더에서 저장된 경로 → 같은 이름의 로고로
        wm.path = str(_brand_file(wm.path))
    if opts.get("wm_white") and wm.path:  # 어두운 영상용 흰색 로고
        w = Path(wm.path).with_name(Path(wm.path).stem + "_white.png")
        if w.exists():
            wm.path = str(w)
    wm.pos = opts.get("wm_pos", "top-right")
    wm.size = float(opts.get("wm_size", 11))
    wm.opacity = float(opts.get("wm_opacity", 0.85))
    cc = cfg.cards
    cc.opening, cc.ending = bool(opts.get("card_opening")), bool(opts.get("card_ending"))
    cc.theme = opts.get("card_theme", "blur")
    cc.title, cc.subtitle = opts.get("card_title", ""), opts.get("card_subtitle", "")
    cc.company, cc.phone = opts.get("card_company", "엣지컴퍼니"), opts.get("card_phone", "")
    cc.site, cc.message = opts.get("card_site", ""), opts.get("card_message", "")
    cc.logo, cc.qr = opts.get("card_logo", ""), opts.get("card_qr", "")
    if cc.logo and not Path(cc.logo).exists():
        cc.logo = str(_brand_file(cc.logo))
    # B롤 자동 삽입 — 내 사진·영상 라이브러리 폴더 (AI 생성 없음)
    br = cfg.broll
    br.enabled = bool(opts.get("broll_on")) and bool(opts.get("broll_dir"))
    br.dir = str(opts.get("broll_dir", "") or "")
    br.min_gap = {"few": 20.0, "normal": 10.0, "many": 5.0}.get(str(opts.get("broll_density", "normal")), 10.0)
    br.max_per_min = {"few": 2.0, "normal": 3.0, "many": 6.0}.get(str(opts.get("broll_density", "normal")), 3.0)
    br.skip = [str(x) for x in (opts.get("broll_skip") or []) if x]
    # 얼굴·번호판 가리기 / 인포카드 (트랙·카드별 선택은 프로젝트에 저장 → _run_render 가 넣는다)
    pv = cfg.privacy
    pv.faces, pv.plates = bool(opts.get("privacy_faces")), bool(opts.get("privacy_plates"))
    pv.keep_main = bool(opts.get("privacy_keep_main", True))
    pv.mode = "pixel" if opts.get("privacy_mode") == "pixel" else "blur"
    ic = cfg.infocards
    ic.numbers, ic.chapters = bool(opts.get("cards_numbers", True)), bool(opts.get("cards_chapters", True))
    # 비속어 삐 / 번역 자막 (자리별 선택·고친 번역은 프로젝트에 저장 → _run_render 가 넣는다)
    from ..translate import LANGS as _LANGS

    bl = cfg.bleep
    bl.enabled = bool(opts.get("bleep_on"))
    bl.level = "all" if opts.get("bleep_level") == "all" else "strong"
    bl.mode = "mute" if opts.get("bleep_mode") == "mute" else "beep"
    tc = cfg.translate
    tc.langs = [str(x) for x in (opts.get("translate_langs") or []) if str(x) in _LANGS]
    tc.bilingual = str(opts.get("translate_bilingual") or "")
    if tc.bilingual not in tc.langs:
        tc.bilingual = ""
    n = int(opts.get("shorts", 3))
    cfg.shorts.enabled = n > 0
    cfg.shorts.count = max(1, n)
    cfg.shorts.burn_subtitles = bool(opts.get("shorts_subs", True)) and style != "none"
    # 채널 프리셋 — 썸네일 칩·포인트색, 기본 해시태그, 명함 회사명, 로고(지정 안 했을 때)
    from ..channels import get as _channel

    ch = _channel(str(opts.get("channel", "edge")))
    cfg.thumbnail.chip, cfg.thumbnail.accent = ch.chip, ch.accent
    cfg.infocards.accent = ch.accent or cfg.infocards.accent
    cfg.metadata.brand_tags, cfg.metadata.channel_name = list(ch.tags), ch.name
    # 브랜드 키트가 명함·오프닝/엔딩·로고의 기본값 (2.0 화면은 이걸로 관리한다)
    # (2.0 화면에는 명함 입력칸이 따로 없다 — 브랜드 키트가 정답. 예전 설정 파일의 card_* 값은 무시)
    cc.company, cc.phone, cc.site, cc.message = ch.company, ch.phone, ch.site, ch.message
    cc.theme = ch.card_theme or cc.theme
    cc.opening, cc.ending = bool(ch.card_opening), bool(ch.card_ending)
    logo = _brands.asset_path(ch.logo, BUNDLED_BRAND)
    if logo:
        cc.logo = str(logo)
        wm.enabled = bool(ch.wm_on)
        wm.path, wm.pos, wm.size = str(logo), ch.wm_pos or wm.pos, float(ch.wm_size or wm.size)
    else:
        wm.enabled = False
    intro = _brands.asset_path(ch.intro, BUNDLED_BRAND)
    outro = _brands.asset_path(ch.outro, BUNDLED_BRAND)
    if intro:
        cfg.branding.intro = str(intro)
    if outro:
        cfg.branding.outro = str(outro)
    if wm.enabled and not wm.path:
        wm.path = str(_brand_file(ch.logo))
    cfg.branding.enabled = True
    from ..bgm import resolve as bgm_resolve

    track = bgm_resolve(str(opts.get("bgm_choice") or ""), APP_ROOT / "assets") if opts.get("bgm", True) else None
    cfg.branding.bgm = str(track) if track else None
    return cfg


# ───────────────────────────── 작업(Job) ─────────────────────────────

ANALYZE_STEPS = [
    ("prep", "영상 준비 · 음질 개선"),
    ("asr", "음성 인식 (자막 받아쓰기)"),
    ("smart", "AI 편집 판단 (반복·잡담 찾기)"),
    ("cut", "전문가 컷 (호흡·더듬·반복 정리)"),
    ("typo", "AI 오타 교정 · 핵심 단어"),
]
RENDER_STEPS = [
    ("privacy", "얼굴·번호판 가리기"),
    ("bleep", "비속어 삐"),
    ("trans", "번역 자막"),
    ("look", "인물 보정 · 화면 꾸미기"),
    ("burn", "자막 · 카드 입히기"),
    ("sfx", "효과음"),
    ("shorts", "숏츠 만들기"),
    ("bgm", "배경음악 더킹"),
    ("brand", "인트로 · 아웃트로"),
    ("master", "음량 마감 (-16 LUFS)"),
    ("meta", "제목 · 설명 · 태그"),
    ("thumb", "썸네일 3안"),
]


class Job:
    def __init__(self, src: Path, name: str):
        self.id = uuid.uuid4().hex[:10]
        self.src = src
        self.name = name
        self.out_dir = PROJECTS_DIR / name
        self.stage = "ready"       # ready / analyzing / review / rendering / done / error
        self.steps: List[Dict[str, Any]] = []
        self.step_key = ""
        self.progress = 0.0
        self.detail = ""
        self.error = ""
        self.log: List[str] = []
        self.started = 0.0
        self.clean_video: Optional[Path] = None
        self.captions: List[Dict[str, Any]] = []
        self.keywords: List[str] = []
        self.overlays: List[Dict[str, Any]] = []  # 로고·스티커
        self.cut: Optional[Dict[str, Any]] = None  # 컷 타임라인 {source, keep, total}
        self.result: Dict[str, Any] = {}
        self.duration = 0.0
        self.poster: Optional[Path] = None
        # 2.2 — 프로젝트별 선택 (설정이 아니라 이 영상에만 해당)
        self.cards_titles: Dict[str, str] = {}   # 챕터 id → 제목 (AI 가 지은 것 / 사람이 고친 것)
        self.cards_skip: List[str] = []          # 뺀 카드 id
        self.privacy_skip: List[str] = []        # '안 가림'으로 바꾼 트랙 id
        self.privacy_scan: Dict[str, Any] = {"state": "idle", "pct": 0, "error": ""}
        # 2.3 — 비속어 삐 자리 선택 · 추가 단어 · 사람이 고친 번역
        self.bleep_skip: List[str] = []
        self.bleep_words: List[str] = []
        self.trans_edits: Dict[str, Dict[str, str]] = {}
        # 2.4 — 직접 넣은 줌·사진·글자·효과음(at = 원본 시간), 인물 보정·색감, 화면 크기
        self.items: List[Dict[str, Any]] = []
        self.look: Dict[str, float] = {}
        self.canvas: Dict[str, Any] = {}
        self.look_state: Dict[str, Any] = {"state": "idle", "pct": 0, "error": ""}
        self.translate_state: Dict[str, Any] = {"state": "idle", "pct": 0, "error": "", "langs": []}

    def extras(self) -> Dict[str, Any]:
        return {"cards_titles": self.cards_titles, "cards_skip": self.cards_skip, "privacy_skip": self.privacy_skip,
                "bleep_skip": self.bleep_skip, "bleep_words": self.bleep_words, "trans_edits": self.trans_edits,
                "items": self.items, "look": self.look, "canvas": self.canvas}

    def edit_items(self) -> List[Dict[str, Any]]:
        """직접 넣은 것들을 편집본 시간으로 (잘려 나간 자리에 있던 것은 뺀다)."""
        from ..timeline import to_edit

        if not self.cut:
            return [dict(i) for i in self.items]
        keep = [(float(a), float(b)) for a, b in self.cut["keep"]]
        out = []
        for i in self.items:
            t = to_edit(float(i.get("at") or 0), keep)
            if t is not None:
                out.append({**i, "at": t})
        return out

    def public(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "stage": self.stage,
            "steps": self.steps,
            "step": self.step_key,
            "progress": round(self.progress, 1),
            "detail": self.detail,
            "error": self.error,
            "log": self.log[-60:],
            "elapsed": round(time.time() - self.started, 1) if self.started else 0,
            "clean_video": str(self.clean_video) if self.clean_video else None,
            "out_dir": str(self.out_dir),
            "result": self.result,
            "duration": self.duration,
            "poster": str(self.poster) if self.poster else None,
            "n_captions": len(self.captions),
        }

    # 단계 표시
    def set_steps(self, steps):
        self.steps = [{"key": k, "label": l, "state": "wait"} for k, l in steps]

    def enter(self, key: str, progress: float):
        found = False
        for s in self.steps:
            if s["key"] == key:
                s["state"] = "run"
                found = True
            elif not found and s["state"] in ("wait", "run"):
                s["state"] = "done"
        self.step_key = key
        self.progress = max(self.progress, progress)

    def finish_steps(self):
        for s in self.steps:
            if s["state"] in ("run", "wait"):
                s["state"] = "done" if s["state"] == "run" else "skip"


JOBS: Dict[str, Job] = {}
WORK_LOCK = threading.Lock()  # 한 번에 한 작업 (CPU를 다 쓰므로)
ACTIVE_JOB: Optional["Job"] = None  # 지금 WORK_LOCK 을 쥐고 도는 작업 (화면이 '무슨 작업 중인지' 보여주려고)


@contextmanager
def _working(job: "Job"):
    global ACTIVE_JOB
    with WORK_LOCK:
        ACTIVE_JOB = job
        try:
            yield
        finally:
            ACTIVE_JOB = None


def _busy_json() -> Dict[str, Any]:
    return {"error": "다른 작업이 진행 중입니다", "busy": ACTIVE_JOB.public() if ACTIVE_JOB else None}


class JobLog(logging.Handler):
    """파이프라인 로그 → 화면 진행 단계·퍼센트."""

    ANALYZE = [
        (r"음질|입력 영상|화면 밝기|손떨림", "prep", 3),
        (r"Whisper 모델|음성 분석|음성 인식 시작", "asr", 8),
        (r"AI 스마트 편집", "smart", 48),
        (r"전문가 컷|과감한 컷|무음 구간", "cut", 55),
        (r"오타 교정|메타데이터", "typo", 85),
    ]
    RENDER = [
        (r"가리기 스캔|가리기 적용|가리기: 가릴 대상 없음", "privacy", 1),
        (r"비속어", "bleep", 2),
        (r"번역 자막|번역 모델|번역 .* \d+줄", "trans", 3),
        (r"인물 보정|화면 꾸미기", "look", 4),
        (r"자막 번인|인포카드|카드만 굽기", "burn", 5),
        (r"효과음", "sfx", 35),
        (r"숏츠", "shorts", 40),
        (r"배경음악 더킹", "bgm", 72),
        (r"인트로|브랜딩|BGM", "brand", 78),
        (r"음량 마감", "master", 86),
        (r"업로드 정보", "meta", 91),
        (r"썸네일", "thumb", 93),
    ]

    def __init__(self, job: Job, table):
        super().__init__(logging.INFO)
        self.job, self.table = job, table

    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            return
        j = self.job
        j.log.append(time.strftime("%H:%M:%S ") + msg)
        j.log = j.log[-300:]
        for pat, key, pct in self.table:
            if re.search(pat, msg):
                if j.step_key != key:
                    j.detail = ""
                j.enter(key, pct)
                break
        m = re.search(r"자막 인식 중\.\.\. (\d+)%", msg)
        if m:
            j.progress = max(j.progress, 8 + int(m.group(1)) * 0.38)
            j.detail = f"받아쓰기 {m.group(1)}%"
        m = re.search(r"숏츠 (\d+)/(\d+) 생성", msg)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            j.progress = max(j.progress, 40 + 35 * (a - 1) / max(b, 1))
            j.detail = f"숏츠 {a}/{b}"


def _attach(job: Job, table) -> JobLog:
    h = JobLog(job, table)
    logger.addHandler(h)
    logger.setLevel(logging.INFO)

    def hook(sec: float):
        if job.duration:
            label = getattr(ff, "PROGRESS_LABEL", "인코딩") or "인코딩"
            job.detail = f"{label} {int(sec // 60)}:{int(sec % 60):02d} / {int(job.duration // 60)}:{int(job.duration % 60):02d}"

    ff.PROGRESS_HOOK = hook
    return h


def _detach(h: JobLog):
    logger.removeHandler(h)
    ff.PROGRESS_HOOK = None


def mark_inflight(job: Job, opts: Dict[str, Any], attempts: int = 0) -> None:
    """분석 시작 표식. 끝나면(성공·실패 모두) 지운다. 엔진이 중간에 죽으면 남아 있어 resume_inflight 가 이어받는다."""
    try:
        INFLIGHT_FILE.write_text(json.dumps({"src": str(job.src), "options": opts, "attempts": attempts,
                                             "started": time.time()}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def clear_inflight() -> None:
    try:
        INFLIGHT_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def resume_inflight(make_job) -> Optional[Job]:
    """엔진 시작 때 끊긴 분석이 있으면 같은 설정으로 처음부터 다시 돌린다 (최대 2번까지만 — 분석 자체가 엔진을 죽이는 경우 무한 반복 방지)."""
    if not INFLIGHT_FILE.exists():
        return None
    try:
        info = json.loads(INFLIGHT_FILE.read_text(encoding="utf-8-sig"))
        src = Path(info.get("src", ""))
        attempts = int(info.get("attempts", 0)) + 1
    except Exception:  # noqa: BLE001
        clear_inflight()
        return None
    if attempts > 2 or not src.exists():
        clear_inflight()
        return None
    job = make_job(src)
    opts = {**load_settings(), **(info.get("options") or {})}
    job.stage, job.error, job.progress = "analyzing", "", 0
    job.log.append(time.strftime("%H:%M:%S ") + f"이전에 끊긴 분석을 이어서 시작합니다 ({attempts}번째)")
    mark_inflight(job, info.get("options") or {}, attempts)
    threading.Thread(target=_run_analyze, args=(job, opts), daemon=True).start()
    return job


def _run_analyze(job: Job, opts: Dict[str, Any]):
    from ..pipeline import process

    with _working(job):
        job.stage, job.started, job.progress, job.error = "analyzing", time.time(), 0, ""
        job.set_steps(ANALYZE_STEPS)
        h = _attach(job, JobLog.ANALYZE)
        try:
            cfg = build_config(opts)
            if re.search(r"[가-힣A-Za-z]{2,}", job.name) and job.name not in cfg.subtitle.vocab:
                cfg.subtitle.vocab = list(cfg.subtitle.vocab) + [job.name]  # 예: 영주자이시그니처
            if not has_api_key():
                cfg.smart_edit.enabled = False
                cfg.subtitle.ai_typo_fix = False
            job.out_dir.mkdir(parents=True, exist_ok=True)
            res = process(job.src, job.out_dir, cfg, assets_dir=APP_ROOT / "assets", review=True)
            job.clean_video = res.clean_video
            from ..transcribe import captions_from_json

            if res.captions_json and res.captions_json.exists():
                job.captions = json.loads(res.captions_json.read_text(encoding="utf-8"))
            job.keywords = sorted(res.keywords)
            job.cut = res.cut
            job.duration = ff.probe_duration(res.clean_video) if res.clean_video else 0
            # 챕터 소제목 — API 키가 있으면 분석 때 한 번만 AI 가 짓는다 (없으면 규칙 제목, 편집실에서 고칠 수 있음)
            if job.captions and cfg.smart_edit.enabled:
                try:
                    from ..infocards import ai_chapter_titles

                    job.cards_titles = ai_chapter_titles(captions_from_json(job.captions), job.duration, cfg.smart_edit)
                except Exception as exc:  # noqa: BLE001
                    logger.info("AI 챕터 제목 건너뜀: %s", exc)
            _save_project(job)
            job.finish_steps()
            job.progress = 100
            job.stage = "review"
            job.detail = ""
        except Exception as exc:  # noqa: BLE001
            job.stage, job.error = "error", f"{exc}"
            job.log.append(traceback.format_exc())
        finally:
            clear_inflight()
            _detach(h)


def _run_render(job: Job, opts: Dict[str, Any]):
    from ..pipeline import render_final
    from ..transcribe import captions_from_json

    with _working(job):
        job.stage, job.started, job.progress, job.error = "rendering", time.time(), 0, ""
        job.result = {}
        job.set_steps(RENDER_STEPS)
        h = _attach(job, JobLog.RENDER)
        try:
            cfg = build_config(opts)
            cfg.privacy.store = str(job.out_dir)
            cfg.privacy.skip = list(job.privacy_skip)
            cfg.fx.items, cfg.fx.look, cfg.fx.canvas = job.edit_items(), dict(job.look), dict(job.canvas)
            cfg.fx.store = str(job.out_dir)
            if job.canvas.get("speed"):
                cfg.output.speed = float(job.canvas["speed"])
            cfg.infocards.skip = list(job.cards_skip)
            cfg.infocards.titles = dict(job.cards_titles)
            cfg.bleep.skip = list(job.bleep_skip)
            cfg.bleep.words = list(job.bleep_words)
            cfg.translate.store = str(job.out_dir)
            cfg.translate.edits = {k: dict(v) for k, v in job.trans_edits.items()}
            caps = captions_from_json(job.captions)
            res = render_final(
                job.clean_video, caps, job.out_dir, cfg,
                keywords=set(job.keywords), assets_dir=APP_ROOT / "assets",
                overlays=job.overlays,
            )
            job.finish_steps()
            job.progress = 100
            job.result = {
                "final": str(res.final_video) if res.final_video else None,
                "shorts": [str(s) for s in res.shorts],
                "shorts_info": res.shorts_info,
                "thumbnail": str(res.thumbnail) if res.thumbnail else None,
                "thumbnails": [str(t) for t in res.thumbnails],
                "srt": str(res.srt) if res.srt else None,
                "steps": res.steps,
                "audio": res.audio,
                "upload": res.meta,
                "channel": str(opts.get("channel", "edge")),
                "broll": res.broll,
                "privacy": res.privacy,
                "cards": res.cards,
                "bleep": res.bleep,
                "translations": res.translations,
            }
            meta = job.out_dir / f"{job.name}_업로드정보.txt"
            if meta.exists():
                job.result["meta"] = meta.read_text(encoding="utf-8")[:4000]
            _deliver(job)
            job.stage = "done"
            job.detail = ""
        except Exception as exc:  # noqa: BLE001
            job.stage, job.error = "error", f"{exc}"
            job.log.append(traceback.format_exc())
        finally:
            _detach(h)


def _run_privacy_scan(job: Job, faces: bool, plates: bool):
    """편집실 '스캔' 버튼 — 얼굴·번호판을 찾아 트랙 목록을 만든다 (렌더와 같은 WORK_LOCK, 한 번에 하나)."""
    from .. import privacy

    with _working(job):
        job.privacy_scan = {"state": "running", "pct": 0, "error": ""}
        try:
            if not job.clean_video or not Path(job.clean_video).exists():
                raise RuntimeError("분석이 끝난 영상이 없어요")

            def prog(p: float):
                job.privacy_scan["pct"] = int(p * 100)

            privacy.scan(Path(job.clean_video), job.out_dir, faces=faces, plates=plates, progress=prog)
            job.privacy_scan = {"state": "done", "pct": 100, "error": ""}
        except Exception as exc:  # noqa: BLE001
            job.privacy_scan = {"state": "error", "pct": 0, "error": f"{exc}"}
            job.log.append(traceback.format_exc())


LOOK_CANCEL: Dict[str, bool] = {}


PROXY_SIDE = 1920
PROXY_LOCK = threading.Lock()


def proxy_state(job: Job) -> Dict[str, Any]:
    """편집실에서 끊기지 않게 틀 가벼운 영상. 4K 는 1920 으로 줄인다 — 완성본은 언제나 원본 화질로 만든다."""
    from ..privacy import scan_key

    if not job.clean_video or not Path(job.clean_video).exists():
        return {"state": "none"}
    src = Path(job.clean_video)
    key = scan_key(src)
    cur = getattr(job, "proxy", None)
    if cur and cur["key"] == key and (cur["state"] != "done" or not cur["file"] or Path(cur["file"]).exists()):
        return cur
    w, h = ff.probe_dimensions(src) or (0, 0)
    if max(w, h) <= PROXY_SIDE + 100:
        job.proxy = {"state": "done", "key": key, "file": "", "w": w, "h": h}      # 이미 가볍다
        return job.proxy
    import hashlib

    out = job.out_dir / f"_view_{hashlib.sha1(key.encode()).hexdigest()[:12]}.mp4"
    job.proxy = {"state": "done" if out.exists() else "running", "key": key, "file": str(out), "w": w, "h": h}
    if not out.exists():
        threading.Thread(target=_run_proxy, args=(job, src, out, job.proxy), daemon=True).start()
    return job.proxy


def _run_proxy(job: Job, src: Path, out: Path, state: Dict[str, Any]):
    import subprocess

    tmp = out.with_suffix(".part.mp4")
    try:
        with PROXY_LOCK:
            ff.ensure_ffmpeg()
            cfg = build_config(load_settings()).output
            side = f"scale='if(gte(iw,ih),{PROXY_SIDE},-2)':'if(gte(iw,ih),-2,{PROXY_SIDE})':flags=bicubic"
            cmd = ff._with_hw_decode(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vf", side,
                                      *ff.encode_args(cfg, 21, "veryfast"), "-pix_fmt", "yuv420p", "-g", "15",
                                      "-c:a", "copy", "-movflags", "+faststart", str(tmp)])
            subprocess.run(cmd, check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            tmp.replace(out)
            for f in job.out_dir.glob("_view_*.mp4"):
                if f != out:
                    try:
                        f.unlink()
                    except OSError:      # 화면이 아직 재생 중
                        pass
        state["state"] = "done"
    except Exception:  # noqa: BLE001
        state["state"] = "error"         # 화면은 원본을 그대로 튼다
        job.log.append(traceback.format_exc())


def look_clip_path(job: Job, look: Dict[str, float]) -> Path:
    """'움직임으로 보기' 파일 — 보정값과 컷이 같으면 다시 만들지 않는다."""
    import hashlib

    from ..privacy import scan_key

    key = hashlib.sha1((json.dumps(look, sort_keys=True) + scan_key(Path(job.clean_video))).encode()).hexdigest()[:12]
    return job.out_dir / f"_look_{key}.mp4"


def _run_look(job: Job, look: Dict[str, float]):
    """편집실 '움직임으로 보기' — 보정을 입힌 가벼운 미리보기 영상을 만든다 (완성본과 같은 계산)."""
    from .. import compose

    with _working(job):
        old = (ff.PROGRESS_HOOK, ff.PROGRESS_LABEL)
        try:
            out = look_clip_path(job, look)
            job.look_state = {"state": "running", "pct": 0, "error": ""}

            def hook(sec: float):
                base = 0 if ff.PROGRESS_LABEL == "얼굴 찾기" else 45
                job.look_state["pct"] = int(base + (45 if base == 0 else 54) * min(1.0, sec / max(0.1, job.duration)))

            ff.PROGRESS_HOOK = hook
            if not out.exists():
                for f in job.out_dir.glob("_look_*.mp4"):
                    try:
                        f.unlink()
                    except OSError:      # 화면이 아직 재생 중인 옛 미리보기
                        pass
                tmp = out.with_suffix(".part.mp4")
                cfg = build_config(load_settings())
                cfg.output.inter_preset = "veryfast"
                compose.apply(Path(job.clean_video), tmp, cfg.output, look=look, store=job.out_dir, label="보정 미리보기", side=720, crf=20,
                              stop=lambda: LOOK_CANCEL.pop(job.id, False))
                tmp.replace(out)
            job.look_state = {"state": "done", "pct": 100, "error": "", "file": str(out)}
        except InterruptedError:
            job.look_state = {"state": "idle", "pct": 0, "error": ""}
        except Exception as exc:  # noqa: BLE001
            job.look_state = {"state": "error", "pct": 0, "error": f"{exc}"[:300]}
            job.log.append(traceback.format_exc())
        finally:
            ff.PROGRESS_HOOK, ff.PROGRESS_LABEL = old


def _run_translate(job: Job, langs: List[str]):
    """편집실 '번역' — 캐시에 없는 줄만 번역해 프로젝트 폴더 _translations.json 에 둔다 (렌더와 같은 WORK_LOCK)."""
    from ..transcribe import captions_from_json
    from ..translate import LANGS, Translations

    with _working(job):
        langs = [l for l in langs if l in LANGS]
        job.translate_state = {"state": "running", "pct": 0, "error": "", "langs": langs}
        try:
            cfg = build_config(load_settings())
            trs = Translations(job.out_dir, cfg.smart_edit, job.trans_edits)
            texts = [c.text for c in captions_from_json(job.captions)]
            for i, lang in enumerate(langs):
                job.translate_state["pct"] = int(100 * i / max(1, len(langs)))
                trs.ensure(texts, lang)
            job.translate_state = {"state": "done", "pct": 100, "error": "", "langs": langs, "engine": trs.engine.kind}
        except Exception as exc:  # noqa: BLE001
            job.translate_state = {"state": "error", "pct": 0, "error": f"{exc}", "langs": langs}
            job.log.append(traceback.format_exc())


def translate_lines(job: Job, captions_json: List[Dict[str, Any]], langs: List[str]) -> Dict[str, Any]:
    """캐시에 있는 번역만 돌려준다 (번역은 안 함) — 미리보기·목록용. 없는 줄은 null."""
    from ..transcribe import captions_from_json
    from ..translate import DOWNLOAD, LANGS, Translations, model_ready, pick_engine

    cfg = build_config(load_settings())
    trs = Translations(job.out_dir, cfg.smart_edit, job.trans_edits)
    caps = captions_from_json(captions_json)
    out = {lang: trs.lines(caps, lang) for lang in langs if lang in LANGS}
    eng = pick_engine(cfg.smart_edit)
    return {"lines": out, "engine": eng.kind, "engine_label": eng.label, "model_ready": model_ready() or eng.kind == "claude",
            "download": dict(DOWNLOAD), **job.translate_state}


def privacy_state(job: Job, opts: Dict[str, Any]) -> Dict[str, Any]:
    """스캔 상태 + 트랙 목록 + 지금 설정으로 가릴 개수."""
    from .. import privacy

    sc = privacy.load_scan(Path(job.clean_video), job.out_dir) if job.clean_video and Path(job.clean_video).exists() else None
    out: Dict[str, Any] = {**job.privacy_scan, "scan": sc.public() if sc else None, "summary": None}
    if sc:
        out["summary"] = privacy.summary(sc, skip=job.privacy_skip, keep_main=bool(opts.get("privacy_keep_main", True)),
                                         faces=bool(opts.get("privacy_faces")), plates=bool(opts.get("privacy_plates")))
    return out


# ───────────────────────────── 일괄 편집 ─────────────────────────────
from .batch import Batch  # noqa: E402

BATCH = Batch(DATA_DIR / "batch.json", OUT_ROOT)


def run_batch_item(item: Dict[str, Any], options: Dict[str, Any], batch: Batch, new_job) -> None:
    """영상 하나를 분석 → 완성본까지. 화면 작업과 같은 함수(_run_analyze/_run_render)를 그대로 쓴다."""
    job = new_job(Path(item["src"]))
    batch.current_job = job
    item["state"], item["job"] = "analyzing", job.id
    a_opts = {**load_settings(), **options, "smart_edit": True, "ai_typo_fix": True, "auto_emph": True}
    _run_analyze(job, a_opts)
    if job.stage != "review":
        item["state"], item["error"] = "error", job.error or "분석을 끝내지 못했어요"
        return
    item["state"] = "rendering"
    batch._save()
    r_opts = {**a_opts, "auto_emph": False, "bgm": bool(a_opts.get("bgm_choice"))}
    _run_render(job, r_opts)
    if job.stage != "done":
        item["state"], item["error"] = "error", job.error or "완성본을 만들지 못했어요"
        return
    res = job.result or {}
    final = res.get("final")
    length = ""
    try:
        d = ff.probe_duration(Path(final)) if final else 0
        length = f"{int(d // 60)}:{int(d % 60):02d}"
    except Exception:  # noqa: BLE001
        pass
    item["out_dir"], item["final"] = str(job.out_dir), final
    item["thumb"] = res.get("thumbnail")
    item["summary"] = {
        "length": length, "captions": len(job.captions),
        "cuts": max(0, len((job.cut or {}).get("keep", [])) - 1) if job.cut else 0,
        "shorts": len(res.get("shorts") or []), "broll": len(res.get("broll") or []),
    }


def _free_path(p: Path) -> Path:
    """같은 이름의 지난 완성본은 덮어쓴다. 열려 있어(잠김) 지울 수 없으면 ' (2)' 를 붙인다."""
    if not p.exists():
        return p
    try:
        p.unlink()
        return p
    except OSError:
        for k in range(2, 50):
            q = p.with_name(f"{p.stem} ({k}){p.suffix}")
            if not q.exists():
                return q
    return p


def _deliver(job: Job) -> None:
    """작업 파일은 PROJECTS_DIR 에 두고, 회장이 보는 바탕화면 폴더에는 **완성본 1개**만 놓는다.
    숏츠·썸네일·업로드 정보가 있으면 그 옆에 `<이름>_추가자료/` 폴더 하나. (회장: "딱 수정한 것 한 개만")"""
    r = job.result or {}
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    final = r.get("final")
    if final and Path(final).exists():
        dst = OUT_ROOT / f"{job.name}.mp4"
        try:
            if job.src and dst.exists() and dst.resolve() == Path(job.src).resolve():
                dst = OUT_ROOT / f"{job.name}_편집.mp4"   # 원본이 바로 그 자리면 덮어쓰지 않는다
        except OSError:
            pass
        dst = _free_path(dst)
        shutil.move(str(final), str(dst))
        r["final"] = str(dst)
    extras = OUT_ROOT / f"{job.name}{EXTRAS_SUFFIX}"
    shorts: List[str] = []
    thumbs: List[str] = []
    trans = {k: v for k, v in (r.get("translations") or {}).items() if k != "engine" and v and Path(str(v)).exists()}
    if r.get("shorts") or r.get("thumbnails") or trans:
        if extras.exists():
            shutil.rmtree(extras, ignore_errors=True)
        extras.mkdir(parents=True, exist_ok=True)
        for i, sp in enumerate(r.get("shorts") or [], 1):
            if Path(sp).exists():
                d = extras / f"{job.name}_숏츠{i}.mp4"
                shutil.move(str(sp), str(d))
                shorts.append(str(d))
        for i, tp in enumerate(r.get("thumbnails") or []):
            if Path(tp).exists():
                d = extras / f"{job.name}_썸네일_{'ABC'[i] if i < 3 else i + 1}.png"
                shutil.move(str(tp), str(d))
                thumbs.append(str(d))
        meta = job.out_dir / f"{job.name}_업로드정보.txt"
        if meta.exists():
            shutil.copy2(meta, extras / "업로드정보(제목·설명·태그).txt")
        if trans:
            from ..translate import LANGS as _LANGS

            ko = job.out_dir / f"{job.name}.srt"
            if ko.exists():
                shutil.copy2(ko, extras / f"{job.name}_자막_한국어.srt")
            moved = {}
            for lang, sp in trans.items():
                d = extras / f"{job.name}_자막_{_LANGS.get(lang, (lang,))[0]}.srt"
                shutil.copy2(sp, d)
                moved[lang] = str(d)
            r["translations"] = {**r.get("translations", {}), **moved}
        r["shorts"], r["thumbnails"] = shorts, thumbs
        if thumbs:
            r["thumbnail"] = thumbs[0]
        r["extras_dir"] = str(extras)
    r["deliver_dir"] = str(OUT_ROOT)
    job.result = r


def _delivered_final(name: str, d: Path) -> Optional[Path]:
    """완성본 위치: 바탕화면 <이름>.mp4 (새 방식) → 작업 폴더 <이름>_edited.mp4 (2.1 이전)."""
    for p in (OUT_ROOT / f"{name}.mp4", OUT_ROOT / f"{name}_편집.mp4", d / f"{name}_edited.mp4"):
        if p.exists():
            return p
    return None


def _save_project(job: Job):
    """다시 열어 고칠 수 있게 프로젝트 정보 저장."""
    data = {
        "name": job.name,
        "clean_video": str(job.clean_video) if job.clean_video else None,
        "keywords": job.keywords,
        "overlays": job.overlays,
        "cut": job.cut,
        "saved": time.strftime("%Y-%m-%d %H:%M"),
        **job.extras(),
    }
    (job.out_dir / "_project.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if job.captions:
        (job.out_dir / f"{job.name}_자막.json").write_text(
            json.dumps(job.captions, ensure_ascii=False, indent=1), encoding="utf-8"
        )


def _save_version(job: Job, label: str, settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """임시저장: 지금 자막·로고·디자인 설정을 따로 보관 (덮어쓰지 않음)."""
    d = job.out_dir / "_versions"
    d.mkdir(parents=True, exist_ok=True)
    vid = time.strftime("%Y%m%d-%H%M%S")
    data = {
        "id": vid,
        "label": (label or "").strip()[:40],
        "saved": time.strftime("%m/%d %H:%M:%S"),
        "captions": job.captions,
        "overlays": job.overlays,
        "extras": job.extras(),
        "settings": settings or {},
    }
    (d / f"{vid}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    # 너무 많아지면 오래된 것부터 정리 (최근 50개 보관)
    files = sorted(d.glob("*.json"))
    for old in files[:-50]:
        old.unlink(missing_ok=True)
    return {"id": vid, "saved": data["saved"]}


def _list_versions(job: Job) -> List[Dict[str, Any]]:
    d = job.out_dir / "_versions"
    out = []
    for f in sorted(d.glob("*.json"), reverse=True) if d.exists() else []:
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            out.append({"id": j["id"], "label": j.get("label", ""), "saved": j.get("saved", ""),
                        "n": len(j.get("captions", [])), "logos": len(j.get("overlays", []))})
        except Exception:  # noqa: BLE001
            continue
    return out


def list_projects() -> List[Dict[str, Any]]:
    out = []
    seen = set()
    for root in (PROJECTS_DIR, OUT_ROOT):   # OUT_ROOT 는 2.1 이전에 만든 프로젝트 호환
        if not root.exists():
            continue
        for d in root.iterdir():
            pj = d / "_project.json"
            if not d.is_dir() or not pj.exists():
                continue
            try:
                info = json.loads(pj.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            name = info.get("name", d.name)
            if name in seen:
                continue
            seen.add(name)
            thumb = d / f"{name}_썸네일.png"
            out.append(
                {
                    "dir": str(d),
                    "name": name,
                    "saved": info.get("saved", ""),
                    "done": _delivered_final(name, d) is not None,
                    "thumb": str(thumb) if thumb.exists() else None,
                    "mtime": pj.stat().st_mtime,
                }
            )
    out.sort(key=lambda x: -x["mtime"])
    return out[:12]


def open_project(dir_path: Path) -> Job:
    info = json.loads((dir_path / "_project.json").read_text(encoding="utf-8"))
    name = info.get("name", dir_path.name)
    clean = Path(info["clean_video"]) if info.get("clean_video") else dir_path / f"{name}_clean.mp4"
    job = Job(clean, name)
    job.out_dir = dir_path
    job.clean_video = clean
    job.keywords = info.get("keywords", [])
    job.overlays = info.get("overlays", [])
    job.cut = info.get("cut")
    job.cards_titles = dict(info.get("cards_titles") or {})
    job.cards_skip = list(info.get("cards_skip") or [])
    job.privacy_skip = list(info.get("privacy_skip") or [])
    job.bleep_skip = list(info.get("bleep_skip") or [])
    job.bleep_words = [str(x) for x in (info.get("bleep_words") or [])]
    job.trans_edits = {str(k): dict(v) for k, v in (info.get("trans_edits") or {}).items() if isinstance(v, dict)}
    job.items = [i for i in (info.get("items") or []) if isinstance(i, dict)]
    job.look, job.canvas = dict(info.get("look") or {}), dict(info.get("canvas") or {})
    cj = dir_path / f"{name}_자막.json"
    job.captions = json.loads(cj.read_text(encoding="utf-8")) if cj.exists() else []
    job.duration = ff.probe_duration(clean) if clean.exists() else 0
    job.stage = "review"
    final = _delivered_final(name, dir_path)
    if final is not None:
        extras = OUT_ROOT / f"{name}{EXTRAS_SUFFIX}"
        if extras.exists():
            shorts = sorted(extras.glob(f"{name}_숏츠*.mp4"))
            thumbs = sorted(extras.glob(f"{name}_썸네일_*.png"))
        else:  # 2.1 이전 구조
            shorts = sorted((dir_path / "shorts").glob("*.mp4")) if (dir_path / "shorts").exists() else []
            thumbs = sorted(dir_path.glob(f"{name}_썸네일_*.png"))
        thumb = dir_path / f"{name}_썸네일.png"
        job.result = {
            "final": str(final),
            "shorts": [str(s) for s in shorts],
            "thumbnail": str(thumbs[0]) if thumbs else (str(thumb) if thumb.exists() else None),
            "thumbnails": [str(t) for t in thumbs],
            "deliver_dir": str(OUT_ROOT),
            **({"extras_dir": str(extras)} if extras.exists() else {}),
        }
        meta = dir_path / f"{name}_업로드정보.txt"
        if meta.exists():
            job.result["meta"] = meta.read_text(encoding="utf-8")[:4000]
        mj = dir_path / f"{name}_업로드정보.json"
        if mj.exists():
            try:
                job.result.update(json.loads(mj.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                pass
    JOBS[job.id] = job
    return job


# ───────────────────────────── 미리보기 ─────────────────────────────


def _poster(video: Path, out: Path, at: float) -> Optional[Path]:
    try:
        ff.run(["ffmpeg", "-y", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
                "-vf", "scale=960:-2", "-q:v", "3", str(out)])
        return out if out.exists() else None
    except Exception:  # noqa: BLE001
        return None


def style_preview(job: Optional[Job], style: str, opts: Dict[str, Any]) -> Path:
    """실제 영상 프레임 위에 스타일을 입힌 미리보기 이미지."""
    from ..styles import Layout, estimate_words, fonts_dir, write_styled_ass
    from ..subtitles import _escape_filter_path
    from ..transcribe import Caption, captions_from_json

    text = "아크로 슬림 실링팬 소음은 단 24dB"
    emph = None
    at = 1.0
    video = None
    if job and job.clean_video and job.clean_video.exists():
        video = job.clean_video
        caps = captions_from_json(job.captions) if job.captions else []
        # 강조가 들어간 자막을 우선, 첫 구절(약 18자)만 잘라서 보여준다
        cand = sorted(caps, key=lambda c: (not c.emph, c.start))
        if cand:
            c = cand[0]
            toks, n = [], 0
            for tk in c.text.split():
                if toks and n + len(tk) + 1 > 18:
                    break
                toks.append(tk)
                n += len(tk) + 1
            text, at = " ".join(toks), c.start
            emph = {k: v for k, v in (c.emph or {}).items() if k < len(toks)}
    cap = Caption(0.0, 3.0, text, emph=emph)
    cap.words = estimate_words(cap)
    lay = Layout.from_dict(opts)
    key = f"{job.id if job else 'demo'}_{style}_{lay.pos}_{lay.align}_{lay.scale}_{lay.offset}_{abs(hash(text)) % 99999}"
    out = PREVIEWS / f"{key}.jpg"
    if out.exists():
        return out
    W, H = (1920, 1080)
    if video:
        dims = ff.probe_dimensions(video)
        if dims:
            W, H = dims
    ass = PREVIEWS / f"{key}.ass"
    write_styled_ass([cap], ass, style, W, H, layout=lay)
    vf = f"subtitles='{_escape_filter_path(ass)}'"
    if fonts_dir().exists():
        vf += f":fontsdir='{_escape_filter_path(fonts_dir())}'"
    vf += ",scale=960:-2"
    if video:
        src = ["-ss", f"{max(0.0, at):.2f}", "-t", "3", "-i", str(video)]
    else:
        src = ["-f", "lavfi", "-i",
               f"gradients=s={W}x{H}:c0=0x8aa0b4:c1=0x2a3440:x0=0:y0=0:x1={W}:y1={H}:d=3"]
    ff.run(["ffmpeg", "-y", *src, "-vf", vf, "-ss", "1.2", "-frames:v", "1", "-q:v", "3", str(out)])
    return out


# ───────────────────────────── HTTP ─────────────────────────────


class Handler(BaseHTTPRequestHandler):
    server_version = "EdgeStudio/1.0"

    def log_message(self, fmt, *args):  # 조용히
        pass

    # 응답 도우미
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> Dict[str, Any]:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def _file(self, p: Path, ctype: Optional[str] = None):
        if not p.exists() or not p.is_file():
            return self._json({"error": "파일 없음"}, 404)
        size = p.stat().st_size
        ctype = ctype or mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):
                    start = max(0, size - int(m.group(2)))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        length = end - start + 1
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass

    def _job(self, jid: str) -> Optional[Job]:
        return JOBS.get(jid)

    # 보안: 이 PC의 스튜디오 화면에서 온 요청만 받는다.
    def _guard(self, write: bool) -> bool:
        host = (self.headers.get("Host") or "").lower()
        ok_hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        if host not in ok_hosts:
            # 다른 도메인 이름으로 우회 접속(DNS 리바인딩) 차단
            self._json({"error": "허용되지 않은 접속"}, 403)
            return False
        if write:
            origin = self.headers.get("Origin")
            if origin and urllib.parse.urlparse(origin).netloc.lower() not in ok_hosts:
                self._json({"error": "다른 사이트의 요청은 받지 않습니다"}, 403)
                return False
            # 전용 표식 헤더: 다른 웹사이트는 이 헤더를 붙여 보낼 수 없다(브라우저가 차단)
            if self.headers.get("X-Edge-Studio") != "1":
                self._json({"error": "허용되지 않은 요청"}, 403)
                return False
        return True

    # 라우팅
    def do_GET(self):
        if not self._guard(False):
            return
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        path = u.path
        try:
            if path in ("/", "/index.html"):
                return self._file(HERE / "index.html", "text/html; charset=utf-8")
            m = re.match(r"^/fonts/([\w\-]+\.(?:ttf|otf))$", path)
            if m:
                from ..styles import fonts_dir

                return self._file(fonts_dir() / m.group(1), "font/" + m.group(1).rsplit(".", 1)[1])
            if path == "/api/ping":
                if q.get("alive"):
                    _touch()
                return self._json({"ok": True, "app": "edge-studio", "version": APP_VERSION})
            if path == "/api/init":
                from ..bgm import MOODS, user_tracks
                from ..director import GENRES
                from ..sfx import SFX_LIST
                from ..styles import EMPHASIS, STYLES, font_available

                return self._json(
                    {
                        "settings": load_settings(),
                        "api_key": has_api_key(),
                        "styles": [
                            {"key": s.key, "label": s.label, "desc": s.desc,
                             "font_ok": font_available(s.font), "text": s.text,
                             "active": s.active, "keyword": s.keyword, "box": s.box,
                             "box_color": s.box_color, "glow": s.glow,
                             "size": s.size, "size_v": s.size_v, "max_chars": s.max_chars,
                             "max_chars_v": s.max_chars_v, "outline": s.outline,
                             "outline_color": s.outline_color, "font": s.font, "bold": s.bold}
                            for s in STYLES.values()
                        ],
                        "emphasis": EMPHASIS,
                        "sfx": {k: v[0] for k, v in SFX_LIST.items()},
                        "sfx_desc": {k: v[1] for k, v in SFX_LIST.items()},
                        "projects": list_projects(),
                        "genres": [{"key": g.key, "label": g.label, "desc": g.desc} for g in GENRES.values()],
                        "bgm_moods": {k: v[0] for k, v in MOODS.items()},
                        "bgm_desc": {k: v[1] for k, v in MOODS.items()},
                        "bgm_files": [p.name for p in user_tracks(APP_ROOT / "assets")],
                        "out_root": str(OUT_ROOT),
                    }
                )
            if path == "/api/active":
                return self._json({"job": ACTIVE_JOB.public() if ACTIVE_JOB else None})
            if path == "/api/projects":
                return self._json(list_projects())
            m = re.match(r"^/api/jobs/(\w+)$", path)
            if m:
                job = self._job(m.group(1))
                return self._json(job.public() if job else {"error": "없음"}, 200 if job else 404)
            m = re.match(r"^/api/jobs/(\w+)/versions$", path)
            if m:
                job = self._job(m.group(1))
                if not job:
                    return self._json({"error": "없음"}, 404)
                return self._json(_list_versions(job))
            m = re.match(r"^/api/jobs/(\w+)/versions/([\w\-]+)$", path)
            if m:
                job = self._job(m.group(1))
                f = job.out_dir / "_versions" / f"{m.group(2)}.json" if job else None
                if not f or not f.exists():
                    return self._json({"error": "없음"}, 404)
                return self._json(json.loads(f.read_text(encoding="utf-8")))
            m = re.match(r"^/api/jobs/(\w+)/captions$", path)
            if m:
                job = self._job(m.group(1))
                if not job:
                    return self._json({"error": "없음"}, 404)
                return self._json({"captions": job.captions, "keywords": job.keywords, "overlays": job.overlays, "cut": job.cut})
            m = re.match(r"^/api/preview/(\w+)\.jpg$", path)
            if m:
                job = self._job(q.get("job", [""])[0])
                opts = {k: v[0] for k, v in q.items()}
                return self._file(style_preview(job, m.group(1), opts), "image/jpeg")
            m = re.match(r"^/api/jobs/(\w+)/frame\.jpg$", path)
            if m:
                # 로고 미리보기용: 그 시점 장면 한 장
                from ..cards import grab_frame

                job = self._job(m.group(1))
                if not job or not job.clean_video:
                    return self._json({"error": "없음"}, 404)
                t = float(q.get("t", ["1"])[0])
                out = PREVIEWS / f"{job.id}_frame_{int(t * 10)}.jpg"
                if not out.exists():
                    grab_frame(job.clean_video, t, out)
                return self._file(out, "image/jpeg")
            m = re.match(r"^/api/brand/(.+)$", path)
            if m:
                return self._file(_brand_file(urllib.parse.unquote(m.group(1))))
            if path == "/api/products":
                from ..products import load as load_products

                return self._json(load_products(APP_ROOT))
            m = re.match(r"^/api/products/img/(.+)$", path)
            if m:
                from ..products import lib_dir

                return self._file(lib_dir(APP_ROOT) / Path(urllib.parse.unquote(m.group(1))).name)
            m = re.match(r"^/api/card-preview/(opening|ending)\.jpg$", path)
            if m:
                from ..cards import CardInfo, preview_png

                st = {**load_settings(), **{k: v[0] for k, v in q.items()}}
                job = self._job(q.get("job", [""])[0])
                vid = job.clean_video if job and job.clean_video else None
                W, H = (ff.probe_dimensions(vid) if vid else None) or (1920, 1080)
                info = CardInfo(title=st.get("card_title") or (job.name if job else ""), subtitle=st.get("card_subtitle", ""),
                                company=st.get("card_company", ""), phone=st.get("card_phone", ""), site=st.get("card_site", ""),
                                message=st.get("card_message", ""), logo=str(_brand_file(st["card_logo"])) if st.get("card_logo") else "", qr=st.get("card_qr", ""),
                                theme=st.get("card_theme", "blur"))
                return self._file(preview_png(m.group(1), info, vid, W, H), "image/jpeg")
            m = re.match(r"^/api/bgm/(\w+)\.wav$", path)
            if m:
                from ..bgm import MOODS, mood_path

                if m.group(1) not in MOODS:
                    return self._json({"error": "없음"}, 404)
                return self._file(mood_path(m.group(1)), "audio/wav")
            m = re.match(r"^/api/bgmfile/(.+)$", path)
            if m:
                from ..bgm import resolve as bgm_resolve

                f = bgm_resolve("file:" + urllib.parse.unquote(m.group(1)), APP_ROOT / "assets")
                return self._file(f) if f else self._json({"error": "없음"}, 404)
            m = re.match(r"^/api/sfx/(\w+)\.wav$", path)
            if m:
                from ..sfx import sample_path

                return self._file(sample_path(m.group(1)), "audio/wav")
            if path == "/media":
                p = Path(q.get("p", [""])[0])
                if not _allowed(p):
                    return self._json({"error": "허용되지 않은 경로"}, 403)
                return self._file(p)
            return self._json({"error": "없는 주소"}, 404)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": str(exc)}, 500)

    def do_PUT(self):
        if not self._guard(True):
            return
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path in ("/api/products", "/api/brand-logo"):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 30 * 1024 * 1024:
                return self._json({"error": "이미지가 너무 큽니다 (30MB 이하)"}, 400)
            data = self.rfile.read(n)
            name = os.path.basename(q.get("name", ["image.png"])[0])
            if os.path.splitext(name)[1].lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                return self._json({"error": "PNG·JPG 이미지만 넣을 수 있어요"}, 400)
            if u.path == "/api/products":
                from ..products import add as add_product

                kws = [k for k in re.split(r"[,，\s]+", q.get("keywords", [""])[0]) if k]
                return self._json(add_product(APP_ROOT, data, name, q.get("label", [""])[0], kws))
            d = DATA_DIR / "brand"
            d.mkdir(parents=True, exist_ok=True)
            dst = d / f"logo_{uuid.uuid4().hex[:6]}{os.path.splitext(name)[1].lower()}"
            dst.write_bytes(data)
            if q.get("for", [""])[0] == "wm":
                save_settings({"wm_path": str(dst), "wm_on": True})
            else:
                save_settings({"card_logo": str(dst)})
            return self._json({"path": str(dst)})
        m = re.match(r"^/api/jobs/(\w+)/asset$", u.path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._json({"error": "작업이 없습니다"}, 404)
            name = os.path.basename(q.get("name", ["logo.png"])[0])
            stem, ext = os.path.splitext(name)
            if ext.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                return self._json({"error": "PNG·JPG 이미지만 넣을 수 있어요"}, 400)
            d = job.out_dir / "_assets"
            d.mkdir(parents=True, exist_ok=True)
            dst = d / f"{_safe_name(stem)}_{uuid.uuid4().hex[:6]}{ext.lower()}"
            n = int(self.headers.get("Content-Length") or 0)
            if n > 30 * 1024 * 1024:
                return self._json({"error": "이미지가 너무 큽니다 (30MB 이하)"}, 400)
            dst.write_bytes(self.rfile.read(n))
            return self._json({"path": str(dst)})
        if u.path != "/api/upload":
            return self._json({"error": "없는 주소"}, 404)
        name = q.get("name", ["video.mp4"])[0]
        stem, ext = os.path.splitext(os.path.basename(name))
        ext = ext.lower() if ext.lower() in (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm") else ".mp4"
        stem = _safe_name(stem)
        dst = UPLOADS / f"{stem}{ext}"
        n = int(self.headers.get("Content-Length") or 0)
        with open(dst, "wb") as f:
            left = n
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        job = Job(dst, stem)
        try:
            ff.ensure_ffmpeg()
            job.duration = ff.probe_duration(dst)
            job.poster = _poster(dst, PREVIEWS / f"{job.id}_poster.jpg", min(3.0, job.duration / 3))
        except Exception:  # noqa: BLE001
            pass
        JOBS[job.id] = job
        return self._json(job.public())

    def do_POST(self):
        if not self._guard(True):
            return
        u = urllib.parse.urlparse(self.path)
        path = u.path
        try:
            body = self._body()
            if path == "/api/settings":
                return self._json(save_settings(body))
            if path == "/api/shutdown":
                # 새 버전이 켜질 때 예전 버전을 끈다 (작업 중이면 거절)
                if WORK_LOCK.locked():
                    return self._json({"ok": False, "busy": True})
                threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
                return self._json({"ok": True})
            if path == "/api/products/update":
                from ..products import update as upd_product

                upd_product(APP_ROOT, body.get("file", ""), body.get("name"), body.get("keywords"))
                return self._json({"ok": True})
            if path == "/api/products/delete":
                from ..products import remove as rm_product

                rm_product(APP_ROOT, body.get("file", ""))
                return self._json({"ok": True})
            m = re.match(r"^/api/jobs/(\w+)/auto-products$", path)
            if m:
                from ..products import auto_place
                from ..transcribe import captions_from_json

                job = self._job(m.group(1))
                if not job:
                    return self._json({"error": "작업이 없습니다"}, 404)
                caps = captions_from_json(body.get("captions", job.captions))
                dims = ff.probe_dimensions(job.clean_video) if job.clean_video else None
                new = auto_place(caps, APP_ROOT, existing=body.get("overlays", []),
                                 vertical=bool(dims and dims[1] > dims[0]), copy_to=job.out_dir / "_assets")
                return self._json({"overlays": new})
            m = re.match(r"^/api/jobs/(\w+)/recut$", path)
            if m:
                # 컷 다시 적용: 살린/더 자른 구간으로 편집본을 다시 만들고 자막·로고 시간을 옮긴다
                from .. import timeline as tl
                from ..transcribe import captions_from_json, captions_to_list

                job = self._job(m.group(1))
                if not job or not job.cut:
                    return self._json({"error": "컷 정보가 없는 작업입니다 (새로 분석한 영상부터 가능)"}, 400)
                if not WORK_LOCK.acquire(blocking=False):
                    return self._json(_busy_json(), 409)
                try:
                    total = float(job.cut["total"])
                    old_keep = tl.normalize(job.cut["keep"], total)
                    new_keep = tl.normalize(body.get("keep", []), total)
                    if not new_keep:
                        return self._json({"error": "남길 구간이 없습니다"}, 400)
                    caps = captions_from_json(body.get("captions", job.captions))
                    ovs = body.get("overlays", job.overlays) or []
                    cfg = build_config(load_settings())
                    tmp = job.out_dir / f"{job.name}_clean_new.mp4"
                    tl.recut(Path(job.cut["source"]), new_keep, tmp, cfg.output)
                    tmp.replace(job.clean_video)
                    new_caps = tl.remap_captions(caps, old_keep, new_keep)
                    # 살린 구간은 원래 받아쓰기에서 빠져 있었으므로 그 부분만 새로 받아써서 자막을 채운다
                    restored = tl.restored_ranges(old_keep, new_keep)
                    added = []
                    if restored:
                        import tempfile

                        sub = cfg.subtitle
                        sub.vocab = list(sub.vocab) + [job.name]
                        wd = Path(tempfile.mkdtemp(prefix="restored_"))
                        added = tl.transcribe_restored(Path(job.cut["source"]), restored, new_keep, sub, wd)
                        shutil.rmtree(wd, ignore_errors=True)
                        new_caps = sorted(new_caps + added, key=lambda c: c.start)
                    job.captions = captions_to_list(new_caps)
                    job.overlays = tl.remap_overlays(ovs, old_keep, new_keep)
                    job.cut = {**job.cut, "keep": new_keep}
                    job.duration = ff.probe_duration(job.clean_video)
                    _save_project(job)
                    return self._json({"captions": job.captions, "overlays": job.overlays, "cut": job.cut,
                                       "clean_video": str(job.clean_video), "v": int(time.time()),
                                       "added": len(added), "added_at": [round(c.start, 2) for c in added],
                                       "restored": len(restored)})
                finally:
                    WORK_LOCK.release()
            if path == "/api/pick":
                # 윈도우 파일 선택창 → 원본을 복사하지 않고 그 자리에서 바로 편집 (대용량에 유리)
                picked = _pick_file()
                if not picked:
                    return self._json({"cancelled": True})
                src = Path(picked)
                job = Job(src, _safe_name(src.stem))
                try:
                    job.duration = ff.probe_duration(src)
                    job.poster = _poster(src, PREVIEWS / f"{job.id}_poster.jpg", min(3.0, job.duration / 3))
                except Exception:  # noqa: BLE001
                    pass
                JOBS[job.id] = job
                return self._json(job.public())
            if path == "/api/projects/open":
                d = Path(body.get("dir", ""))
                if not _allowed(d) or not (d / "_project.json").exists():
                    return self._json({"error": "프로젝트를 열 수 없습니다"}, 400)
                return self._json(open_project(d).public())
            if path == "/api/open":
                p = Path(body.get("path", ""))
                if not _allowed(p) or not p.exists():
                    return self._json({"error": "열 수 없습니다"}, 400)
                if p.is_file():
                    subprocess.Popen(["explorer", "/select,", str(p)])
                else:
                    os.startfile(str(p))  # type: ignore[attr-defined]
                return self._json({"ok": True})
            m = re.match(r"^/api/jobs/(\w+)/direct$", path)
            if m:
                # AI 자동 연출: 문장 정리 + 강조 + 효과음 + 배경음악
                from ..config import SmartEditConfig
                from ..director import direct
                from ..transcribe import captions_from_json, captions_to_list

                job = self._job(m.group(1))
                if not job:
                    return self._json({"error": "작업이 없습니다"}, 404)
                caps = captions_from_json(body.get("captions", job.captions))
                st = load_settings()
                plan = direct(
                    caps, body.get("genre", "promo"),
                    vocab=list(st.get("vocab") or []) + [job.name], smart_cfg=SmartEditConfig(),
                    tidy=bool(body.get("tidy", True)), do_sfx=bool(body.get("sfx", True)),
                    do_emph=bool(body.get("emph", True)), try_ai=bool(body.get("ai", True)) and has_api_key(),
                )
                return self._json({
                    "captions": captions_to_list(plan.captions),
                    "bgm": f"mood:{plan.bgm}", "style": plan.style,
                    "used_ai": plan.used_ai, "notes": plan.notes,
                })
            m = re.match(r"^/api/jobs/(\w+)/versions$", path)
            if m:
                job = self._job(m.group(1))
                if not job:
                    return self._json({"error": "작업이 없습니다"}, 404)
                job.captions = body.get("captions", job.captions)
                if isinstance(body.get("overlays"), list):
                    job.overlays = body["overlays"]
                _save_project(job)
                return self._json(_save_version(job, body.get("label", ""), body.get("settings")))
            m = re.match(r"^/api/jobs/(\w+)/(analyze|captions|render)$", path)
            if m:
                job = self._job(m.group(1))
                if not job:
                    return self._json({"error": "작업이 없습니다"}, 404)
                action = m.group(2)
                if action == "captions":
                    job.captions = body.get("captions", [])
                    if isinstance(body.get("overlays"), list):
                        job.overlays = body["overlays"]
                    if job.out_dir.exists():
                        _save_project(job)
                    return self._json({"ok": True, "saved": time.strftime("%H:%M:%S")})
                if WORK_LOCK.locked():
                    return self._json(_busy_json(), 409)
                opts = {**load_settings(), **body.get("options", {})}
                save_settings(opts)
                if action == "analyze":
                    threading.Thread(target=_run_analyze, args=(job, opts), daemon=True).start()
                else:
                    if isinstance(body.get("overlays"), list):
                        job.overlays = body["overlays"]
                    if body.get("captions") is not None:
                        job.captions = body["captions"]
                        _save_project(job)
                    threading.Thread(target=_run_render, args=(job, opts), daemon=True).start()
                return self._json({"ok": True})
            return self._json({"error": "없는 주소"}, 404)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": str(exc)}, 500)


LAST_SEEN = time.time()


def _touch() -> None:
    global LAST_SEEN
    LAST_SEEN = time.time()


_PICK_LOCK = threading.Lock()


def _pick_file() -> Optional[str]:
    """윈도우 '열기' 창으로 영상 파일을 고른다."""
    with _PICK_LOCK:
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception:  # noqa: BLE001
            return None
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            path = filedialog.askopenfilename(
                title="편집할 영상 선택",
                filetypes=[("영상", "*.mp4 *.mov *.m4v *.mkv *.avi *.webm"), ("모든 파일", "*.*")],
                initialdir=str(Path.home() / "Videos"),
            )
        finally:
            root.destroy()
        return path or None


def _pick_dir(title: str = "폴더 선택") -> Optional[str]:
    """윈도우 폴더 선택 창 (브라우저 개발 모드용 — 설치본은 Tauri 대화상자를 쓴다)."""
    with _PICK_LOCK:
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception:  # noqa: BLE001
            return None
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            path = filedialog.askdirectory(title=title, initialdir=str(Path.home() / "Pictures"))
        finally:
            root.destroy()
        return path or None


# B롤 라이브러리 폴더 — 화면 미리보기(썸네일)로 내줘도 되는 폴더 목록 (scan 때 등록)
BROLL_DIRS: set = set()


def is_broll_file(p: Path) -> bool:
    try:
        rp = str(p.resolve()).lower()
    except Exception:  # noqa: BLE001
        return False
    return any(rp.startswith(d) for d in BROLL_DIRS)


def broll_scan(dir_path: str) -> Dict[str, Any]:
    """라이브러리 폴더를 읽어 키워드별 개수·대표 파일을 돌려준다."""
    from ..broll import scan_library

    d = Path(dir_path) if dir_path else None
    if not d or not d.is_dir():
        return {"ok": False, "dir": dir_path, "keywords": [], "total": 0}
    try:
        BROLL_DIRS.add(str(d.resolve()).lower())
    except Exception:  # noqa: BLE001
        pass
    lib = scan_library(d)
    kws = []
    for k, assets in sorted(lib.items(), key=lambda kv: -len(kv[1])):
        first_img = next((a for a in assets if not a.is_video), None)
        kws.append({
            "key": k, "count": len(assets),
            "videos": sum(1 for a in assets if a.is_video),
            "sample": str(first_img.path) if first_img else None,
        })
    return {"ok": True, "dir": str(d), "keywords": kws, "total": sum(len(v) for v in lib.values())}


# ───────────────────────────── 실행 ─────────────────────────────


def _hide_child_consoles():
    """pythonw 로 실행할 때 ffmpeg 검은 창이 번쩍이지 않게."""
    if os.name != "nt":
        return
    flag = 0x08000000  # CREATE_NO_WINDOW
    orig = subprocess.Popen.__init__

    def patched(self, *a, **kw):
        kw["creationflags"] = kw.get("creationflags", 0) | flag
        orig(self, *a, **kw)

    subprocess.Popen.__init__ = patched  # type: ignore[method-assign]


def _edge_path() -> Optional[str]:
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if os.path.exists(p):
            return p
    return None


def _kill_port_owner() -> None:
    """PORT 를 붙잡고 있는 python(w).exe 만 종료한다 (다른 프로그램은 건드리지 않음)."""
    if os.name != "nt":
        return
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
        pids = {line.split()[-1] for line in out.splitlines()
                if f"127.0.0.1:{PORT}" in line and "LISTENING" in line}
        for pid in pids:
            name = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace").stdout.lower()
            if "python" in name and str(os.getpid()) != pid:
                subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
    except Exception:  # noqa: BLE001
        pass


def _already_running(url: str) -> bool:
    """같은 버전이 이미 켜져 있으면 True. 예전 버전이 켜져 있으면 끄고 False(새로 시작)."""
    import urllib.request

    try:
        with urllib.request.urlopen(url + "api/ping", timeout=0.6) as r:
            info = json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return False
    if info.get("app") != "edge-studio":
        return False
    if info.get("version") == APP_VERSION:
        return True
    if not info.get("version"):
        # 아주 예전 버전(끄기 기능 없음) → 그 포트를 쓰는 파이썬 프로세스를 직접 종료
        _kill_port_owner()
        time.sleep(0.8)
        return False
    # 예전 버전 → 끄기 요청 (영상 만드는 중이면 그대로 둠)
    try:
        req = urllib.request.Request(url + "api/shutdown", data=b"{}", method="POST",
                                     headers={"X-Edge-Studio": "1", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as r:
            res = json.loads(r.read().decode("utf-8"))
        if not res.get("ok"):
            return True  # 작업 중 → 그 창을 그대로 씀
    except Exception:  # noqa: BLE001
        pass
    for _ in range(30):  # 꺼질 때까지 최대 3초
        time.sleep(0.1)
        try:
            urllib.request.urlopen(url + "api/ping", timeout=0.3)
        except Exception:  # noqa: BLE001
            return False
    return True


def _cleanup_uploads(days: int = 3):
    cutoff = time.time() - days * 86400
    for d in (UPLOADS, PREVIEWS):
        for p in d.glob("*"):
            try:
                if p.stat().st_mtime < cutoff:
                    p.unlink()
            except Exception:  # noqa: BLE001
                pass


def main(argv: Optional[List[str]] = None):
    argv = argv if argv is not None else sys.argv[1:]
    no_window = "--no-window" in argv
    url = f"http://127.0.0.1:{PORT}/"
    if _already_running(url):
        _open_window(url, wait=False)
        return
    _hide_child_consoles()
    _cleanup_uploads()
    try:
        ff.ensure_ffmpeg()
    except Exception:  # noqa: BLE001
        pass
    os.chdir(APP_ROOT)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    print(f"엣지 스튜디오 실행 중: {url}")
    if no_window:
        t.join()
        return
    _open_window(url, wait=False)
    # 화면이 10초마다 보내는 '살아있음' 신호가 끊기면(창을 닫으면) 종료.
    # (Edge 실행 파일은 창을 띄우자마자 바로 끝나므로 프로세스로는 창 닫힘을 알 수 없다)
    _touch()
    while True:
        time.sleep(5)
        idle = time.time() - LAST_SEEN
        if idle > 180 and not WORK_LOCK.locked():  # 창을 최소화해도 신호가 느려질 뿐 끊기진 않도록 여유
            break
    srv.shutdown()


def _open_window(url: str, wait: bool) -> bool:
    """앱 창을 띄운다. wait=True 이고 창 닫힘을 감지할 수 있으면 True."""
    exe = _edge_path()
    if exe:
        profile = DATA_DIR / "window"
        args = [exe, f"--app={url}", "--window-size=1480,940", f"--user-data-dir={profile}",
                "--no-first-run", "--disable-features=Translate"]
        p = subprocess.Popen(args)
        if wait:
            p.wait()
            return True
        return False
    webbrowser.open(url)
    return False


if __name__ == "__main__":
    main()
