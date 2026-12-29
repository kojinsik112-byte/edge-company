"""다국어 자막 — 자막을 영어·일본어·중국어 등으로 번역해 SRT 로 저장하고, 원하면 한글 자막 아래 한 줄 더 굽는다.

번역 엔진 (품질 순):
  1. Claude API (키가 있을 때) — 문맥·고유명사·존댓말을 제대로 옮긴다.
  2. 오프라인 M2M100-418M (MIT, ctranslate2 int8, 첫 사용 때 467MB 내려받음) — 키 없을 때 '간이 번역'.
     고유명사가 자주 틀리므로 용어집(assets/glossary_translate.txt)으로 보호하고 문장 단위로 나눠 넣는다.
     화면에는 '간이 번역 — 내보내기 전 확인' 으로 솔직히 표시한다. (가짜 품질로 위장하지 않는다)

캐시: 프로젝트 폴더 `_translations.json` = {lang: {원문해시: 번역}}. 사람이 고친 번역(edits)이 캐시보다 우선.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .transcribe import Caption

logger = logging.getLogger("autoedit.translate")

# 코드 → (한국어 이름, 영어 이름, M2M100 코드)
LANGS: Dict[str, Tuple[str, str, str]] = {
    "en": ("영어", "English", "en"),
    "ja": ("일본어", "Japanese", "ja"),
    "zh": ("중국어(간체)", "Simplified Chinese", "zh"),
    "vi": ("베트남어", "Vietnamese", "vi"),
    "es": ("스페인어", "Spanish", "es"),
    "id": ("인도네시아어", "Indonesian", "id"),
    "th": ("태국어", "Thai", "th"),
}
# 번인 글꼴 — 한글 글꼴엔 가나·한자가 없어서 언어별 윈도우 기본 글꼴을 지정한다 (libass 가 없으면 대체 글꼴로 떨어진다)
LANG_FONT = {"ja": "Yu Gothic UI", "zh": "Microsoft YaHei UI", "th": "Leelawadee UI"}

M2M_REPO = "jncraton/m2m100_418M-ct2-int8"   # facebook/m2m100_418M 의 ctranslate2 int8 변환 (둘 다 MIT)
M2M_DIR_NAME = "m2m100-418M-int8"
M2M_FILES = ["model.bin", "sentencepiece.bpe.model", "shared_vocabulary.json", "config.json"]

_ASSETS = Path(__file__).resolve().parent.parent / "assets"


def model_dir() -> Path:
    return _ASSETS / "models" / M2M_DIR_NAME


def model_ready() -> bool:
    d = model_dir()
    return all((d / f).exists() for f in M2M_FILES)


def text_key(text: str) -> str:
    """원문 → 캐시 키 (공백·줄바꿈 정규화)."""
    norm = " ".join(text.split())
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


# ───────────────────────── 용어집 (고유명사 보호) ─────────────────────────


def load_glossary(path: Optional[Path] = None) -> Dict[str, Tuple[str, bool]]:
    """`한글=번역` 한 줄씩. `[names]` 절 아래는 고유명사(모든 언어에 그대로), `[en]` 절 아래는 영어 번역에만 쓰는 보통명사."""
    p = path or (_ASSETS / "glossary_translate.txt")
    out: Dict[str, Tuple[str, bool]] = {}
    if not p.exists():
        return out
    names = True
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower() in ("[names]", "[en]"):
            names = line.lower() == "[names]"
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() and v.strip():
            out[k.strip()] = (v.strip(), names)
    return out


def _apply_glossary(text: str, glossary: Dict[str, Tuple[str, bool]], *, names_only: bool) -> str:
    """긴 표제어부터 치환. names_only=True(일본어·중국어 등)면 고유명사만 바꾼다."""
    for k in sorted(glossary, key=len, reverse=True):
        v, is_name = glossary[k]
        if names_only and not is_name:
            continue
        text = text.replace(k, v)
    return text


_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")


def _split_sentences(text: str) -> List[str]:
    parts = [p.strip() for p in _SENT_SPLIT.split(" ".join(text.split())) if p.strip()]
    return parts or [text]


# ───────────────────────── 엔진 1: Claude ─────────────────────────


def _claude_key(smart_cfg) -> Optional[str]:
    try:
        from .smart_edit import _resolve_api_key

        return _resolve_api_key(smart_cfg)
    except Exception:  # noqa: BLE001
        return None


def _claude_translate(texts: Sequence[str], lang: str, glossary: Dict[str, Tuple[str, bool]], smart_cfg) -> List[str]:
    import anthropic

    key = _claude_key(smart_cfg)
    if not key:
        raise RuntimeError("API 키 없음")
    client = anthropic.Anthropic(api_key=key)
    name = LANGS[lang][1]
    gl = "\n".join(f"- {k} → {v}" for k, (v, is_name) in glossary.items() if is_name or lang == "en")
    out: List[str] = []
    B = 40
    for i in range(0, len(texts), B):
        chunk = texts[i:i + B]
        body = "\n".join(f"{n + 1}\t{' '.join(t.split())}" for n, t in enumerate(chunk))
        prompt = (
            f"Translate each numbered Korean subtitle line into natural, concise {name} suitable for on-screen subtitles "
            "(spoken register, keep numbers/units, no added explanation). Keep proper nouns as in the glossary. "
            "Return ONLY lines in the form `number<TAB>translation`, one per input line, same numbering.\n"
            + (f"\nGlossary:\n{gl}\n" if gl else "")
            + f"\nLines:\n{body}"
        )
        r = client.messages.create(model=smart_cfg.model, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
        text = "".join(getattr(b, "text", "") for b in r.content)
        got: Dict[int, str] = {}
        for line in text.splitlines():
            m = re.match(r"\s*(\d+)\s*[\t:.)]\s*(.+)", line)
            if m:
                got[int(m.group(1))] = m.group(2).strip()
        for n in range(len(chunk)):
            out.append(got.get(n + 1, ""))
    return out


# ───────────────────────── 엔진 2: 오프라인 M2M100 ─────────────────────────

_M2M_LOCK = threading.Lock()
_M2M: Dict[str, object] = {}
DOWNLOAD: Dict[str, object] = {"state": "idle", "pct": 0, "error": ""}   # 모델 내려받기 상태 (UI 표시용)
_M2M_TOTAL = 475 * 1024 * 1024


def ensure_model(progress: Optional[Callable[[float], None]] = None) -> Path:
    """오프라인 번역 모델을 assets/models 에 내려받는다 (한 번만, 약 467MB). 진행률은 폴더 크기로 잰다."""
    d = model_dir()
    if model_ready():
        return d
    from huggingface_hub import snapshot_download

    DOWNLOAD.update(state="running", pct=0, error="")
    d.mkdir(parents=True, exist_ok=True)
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
            pct = min(99.0, 100.0 * size / _M2M_TOTAL)
            DOWNLOAD["pct"] = round(pct, 1)
            if progress:
                progress(pct)
            stop.wait(1.0)

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    try:
        logger.info("번역 모델 내려받기 (M2M100-418M, 467MB, 한 번만)")
        snapshot_download(M2M_REPO, local_dir=str(d), allow_patterns=["*.bin", "*.json", "*.model", "*.txt", "README.md"])
        DOWNLOAD.update(state="done", pct=100)
    except Exception as exc:  # noqa: BLE001
        DOWNLOAD.update(state="error", error=str(exc)[:200])
        raise
    finally:
        stop.set()
    return d


def _ascii_path(p: Path) -> str:
    """윈도우 8.3 짧은 경로 (ASCII) — 없으면 그대로."""
    s = str(p)
    if os.name == "nt" and not s.isascii():
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.kernel32.GetShortPathNameW(s, buf, 260):
                return buf.value
        except Exception:  # noqa: BLE001
            pass
    return s


def _m2m():
    """(translator, sentencepiece) — 한 번만 로드. GPU(cuBLAS DLL 있으면) → 없으면 CPU int8."""
    with _M2M_LOCK:
        if "tr" in _M2M:
            return _M2M["tr"], _M2M["sp"]
        from .transcribe import _cuda_dll_dirs

        import ctranslate2
        import sentencepiece as spm

        d = ensure_model()
        # 한글 경로를 C 라이브러리가 못 열어서: 토크나이저는 바이트로, 모델 폴더는 8.3 짧은 경로로 준다
        sp = spm.SentencePieceProcessor(model_proto=(d / "sentencepiece.bpe.model").read_bytes())
        mdir = _ascii_path(d)
        tr = None
        if _cuda_dll_dirs():
            try:
                tr = ctranslate2.Translator(mdir, device="cuda", compute_type="int8_float16")
                src = [["__ko__"] + sp.encode("테스트", out_type=str) + ["</s>"]]
                tr.translate_batch(src, target_prefix=[["__en__"]], beam_size=1, max_decoding_length=8)
            except Exception as exc:  # noqa: BLE001
                logger.info("번역 GPU 실패 → CPU (%s)", str(exc)[:80])
                tr = None
        if tr is None:
            tr = ctranslate2.Translator(mdir, device="cpu", compute_type="int8", inter_threads=1, intra_threads=max(1, (os.cpu_count() or 4) - 1))
        _M2M["tr"], _M2M["sp"] = tr, sp
        return tr, sp


def _m2m_translate(texts: Sequence[str], lang: str, glossary: Dict[str, Tuple[str, bool]]) -> List[str]:
    """문장 단위로 나눠 번역 (M2M 은 두 문장을 주면 뒷문장을 자주 버린다) → 다시 합친다."""
    tr, sp = _m2m()
    names_only = lang in ("ja", "zh", "th")
    pieces: List[str] = []
    owner: List[int] = []
    for i, t in enumerate(texts):
        for s in _split_sentences(_apply_glossary(t, glossary, names_only=names_only)):
            pieces.append(s)
            owner.append(i)
    if not pieces:
        return ["" for _ in texts]
    src = [["__ko__"] + sp.encode(p, out_type=str) + ["</s>"] for p in pieces]
    tgt = LANGS[lang][2]
    res = tr.translate_batch(
        src, target_prefix=[[f"__{tgt}__"]] * len(src), beam_size=4, max_decoding_length=96,
        repetition_penalty=1.15, no_repeat_ngram_size=3, max_batch_size=16,
    )
    outs = [sp.decode([tok for tok in r.hypotheses[0] if not tok.startswith("__")]).strip() for r in res]
    joined = ["" for _ in texts]
    sep = "" if lang in ("ja", "zh", "th") else " "
    for i, o in zip(owner, outs):
        joined[i] = (joined[i] + sep + o).strip() if joined[i] else o
    return joined


# ───────────────────────── 번역 저장소 (프로젝트 캐시 + 사람이 고친 것) ─────────────────────────


@dataclass
class Engine:
    kind: str          # claude / offline
    label: str         # 화면 문구


def pick_engine(smart_cfg) -> Engine:
    if smart_cfg is not None and getattr(smart_cfg, "enabled", True) and _claude_key(smart_cfg):
        return Engine("claude", "AI 번역")
    return Engine("offline", "간이 번역 — 내보내기 전 확인")


class Translations:
    """프로젝트 하나의 번역 — 캐시(원문 해시)와 수정본을 들고, 없는 줄만 번역한다."""

    def __init__(self, store: Path, smart_cfg=None, edits: Optional[Dict[str, Dict[str, str]]] = None):
        self.store = Path(store)
        self.path = self.store / "_translations.json"
        self.smart_cfg = smart_cfg
        self.edits: Dict[str, Dict[str, str]] = {k: dict(v) for k, v in (edits or {}).items()}
        self.glossary = load_glossary()
        self.engine = pick_engine(smart_cfg)
        self.cache: Dict[str, Dict[str, str]] = {}
        if self.path.exists():
            try:
                self.cache = json.loads(self.path.read_text(encoding="utf-8")).get("cache", {})
            except Exception:  # noqa: BLE001
                self.cache = {}

    def _save(self) -> None:
        try:
            self.store.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"cache": self.cache, "engine": self.engine.kind}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def lookup(self, text: str, lang: str) -> Optional[str]:
        k = text_key(text)
        e = self.edits.get(lang, {}).get(k)
        if e:
            return e
        return self.cache.get(lang, {}).get(k) or None

    def ensure(self, texts: Iterable[str], lang: str, progress: Optional[Callable[[float], None]] = None) -> None:
        """없는 원문만 번역해 캐시에 넣는다."""
        if lang not in LANGS:
            raise ValueError(f"지원하지 않는 언어: {lang}")
        todo: List[str] = []
        seen = set()
        for t in texts:
            t = " ".join(t.split())
            if not t:
                continue
            k = text_key(t)
            if k in seen or self.lookup(t, lang):
                continue
            seen.add(k)
            todo.append(t)
        if not todo:
            return
        t0 = time.time()
        if self.engine.kind == "claude":
            try:
                out = _claude_translate(todo, lang, self.glossary, self.smart_cfg)
            except Exception as exc:  # noqa: BLE001
                logger.warning("AI 번역 실패 → 간이 번역으로: %s", str(exc)[:120])
                self.engine = Engine("offline", "간이 번역 — 내보내기 전 확인")
                out = _m2m_translate(todo, lang, self.glossary)
        else:
            out = _m2m_translate(todo, lang, self.glossary)
        bucket = self.cache.setdefault(lang, {})
        for t, o in zip(todo, out):
            if o:
                bucket[text_key(t)] = o
        self._save()
        logger.info("번역 %s %d줄 (%s, %.1f초)", LANGS[lang][0], len(todo), self.engine.label, time.time() - t0)
        if progress:
            progress(100.0)

    def lines(self, captions: Sequence[Caption], lang: str) -> List[Optional[str]]:
        return [self.lookup(c.text, lang) for c in captions]


# ───────────────────────── 출력: SRT · 이중 자막 ASS ─────────────────────────


def write_srt(captions: Sequence[Caption], lines: Sequence[Optional[str]], out_path: Path) -> Path:
    from .transcribe import fmt_timestamp

    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows: List[str] = []
    n = 0
    for c, t in zip(captions, lines):
        if not t:
            continue
        n += 1
        rows += [str(n), f"{fmt_timestamp(c.start)} --> {fmt_timestamp(c.end)}", t, ""]
    out_path.write_text("\n".join(rows), encoding="utf-8")
    return out_path


def _t(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600); m = int(sec % 3600 // 60); s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def trans_ass_parts(
    captions: Sequence[Caption], lines: Sequence[Optional[str]], width: int, height: int, lang: str,
    *, style_key: Optional[str] = None, pos: str = "bottom", align: str = "center", scale: int = 100, offset: float = 0.0,
) -> Tuple[List[str], List[str]]:
    """이중 자막 (Style 줄, Dialogue 줄) — 한글 자막(Main) 바로 아래, 글자 55% 크기. 자막과 같은 libass 패스로 굽는다."""
    from .styles import ALIGNS, POSITIONS, ass_color, get_style, resolve_font

    ev = [(c, t) for c, t in zip(captions, lines) if t]
    if not ev:
        return [], []
    st = resolve_font(get_style(style_key))
    vertical = height > width
    fs_main = int(round((width * st.size_v) if vertical else (height * st.size)) * scale / 100)
    fs = max(14, int(fs_main * 0.55))
    margin_v = int(round(height * (st.pos_v if vertical else st.pos)))
    margin_lr = max(20, int(width * 0.06))
    off = int(height * offset / 100)
    font = LANG_FONT.get(lang, st.font)
    outline = max(1.0, fs * 0.075)
    style = (
        f"Style: Trans,{font},{fs},{ass_color(st.text)},{ass_color(st.text)},{ass_color('#101418', 0x28)},"
        f"{ass_color('#000000', 0x80)},0,0,0,0,100,100,0,0,1,{outline:.1f},0,2,{margin_lr},{margin_lr},0,1"
    )
    pos = pos if pos in POSITIONS else "bottom"
    align = align if align in ALIGNS else "center"
    x = {"left": margin_lr, "center": width // 2, "right": width - margin_lr}[align]
    gap = int(height * 0.012)
    if pos == "bottom":
        an = {"left": 7, "center": 8, "right": 9}[align]           # 위쪽 기준점 → 한글 자막 아래에 붙는다
        y = height - margin_v + gap - off
    elif pos == "middle":
        an = {"left": 7, "center": 8, "right": 9}[align]
        y = height // 2 + int(fs_main * 1.35) - off
    else:
        an = {"left": 1, "center": 2, "right": 3}[align]           # 한글이 위에 있으면 번역은 화면 아래
        y = height - int(height * 0.055)
    events: List[str] = []
    for c, t in ev:
        events.append(
            f"Dialogue: 2,{_t(c.start)},{_t(c.end)},Trans,,0,0,0,,{{\\an{an}\\pos({x},{y})\\fad(80,80)}}{_esc(t)}"
        )
    return [style], events


def public_langs() -> List[Dict[str, str]]:
    return [{"code": k, "name": v[0]} for k, v in LANGS.items()]
