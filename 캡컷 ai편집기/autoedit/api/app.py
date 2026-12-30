"""엣지 스튜디오 2.0 API — FastAPI.

studio/server.py 의 함수·전역(JOBS, WORK_LOCK, build_config, _run_analyze, _run_render …)을 그대로 쓴다.
새로 더한 것:
  · GET /api/jobs/{id}/events   — SSE. 진행 상태 + '편집자 중계'(무음 12곳을 잘라냈어요 …)
  · POST /api/jobs               — 파일 경로로 작업 만들기 (Tauri 드롭존은 경로를 준다, 복사 없음)
  · GET /api/media               — Range 지원 스트리밍 (미리보기 <video> 탐색용)
  · POST /api/jobs/{id}/sentences — 대본 패널의 문장 켜기/끄기 → 컷 다시 적용 (Descript 방식)
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from .. import ffmpeg as ff
from ..studio import server as st
from ..utils import logger

app = FastAPI(title="엣지 스튜디오 2.0 API", version="2.0.0")


@app.on_event("startup")
def _startup() -> None:
    """ffmpeg 를 미리 준비한다 — 프로젝트 열기(길이 재기)도 분석 전에 ffprobe 를 쓴다."""
    try:
        ff.ensure_ffmpeg()
    except Exception:  # noqa: BLE001
        pass
    # 앱이 꺼지며 끊긴 분석이 있으면 이어서 돌린다 — 화면은 /api/init 의 active 로 그 작업에 붙는다
    # 완료 카톡 알림 설정 파일 (DATA_DIR/kakao.json). 개발 PC 는 저장소 .env 의 키를 1회 가져온다
    from .. import notify

    notify.set_store(st.DATA_DIR / "kakao.json")
    try:
        notify.import_from_env(st.APP_ROOT.parent / "design-division" / ".env")
    except Exception:  # noqa: BLE001
        pass
    # 일괄 편집 큐 — 엔진이 다시 떴으면 남은 영상부터 이어서
    try:
        st.BATCH.load()
        st.BATCH.resume(_batch_item)
    except Exception as exc:  # noqa: BLE001
        logger.warning("일괄 편집 이어하기 실패: %s", exc)
    try:
        st.resume_inflight(_new_job)
    except Exception as exc:  # noqa: BLE001
        logger.warning("끊긴 분석 이어받기 실패: %s", exc)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost",
                   "http://localhost:1420", "http://127.0.0.1:1420", "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Faces"],
)

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts")


def _job(jid: str) -> st.Job:
    job = st.JOBS.get(jid)
    if not job:
        raise HTTPException(404, "작업이 없습니다")
    return job


def _busy() -> JSONResponse:
    return JSONResponse(st._busy_json(), status_code=409)


# ───────────────────────────── 편집자 중계 ─────────────────────────────

_NARRATE = [
    (r"비속어 (\d+)곳", lambda m: f"비속어 {m.group(1)}곳을 삐 처리했어요"),
    (r"비속어 삐: 가릴 말 없음", lambda m: "비속어는 없었어요"),
    (r"번역 모델 내려받기", lambda m: "번역 모델을 처음 한 번 내려받고 있어요 (467MB)"),
    (r"번역 (\S+) (\d+)줄", lambda m: f"{m.group(1)} 자막 {m.group(2)}줄을 번역했어요"),
    (r"HDR\(.*?\) 영상 → SDR", lambda m: "폰 HDR 영상이라 색을 일반 화면용으로 맞췄어요"),
    (r"오디오 개선", lambda m: "잡음을 줄이고 소리 크기를 유튜브 기준으로 맞췄어요"),
    (r"Whisper 모델 로딩: (\S+)", lambda m: "받아쓰기를 시작할게요"),
    (r"자막 인식 중\.\.\. (\d+)%", lambda m: f"받아쓰는 중… {m.group(1)}%"),
    (r"자막 구간 (\d+)개 생성", lambda m: f"문장 {m.group(1)}개를 받아 적었어요"),
    (r"받아쓰기 환각 의심 → 제외", lambda m: "말하지 않은 문장 하나를 걸러냈어요"),
    (r"추임새 (\d+)곳 제거", lambda m: f"추임새 {m.group(1)}곳을 잘라냈어요"),
    (r"과감한 컷\(.*?\): (\d+)구간 유지, 추임새/반복 (\d+)개 제거", lambda m: f"말하는 {m.group(1)}구간만 남기고 반복·추임새 {m.group(2)}개를 뺐어요"),
    (r"무음 구간 자동 컷", lambda m: "조용한 구간을 찾고 있어요"),
    (r"편집 결과: (\S+) → (\S+) \((\d+)% 단축\)", lambda m: f"{m.group(1)} → {m.group(2)}, {m.group(3)}% 짧아졌어요"),
    (r"AI 오타교정 (\d+)줄", lambda m: f"자막 {m.group(1)}줄의 오타를 고쳤어요"),
    (r"AI 스마트 편집 건너뜀", lambda m: "AI 키가 없어 반복 문장은 글자 비교로만 찾았어요"),
    (r"자막 번인", lambda m: "자막을 입히고 있어요"),
    (r"효과음 (\d+)개 (삽입|믹스)", lambda m: f"효과음 {m.group(1)}개를 깔았어요"),
    (r"전문가 컷: (\d+)구간, 컷 (\d+)곳", lambda m: f"컷 {m.group(2)}곳을 크로스페이드로 부드럽게 이었어요"),
    (r"숏츠 (\d+)/(\d+) 생성", lambda m: f"숏츠 {m.group(1)}/{m.group(2)}를 만들고 있어요"),
    (r"썸네일 생성", lambda m: "썸네일을 고르고 있어요"),
    (r"가리기 스캔:", lambda m: "얼굴과 번호판을 찾고 있어요"),
    (r"가리기 적용: 얼굴 (\d+)명 · 번호판 (\d+)개", lambda m: f"얼굴 {m.group(1)}명·번호판 {m.group(2)}개를 가리고 있어요"),
    (r"인포카드 (\d+)개", lambda m: f"숫자·챕터 카드 {m.group(1)}개를 얹어요"),
    (r"인트로/아웃트로/BGM", lambda m: "배경음악과 인트로를 붙이고 있어요"),
]


def narration(job: st.Job) -> List[str]:
    """작업 로그 → 사람 편집자가 말하듯 중계 문장 (최근 순서대로, 중복 제거)."""
    out: List[str] = []
    for line in job.log[-120:]:
        msg = line[9:] if len(line) > 9 else line
        for pat, fn in _NARRATE:
            m = re.search(pat, msg)
            if m:
                s = fn(m)
                if not out or out[-1] != s:
                    if s.startswith("받아쓰는 중") and out and out[-1].startswith("받아쓰는 중"):
                        out[-1] = s
                    else:
                        out.append(s)
                break
    return out[-12:]


def public(job: st.Job) -> Dict[str, Any]:
    d = job.public()
    d["narration"] = narration(job)
    d["cut"] = job.cut
    return d


# ───────────────────────────── 기본 ─────────────────────────────


@app.get("/api/setup")
def setup_state(model: Optional[str] = None):
    """첫 실행 준비 상태 — GPU·음성 인식 모델·디스크·온보딩 여부."""
    from .. import setup_tools as su

    settings = st.load_settings()
    name = model or str(settings.get("accuracy") or "large-v3")
    return {
        "onboarded": bool(settings.get("onboarded", False)),
        "version": st.APP_VERSION,
        "model": su.model_status(name),
        "models": [{"key": k, "label": su.MODEL_LABEL[k], "size_mb": v, "ready": su.model_status(k)["ready"]}
                   for k, v in su.MODEL_SIZE_MB.items()],
        "disk_free_gb": su.disk_free_gb(),
        **su.gpu_info(),
    }


@app.post("/api/setup/model")
def setup_model(body: Dict[str, Any] = Body(default={})):
    """음성 인식 모델 내려받기 시작 (진행률은 GET /api/setup)."""
    from .. import setup_tools as su

    name = str(body.get("model") or st.load_settings().get("accuracy") or "large-v3")
    st.save_settings({"accuracy": name})
    return su.prepare_model(name)


@app.post("/api/setup/done")
def setup_done():
    st.save_settings({"onboarded": True})
    return {"ok": True}


@app.get("/api/ping")
def ping(alive: Optional[str] = None):
    if alive:
        st._touch()
    return {"ok": True, "app": "edge-studio", "version": st.APP_VERSION, "api": 2}


def fx_catalog() -> Dict[str, Any]:
    from .. import beauty, fx, texts

    return {"zooms": [{"key": k, "label": v[0], "desc": v[1]} for k, v in fx.ZOOMS.items()], "image_fx": fx.IMAGE_FX, "texts": texts.public(),
            "faces": [{"key": k, "label": v[0], "values": v[1]} for k, v in beauty.FACE_LOOKS.items()],
            "grades": [{"key": k, "label": v[0], "values": v[1]} for k, v in beauty.GRADES.items()]}


@app.get("/api/init")
def init():
    from ..bgm import MOODS, user_tracks
    from ..director import GENRES
    from ..sfx import SFX_LIST
    from ..styles import ANIMS, EMPHASIS, STYLES, font_available

    return {
        "settings": st.load_settings(),
        "api_key": st.has_api_key(),
        "langs": __import__("autoedit.translate", fromlist=["public_langs"]).public_langs(),
        "styles": [
            {"key": s.key, "label": s.label, "desc": s.desc, "font_ok": font_available(s.font), "text": s.text,
             "active": s.active, "keyword": s.keyword, "box": s.box, "box_color": s.box_color, "glow": s.glow,
             "size": s.size, "size_v": s.size_v, "max_chars": s.max_chars, "max_chars_v": s.max_chars_v,
             "outline": s.outline, "outline_color": s.outline_color, "font": s.font, "bold": s.bold,
             "anim": s.anim, "pos": s.pos, "pos_v": s.pos_v}
            for s in STYLES.values()
        ],
        "anims": ANIMS,
        "fonts": font_files(),
        "emphasis": EMPHASIS,
        "sfx": {k: v[0] for k, v in SFX_LIST.items()},
        "sfx_desc": {k: v[1] for k, v in SFX_LIST.items()},
        "sfx_groups": _sfx_groups(),
        "fx": fx_catalog(),
        "projects": st.list_projects(),
        "genres": [{"key": g.key, "label": g.label, "desc": g.desc} for g in GENRES.values()],
        "bgm_moods": {k: v[0] for k, v in MOODS.items()},
        "bgm_desc": {k: v[1] for k, v in MOODS.items()},
        "bgm_files": [p.name for p in user_tracks(st.APP_ROOT / "assets")],
        "out_root": str(st.OUT_ROOT),
        "active": public(st.ACTIVE_JOB) if st.ACTIVE_JOB else None,
    }


@app.post("/api/settings")
def settings(body: Dict[str, Any] = Body(...)):
    return st.save_settings(body)


@app.get("/api/active")
def active():
    return {"job": public(st.ACTIVE_JOB) if st.ACTIVE_JOB else None}


@app.get("/api/projects")
def projects():
    return st.list_projects()


@app.post("/api/projects/open")
def project_open(body: Dict[str, Any] = Body(...)):
    d = Path(body.get("dir", ""))
    if not st._allowed(d) or not (d / "_project.json").exists():
        raise HTTPException(400, "프로젝트를 열 수 없습니다")
    return public(st.open_project(d))


@app.post("/api/open")
def open_path(body: Dict[str, Any] = Body(...)):
    p = Path(body.get("path", ""))
    if not st._allowed(p) or not p.exists():
        raise HTTPException(400, "열 수 없습니다")
    if p.is_file():
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        os.startfile(str(p))  # type: ignore[attr-defined]
    return {"ok": True}


# ───────────────────────────── 작업 만들기 ─────────────────────────────


def _new_job(src: Path) -> st.Job:
    if not src.exists() or src.suffix.lower() not in VIDEO_EXT:
        raise HTTPException(400, "영상 파일이 아니에요 (mp4·mov·mkv·avi·webm)")
    job = st.Job(src, st._safe_name(src.stem))
    try:
        ff.ensure_ffmpeg()
        job.duration = ff.probe_duration(src)
        job.poster = st._poster(src, st.PREVIEWS / f"{job.id}_poster.jpg", min(3.0, job.duration / 3))
    except Exception:  # noqa: BLE001
        pass
    st.JOBS[job.id] = job
    return job


@app.post("/api/jobs")
def job_create(body: Dict[str, Any] = Body(...)):
    """경로로 작업 만들기 (Tauri 드롭존). 원본은 복사하지 않고 그 자리에서 편집한다."""
    return public(_new_job(Path(body.get("path", ""))))


@app.put("/api/upload")
async def upload(request: Request, name: str = Query("video.mp4")):
    """브라우저 개발 모드용 업로드 (스트리밍 저장)."""
    stem, ext = os.path.splitext(os.path.basename(name))
    ext = ext.lower() if ext.lower() in VIDEO_EXT else ".mp4"
    dst = st.UPLOADS / f"{st._safe_name(stem)}{ext}"
    with open(dst, "wb") as f:
        async for chunk in request.stream():
            f.write(chunk)
    return public(_new_job(dst))


@app.post("/api/pick")
def pick():
    picked = st._pick_file()
    if not picked:
        return {"cancelled": True}
    return public(_new_job(Path(picked)))


@app.post("/api/pick-dir")
def pick_dir(body: Dict[str, Any] = Body(default={})):
    picked = st._pick_dir(str(body.get("title") or "폴더 선택"))
    return {"path": picked} if picked else {"cancelled": True}


# ───────────────────────────── 일괄 편집 ─────────────────────────────


def _batch_item(item: Dict[str, Any], options: Dict[str, Any], batch: st.Batch) -> None:
    st.run_batch_item(item, options, batch, _new_job)


@app.get("/api/batch")
def batch_get():
    return st.BATCH.public()


@app.post("/api/batch")
def batch_start(body: Dict[str, Any] = Body(...)):
    """영상 여러 개(또는 폴더)를 순서대로 완성본까지. options = 지금 화면 설정 그대로."""
    opts = {**st.load_settings(), **(body.get("options") or {})}
    st.save_settings(opts)
    try:
        return st.BATCH.start([str(p) for p in body.get("paths") or []], opts, bool(body.get("notify", True)), _batch_item)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(409 if isinstance(exc, RuntimeError) else 400, str(exc))


@app.post("/api/batch/cancel")
def batch_cancel():
    st.BATCH.cancel()
    return st.BATCH.public()


@app.post("/api/batch/resend")
def batch_resend():
    """끝난 일괄 편집 보고를 카카오톡으로 다시 보내기."""
    from .. import notify

    b = st.BATCH
    if b.state != "done" or not b.report:
        raise HTTPException(409, "보낼 보고가 없어요")
    b.report_sent = notify.send_to_me(b.report)
    b._save()
    return b.public()


@app.post("/api/batch/clear")
def batch_clear():
    st.BATCH.clear()
    return st.BATCH.public()


@app.post("/api/batch/expand")
def batch_expand(body: Dict[str, Any] = Body(...)):
    """놓은 파일·폴더 → 실제로 돌 영상 목록 (화면에서 시작 전에 보여주려고)."""
    files = st.Batch.expand([str(p) for p in body.get("paths") or []])
    out = []
    for f in files:
        try:
            d = ff.probe_duration(f)
        except Exception:  # noqa: BLE001
            d = 0
        out.append({"src": str(f), "name": f.stem, "duration": round(d, 1)})
    return {"files": out}


# ───────────────────────────── 완료 알림 (카카오톡) ─────────────────────────────


@app.get("/api/notify/kakao")
def kakao_status():
    from .. import notify

    return notify.status()


@app.post("/api/notify/kakao/key")
def kakao_key(body: Dict[str, Any] = Body(...)):
    from .. import notify

    key = str(body.get("rest_key") or "").strip()
    if len(key) < 16:
        raise HTTPException(400, "REST API 키가 짧아요 — developers.kakao.com 앱의 REST API 키를 붙여 넣어 주세요")
    return {"url": notify.set_rest_key(key, str(body.get("client_secret") or ""))}


@app.post("/api/notify/kakao/code")
def kakao_code(body: Dict[str, Any] = Body(...)):
    from .. import notify

    ok = notify.exchange_code(str(body.get("code") or ""))
    return {"ok": ok, **notify.status()}


@app.post("/api/notify/kakao/test")
def kakao_test():
    from .. import notify

    ok = notify.send_to_me(f"[엣지 스튜디오] 알림 연결 확인 · {time.strftime('%m/%d %H:%M')}\n일괄 편집이 끝나면 이 창으로 보고가 와요.")
    return {"ok": ok, **notify.status()}


@app.delete("/api/notify/kakao")
def kakao_disconnect():
    from .. import notify

    notify.disconnect()
    return notify.status()


# ───────────────────────────── B롤 라이브러리 ─────────────────────────────


@app.get("/api/broll/scan")
def broll_scan(dir: str = Query("")):
    """B롤 폴더 → 키워드(하위 폴더 이름)별 개수·대표 사진."""
    return st.broll_scan(dir)


@app.post("/api/broll/plan")
def broll_plan(body: Dict[str, Any] = Body(...)):
    """지금 자막·설정으로 B롤이 어디에 깔릴지 — 완성본과 같은 규칙(broll.plan_broll)."""
    from ..broll import plan_broll
    from ..transcribe import captions_from_json

    cfg = st.build_config({**st.load_settings(), **(body.get("options") or {})}).broll
    if not cfg.enabled:
        return {"cues": []}
    caps = captions_from_json(body.get("captions") or [])
    cues = plan_broll(caps, cfg, float(body.get("total") or 0))
    return {"cues": [c.public() for c in cues]}


# ───────────────────────────── 작업 상태 ─────────────────────────────


@app.get("/api/jobs/{jid}")
def job_get(jid: str):
    return public(_job(jid))


@app.get("/api/jobs/{jid}/events")
async def job_events(jid: str, request: Request):
    """SSE: 상태가 바뀔 때마다 작업 전체를 보낸다 (진행률·단계·편집자 중계)."""
    job = _job(jid)

    async def gen():
        last = ""
        while True:
            if await request.is_disconnected():
                break
            cur = json.dumps(public(job), ensure_ascii=False)
            if cur != last:
                last = cur
                yield f"data: {cur}\n\n"
            if job.stage in ("review", "done", "error") and not st.WORK_LOCK.locked():
                yield "event: end\ndata: {}\n\n"
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/jobs/{jid}/captions")
def captions_get(jid: str):
    job = _job(jid)
    return {"captions": job.captions, "keywords": job.keywords, "overlays": job.overlays, "cut": job.cut, **job.extras()}


@app.post("/api/jobs/{jid}/extras")
def extras_put(jid: str, body: Dict[str, Any] = Body(...)):
    """이 영상에만 해당하는 선택 — 챕터 제목·뺀 카드·안 가릴 사람. 프로젝트 파일에 저장."""
    job = _job(jid)
    if isinstance(body.get("cards_titles"), dict):
        job.cards_titles = {str(k): str(v)[:20] for k, v in body["cards_titles"].items() if str(v).strip()}
    if isinstance(body.get("cards_skip"), list):
        job.cards_skip = [str(x) for x in body["cards_skip"]]
    if isinstance(body.get("privacy_skip"), list):
        job.privacy_skip = [str(x) for x in body["privacy_skip"]]
    if isinstance(body.get("bleep_skip"), list):
        job.bleep_skip = [str(x) for x in body["bleep_skip"]]
    if isinstance(body.get("bleep_words"), list):
        job.bleep_words = [str(x).strip()[:20] for x in body["bleep_words"] if str(x).strip()][:50]
    if isinstance(body.get("trans_edits"), dict):
        job.trans_edits = {str(k): {str(a): str(b)[:300] for a, b in v.items() if str(b).strip()} for k, v in body["trans_edits"].items() if isinstance(v, dict)}
    if isinstance(body.get("items"), list):
        from ..fx import clean_items

        job.items = clean_items(body["items"][:500])
    if isinstance(body.get("look"), dict):
        from ..beauty import clean_look

        job.look = {k: v for k, v in clean_look(body["look"]).items() if v}
    if isinstance(body.get("canvas"), dict):
        from ..compose import clean_canvas

        job.canvas = clean_canvas(body["canvas"])
    if job.out_dir.exists():
        st._save_project(job)
    return {"ok": True, **job.extras()}


# ───────────────────────────── 꾸미기: 사진 · 인물 보정 (2.4) ─────────────────────────────


@app.put("/api/jobs/{jid}/image")
async def image_add(jid: str, request: Request, name: str = Query("사진.png")):
    """사진을 프로젝트 폴더로 복사한다 (원본을 지우거나 옮겨도 프로젝트가 깨지지 않게)."""
    from ..fx import import_image

    job = _job(jid)
    data = await request.body()
    if len(data) > 80_000_000:
        raise HTTPException(413, "사진이 너무 커요 (80MB 까지)")
    try:
        p = import_image(data, job.out_dir / "_images", name)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "사진으로 열 수 없는 파일이에요 (PNG · JPG · WEBP 를 넣어 주세요)")
    from PIL import Image

    with Image.open(p) as im:
        return {"path": str(p), "w": im.width, "h": im.height}


@app.post("/api/jobs/{jid}/look.jpg")
def look_still(jid: str, body: Dict[str, Any] = Body(...)):
    """멈춘 화면에 보정을 입힌 사진 한 장 — 완성본과 같은 계산. 얼굴을 몇 명 찾았는지는 X-Faces 머리글."""
    import cv2

    from .. import compose
    from ..beauty import clean_look

    job = _job(jid)
    if not job.clean_video:
        raise HTTPException(404, "영상이 없어요")
    t = max(0.0, float(body.get("t") or 0))
    bgr = _still(str(job.clean_video), Path(job.clean_video).stat().st_mtime_ns, round(t, 2))
    if bgr is None:
        raise HTTPException(404, "화면을 읽지 못했어요")
    out, n = compose.look_frame(bgr, clean_look(body.get("look") or {}), side=int(body.get("side") or 1080))
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 93])
    return Response(content=buf.tobytes(), media_type="image/jpeg", headers={"X-Faces": str(n), "Cache-Control": "no-store"})


@functools.lru_cache(maxsize=4)
def _still(path: str, mtime: int, t: float):
    from .. import compose

    return compose.grab(Path(path), t)


@app.post("/api/jobs/{jid}/look-clip")
def look_clip(jid: str, body: Dict[str, Any] = Body(...)):
    """보정을 입혀 재생해 볼 가벼운 영상 만들기 (스레드). 상태는 GET 으로."""
    from ..beauty import clean_look

    job = _job(jid)
    if body.get("cancel"):
        st.LOOK_CANCEL[job.id] = True
        return job.look_state
    look = clean_look(body.get("look") or {})
    out = st.look_clip_path(job, look)
    if out.exists():
        job.look_state = {"state": "done", "pct": 100, "error": "", "file": str(out)}
        return job.look_state
    if st.WORK_LOCK.locked():
        return _busy()
    st.LOOK_CANCEL.pop(job.id, None)
    job.look_state = {"state": "running", "pct": 0, "error": ""}
    threading.Thread(target=st._run_look, args=(job, look), daemon=True).start()
    return job.look_state


@app.get("/api/jobs/{jid}/look-clip")
def look_clip_state(jid: str):
    return _job(jid).look_state


@app.get("/api/fx-lines/{i}.png")
def fx_lines(i: int, w: int = 720, h: int = 1280):
    import cv2

    from ..fx import lines_png

    ok, buf = cv2.imencode(".png", lines_png(max(0, min(5, i)), max(64, min(1920, w)), max(64, min(1920, h))))
    return Response(content=buf.tobytes(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.post("/api/jobs/{jid}/privacy-scan")
def privacy_scan(jid: str, body: Dict[str, Any] = Body(default={})):
    """얼굴·번호판 찾기 (스레드). 진행률은 GET /api/jobs/{id}/privacy 로."""
    job = _job(jid)
    if st.WORK_LOCK.locked():
        return _busy()
    faces, plates = bool(body.get("faces", True)), bool(body.get("plates", True))
    job.privacy_scan = {"state": "running", "pct": 0, "error": ""}
    threading.Thread(target=st._run_privacy_scan, args=(job, faces, plates), daemon=True).start()
    return st.privacy_state(job, {**st.load_settings(), **(body.get("options") or {})})


@app.get("/api/jobs/{jid}/privacy")
def privacy_get(jid: str, faces: int = 0, plates: int = 0, keep_main: int = 1):
    job = _job(jid)
    return st.privacy_state(job, {"privacy_faces": bool(faces), "privacy_plates": bool(plates), "privacy_keep_main": bool(keep_main)})


@app.post("/api/bleep-plan")
def bleep_plan(body: Dict[str, Any] = Body(...)):
    """지금 자막·설정으로 어디를 삐 처리할지 — 완성본과 같은 규칙(bleep.plan_bleep). 가린 글자도 같이."""
    from ..bleep import mask_captions, plan_bleep
    from ..transcribe import captions_from_json

    opts = {**st.load_settings(), **(body.get("options") or {})}
    level = "all" if opts.get("bleep_level") == "all" else "strong"
    words = [str(x) for x in (body.get("words") or []) if str(x).strip()]
    caps = captions_from_json(body.get("captions") or [])
    hits = plan_bleep(caps, level=level, extra=words, skip=[str(x) for x in (body.get("skip") or [])])
    masked = mask_captions(caps, hits, level=level, extra=words) if hits else caps
    return {"hits": [h.public() for h in hits], "masked": [c.text for c in masked], "level": level}


@app.post("/api/jobs/{jid}/translate")
def translate_start(jid: str, body: Dict[str, Any] = Body(default={})):
    """번역 시작 (스레드). 상태는 POST /api/jobs/{id}/translate-lines 로."""
    job = _job(jid)
    if st.WORK_LOCK.locked():
        return _busy()
    langs = [str(x) for x in (body.get("langs") or [])]
    if not langs:
        return {"ok": False, "error": "언어를 고르세요"}
    job.translate_state = {"state": "running", "pct": 0, "error": "", "langs": langs}
    threading.Thread(target=st._run_translate, args=(job, langs), daemon=True).start()
    return {"ok": True, **job.translate_state}


@app.post("/api/jobs/{jid}/translate-lines")
def translate_lines(jid: str, body: Dict[str, Any] = Body(...)):
    """지금 자막에 맞는 번역(캐시) + 번역 상태. body = {captions, langs}"""
    job = _job(jid)
    return st.translate_lines(job, body.get("captions") or [], [str(x) for x in (body.get("langs") or [])])


@app.post("/api/jobs/{jid}/translate-edit")
def translate_edit(jid: str, body: Dict[str, Any] = Body(...)):
    """번역 한 줄 고치기 — 원문 해시로 저장 (빈 값이면 자동 번역으로 되돌림)."""
    from ..translate import text_key

    job = _job(jid)
    lang, src, text = str(body.get("lang") or ""), str(body.get("src") or ""), str(body.get("text") or "").strip()
    if not lang or not src:
        raise HTTPException(400, "lang, src 가 필요해요")
    bucket = job.trans_edits.setdefault(lang, {})
    k = text_key(src)
    if text:
        bucket[k] = text[:300]
    else:
        bucket.pop(k, None)
    if job.out_dir.exists():
        st._save_project(job)
    return {"ok": True, "trans_edits": job.trans_edits}


@app.post("/api/cards-plan")
def cards_plan(body: Dict[str, Any] = Body(...)):
    """지금 자막·설정으로 어떤 카드가 어디에 얹히는지 — 완성본과 같은 규칙(infocards.plan_cards)."""
    from ..infocards import plan_cards
    from ..transcribe import captions_from_json

    cfg = st.build_config({**st.load_settings(), **(body.get("options") or {})}).infocards
    cfg.skip = [str(x) for x in (body.get("skip") or [])]
    cfg.titles = {str(k): str(v) for k, v in (body.get("titles") or {}).items()}
    if not (cfg.numbers or cfg.chapters):
        return {"cards": []}
    caps = captions_from_json(body.get("captions") or [])
    cards = plan_cards(caps, float(body.get("total") or 0), cfg)
    return {"cards": [c.public() for c in cards]}


@app.post("/api/jobs/{jid}/captions")
def captions_put(jid: str, body: Dict[str, Any] = Body(...)):
    job = _job(jid)
    job.captions = body.get("captions", [])
    if isinstance(body.get("overlays"), list):
        job.overlays = body["overlays"]
    if job.out_dir.exists():
        st._save_project(job)
    return {"ok": True, "saved": time.strftime("%H:%M:%S")}


@app.post("/api/jobs/{jid}/analyze")
def analyze(jid: str, body: Dict[str, Any] = Body(default={})):
    job = _job(jid)
    if st.WORK_LOCK.locked():
        return _busy()
    opts = {**st.load_settings(), **body.get("options", {})}
    st.save_settings(opts)
    job.stage, job.error, job.progress = "analyzing", "", 0  # 스레드가 뜨기 전에 상태를 바꿔 둬야 SSE 가 바로 끝나지 않는다
    st.mark_inflight(job, body.get("options", {}))
    threading.Thread(target=st._run_analyze, args=(job, opts), daemon=True).start()
    return public(job)


@app.post("/api/jobs/{jid}/render")
def render(jid: str, body: Dict[str, Any] = Body(default={})):
    job = _job(jid)
    if st.WORK_LOCK.locked():
        return _busy()
    opts = {**st.load_settings(), **body.get("options", {})}
    st.save_settings(opts)
    if isinstance(body.get("overlays"), list):
        job.overlays = body["overlays"]
    if isinstance(body.get("captions"), list):
        job.captions = body["captions"]
    job.stage, job.error, job.progress = "rendering", "", 0
    threading.Thread(target=st._run_render, args=(job, opts), daemon=True).start()
    return public(job)


def _recut(job: st.Job, new_keep_raw: List, captions: Optional[List], overlays: Optional[List]) -> Dict[str, Any]:
    from .. import timeline as tl
    from ..transcribe import captions_from_json, captions_to_list

    if not job.cut:
        raise HTTPException(400, "컷 정보가 없는 작업이에요 (새로 분석한 영상부터 가능)")
    total = float(job.cut["total"])
    old_keep = tl.normalize(job.cut["keep"], total)
    new_keep = tl.normalize(new_keep_raw, total)
    if not new_keep:
        raise HTTPException(400, "남길 구간이 없어요")
    caps = captions_from_json(captions if captions is not None else job.captions)
    ovs = overlays if overlays is not None else (job.overlays or [])
    cfg = st.build_config(st.load_settings())
    tmp = job.out_dir / f"{job.name}_clean_new.mp4"
    tl.recut(Path(job.cut["source"]), new_keep, tmp, cfg.output, pro=job.cut.get("pro"))
    # 미리보기가 clean 파일을 아직 읽고 있으면(Windows 공유 잠금) 잠깐 기다렸다 바꾼다.
    # 미디어 응답은 한 번에 최대 8MB 만 내주므로 잠금은 금방 풀린다.
    target = job.out_dir / f"{job.name}_clean.mp4"
    for n in range(20):
        try:
            tmp.replace(target)
            break
        except PermissionError:
            if n == 19:
                raise HTTPException(409, "영상 파일을 아직 다른 곳에서 쓰고 있어요. 잠시 뒤 다시 눌러 주세요")
            time.sleep(0.4)
    job.clean_video = target
    new_caps = tl.remap_captions(caps, old_keep, new_keep)
    restored = tl.restored_ranges(old_keep, new_keep)
    added: List = []
    if restored:
        # ① 엔진이 잘라냈던 문장(원본 시간·글자 보관)이 살아나면 받아쓰기 없이 그대로 되돌린다
        dropped = list(job.cut.get("dropped") or [])
        reuse: List = []
        for d in dropped:
            mid = (float(d["start"]) + float(d["end"])) / 2
            if any(a - 0.05 <= mid <= b + 0.05 for a, b in restored):
                reuse.append(d)
        if reuse:
            # dropped 목록은 그대로 둔다 — 다시 끄면 또 회색으로 돌아와야 하니까 (앱이 자막과 겹치는 건 '살아남'으로 본다)
            src_caps = captions_from_json([{k: v for k, v in d.items() if k != "reason"} for d in reuse])
            added += tl.remap_captions(src_caps, [(0.0, total)], new_keep)
        # ② 그 밖의 살린 구간(사람이 타임라인에서 되살린 곳)은 받아쓴다
        covered = [(float(d["start"]), float(d["end"])) for d in reuse]
        to_asr = [(a, b) for a, b in restored
                  if not any(x - 0.1 <= a and b <= y + 0.1 for x, y in covered)]
        if to_asr:
            import tempfile

            sub = cfg.subtitle
            sub.vocab = list(sub.vocab) + [job.name]
            wd = Path(tempfile.mkdtemp(prefix="restored_"))
            added += tl.transcribe_restored(Path(job.cut["source"]), to_asr, new_keep, sub, wd)
            shutil.rmtree(wd, ignore_errors=True)
        new_caps = sorted(new_caps + added, key=lambda c: c.start)
    job.captions = captions_to_list(new_caps)
    job.overlays = tl.remap_overlays(ovs, old_keep, new_keep)
    job.cut = {**job.cut, "keep": new_keep}
    job.duration = ff.probe_duration(job.clean_video)
    st._save_project(job)
    return {"captions": job.captions, "overlays": job.overlays, "cut": job.cut,
            "clean_video": str(job.clean_video), "v": int(time.time()),
            "added": len(added), "restored": len(restored)}


@app.post("/api/jobs/{jid}/recut")
def recut(jid: str, body: Dict[str, Any] = Body(...)):
    job = _job(jid)
    if not st.WORK_LOCK.acquire(blocking=False):
        return _busy()
    try:
        return _recut(job, body.get("keep", []), body.get("captions"), body.get("overlays"))
    finally:
        st.WORK_LOCK.release()


@app.post("/api/jobs/{jid}/sentences")
def sentences(jid: str, body: Dict[str, Any] = Body(...)):
    """대본 패널(Descript 방식): 끈 문장의 원본 구간을 컷에서 빼고, 다시 켠 문장은 살린다.

    body = {"off": [[src_start, src_end], ...],   원본 시간 기준, 사람이 끈 문장들의 구간
            "on":  [[src_start, src_end], ...]}   엔진이 잘라냈던 문장 중 사람이 다시 켠 구간
    남길 구간 = (분석 때 남긴 구간 − off) ∪ on.  되돌리기 가능: off/on 을 비우면 원래대로.
    """
    from .. import timeline as tl

    job = _job(jid)
    if not job.cut:
        raise HTTPException(400, "컷 정보가 없는 작업이에요")
    total = float(job.cut["total"])
    base = tl.normalize(job.cut.get("base_keep") or job.cut["keep"], total)
    off = sorted((float(a), float(b)) for a, b in body.get("off", []))
    keep: List = []
    for a, b in base:
        cur = a
        for x, y in off:
            if y <= cur or x >= b:
                continue
            if x > cur:
                keep.append((cur, x))
            cur = max(cur, y)
        if cur < b:
            keep.append((cur, b))
    pad = 0.08
    for a, b in body.get("on", []) or []:
        keep.append((max(0.0, float(a) - pad), min(total, float(b) + pad)))
    keep = tl.normalize(sorted(keep), total)
    if not st.WORK_LOCK.acquire(blocking=False):
        return _busy()
    try:
        job.cut["base_keep"] = base
        res = _recut(job, keep, body.get("captions"), body.get("overlays"))
        job.cut["base_keep"] = base
        return res
    finally:
        st.WORK_LOCK.release()


@app.post("/api/jobs/{jid}/direct")
def direct(jid: str, body: Dict[str, Any] = Body(default={})):
    from ..config import SmartEditConfig
    from ..director import direct as _direct
    from ..transcribe import captions_from_json, captions_to_list

    job = _job(jid)
    caps = captions_from_json(body.get("captions", job.captions))
    s = st.load_settings()
    plan = _direct(
        caps, body.get("genre", "promo"), vocab=list(s.get("vocab") or []) + [job.name],
        smart_cfg=SmartEditConfig(), tidy=bool(body.get("tidy", True)), do_sfx=bool(body.get("sfx", True)),
        do_emph=bool(body.get("emph", True)), try_ai=bool(body.get("ai", True)) and st.has_api_key(),
    )
    return {"captions": captions_to_list(plan.captions), "bgm": f"mood:{plan.bgm}", "style": plan.style,
            "used_ai": plan.used_ai, "notes": plan.notes}


@app.get("/api/jobs/{jid}/versions")
def versions(jid: str):
    return st._list_versions(_job(jid))


@app.post("/api/jobs/{jid}/versions")
def version_save(jid: str, body: Dict[str, Any] = Body(...)):
    job = _job(jid)
    job.captions = body.get("captions", job.captions)
    if isinstance(body.get("overlays"), list):
        job.overlays = body["overlays"]
    st._save_project(job)
    return st._save_version(job, body.get("label", ""), body.get("settings"))


@app.get("/api/jobs/{jid}/versions/{vid}")
def version_get(jid: str, vid: str):
    job = _job(jid)
    f = job.out_dir / "_versions" / f"{vid}.json"
    if not f.exists():
        raise HTTPException(404, "없음")
    return json.loads(f.read_text(encoding="utf-8"))


# ───────────────────────────── 미디어 ─────────────────────────────


def _range_response(p: Path, request: Request, media_type: Optional[str] = None) -> Response:
    """Range 요청 지원 파일 응답 (영상 탐색용).

    브라우저는 영상을 천천히 읽으면서 소켓을 오래 붙들기 때문에, 파일을 열어 둔 채 스트리밍하면
    그동안 '다시 자르기'가 그 파일을 바꾸지 못한다(Windows 공유 잠금). 그래서 Range 응답은
    한 번에 최대 2MB 를 메모리로 읽고 파일을 바로 닫은 뒤 보낸다. 브라우저는 다음 조각을 알아서 다시 요청한다.
    """
    import mimetypes

    size = p.stat().st_size
    ctype = media_type or mimetypes.guess_type(str(p))[0] or "application/octet-stream"
    rng = request.headers.get("range")
    if rng and rng.startswith("bytes="):
        a, _, b = rng[6:].partition("-")
        start = int(a) if a else max(0, size - int(b or 0))
        end = int(b) if (b and a) else size - 1
        end = min(end, size - 1, start + (2 << 20) - 1)
        if start >= size:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        with open(p, "rb") as f:
            f.seek(start)
            data = f.read(end - start + 1)
        return Response(content=data, status_code=206, media_type=ctype, headers={
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(len(data)),
            "Cache-Control": "no-store",
        })
    with open(p, "rb") as f:
        data = f.read() if size <= (16 << 20) else f.read(2 << 20)
    if size <= (16 << 20):
        return Response(content=data, media_type=ctype, headers={"Accept-Ranges": "bytes", "Content-Length": str(size), "Cache-Control": "no-store"})
    # 큰 파일을 Range 없이 달라고 하면 첫 조각만 206 으로 준다 — <video> 는 이어서 Range 로 요청한다
    return Response(content=data, status_code=206, media_type=ctype, headers={
        "Content-Range": f"bytes 0-{len(data) - 1}/{size}", "Accept-Ranges": "bytes", "Content-Length": str(len(data)), "Cache-Control": "no-store",
    })


@app.get("/api/media")
def media(request: Request, p: str = Query(...)):
    path = Path(p)
    if not st._allowed(path) and not _is_source_of_job(path) and not st.is_broll_file(path):
        raise HTTPException(403, "허용되지 않은 경로")
    if not path.exists():
        raise HTTPException(404, "파일 없음")
    return _range_response(path, request)


def _is_source_of_job(path: Path) -> bool:
    try:
        rp = str(path.resolve()).lower()
    except Exception:  # noqa: BLE001
        return False
    return any(str(j.src.resolve()).lower() == rp for j in st.JOBS.values())


@app.get("/api/jobs/{jid}/frame.jpg")
def frame(jid: str, t: float = 1.0):
    from ..cards import grab_frame

    job = _job(jid)
    video = job.clean_video if job.clean_video and job.clean_video.exists() else job.src
    out = st.PREVIEWS / f"{job.id}_frame_{int(t * 10)}.jpg"
    if not out.exists():
        grab_frame(video, t, out)
    return FileResponse(out, media_type="image/jpeg")


@app.get("/api/preview/{style}.jpg")
def preview(style: str, request: Request, job: Optional[str] = None):
    opts = dict(request.query_params)
    return FileResponse(st.style_preview(st.JOBS.get(job or ""), style, opts), media_type="image/jpeg")


@app.get("/api/sfx/{name}.wav")
def sfx(name: str):
    from ..sfx import SFX_LIST
    from ..sound import sample_file

    if name not in SFX_LIST:
        raise HTTPException(404, "없는 효과음")
    return FileResponse(sample_file(name, st.APP_ROOT / "assets")[0])


def _sfx_groups():
    from ..sfx import SFX_GROUPS, refresh_my_sfx

    mine = refresh_my_sfx()
    return ([{"label": "내 효과음", "keys": list(mine)}] if mine else []) + [{"label": l, "keys": k} for l, k in SFX_GROUPS]


@app.post("/api/my-sfx")
def my_sfx(body: Dict[str, Any] = Body(default={})):
    """내 효과음 폴더 다시 읽기 (open=True 면 폴더도 연다)."""
    from ..sfx import MY_DIR, SFX_LIST

    if body.get("open"):
        MY_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(MY_DIR))  # type: ignore[attr-defined]
    g = _sfx_groups()
    return {"sfx": {k: v[0] for k, v in SFX_LIST.items()}, "sfx_desc": {k: v[1] for k, v in SFX_LIST.items()}, "sfx_groups": g}


@app.get("/api/sfx-file/{name}")
def sfx_file(name: str):
    """효과음 실제 음원 (없으면 합성 WAV) — 편집실 미리듣기용. 완성본과 같은 파일."""
    from ..sfx import SFX_LIST
    from ..sound import sample_file

    if name not in SFX_LIST:
        raise HTTPException(404, "없는 효과음")
    f, _ = sample_file(name, st.APP_ROOT / "assets")
    return FileResponse(f)


@app.get("/api/channels")
def channels():
    """채널 = 브랜드 키트 목록 (기본 엣지컴퍼니·아크로 + 사용자가 만든 것)."""
    from ..channels import public

    return {"channels": public()}


# ───────────────────────────── 브랜드 키트 ─────────────────────────────


def _brand_public(b: Dict[str, Any]) -> Dict[str, Any]:
    """파일 이름 → 화면이 미리보기로 쓸 실제 경로를 같이 준다."""
    from .. import brands

    out = dict(b)
    for f in ("logo", "intro", "outro"):
        p = brands.asset_path(b.get(f, ""), st.BUNDLED_BRAND)
        out[f + "_path"] = str(p) if p else None
    return out


@app.get("/api/brands")
def brands_list():
    from .. import brands

    return {"brands": [_brand_public(b) for b in brands.all_public()],
            "card_themes": {"blur": "장면 흐림", "white": "흰 바탕", "navy": "남색 바탕"},
            "wm_pos": {"top-right": "오른쪽 위", "top-left": "왼쪽 위", "bottom-right": "오른쪽 아래", "bottom-left": "왼쪽 아래"}}


@app.post("/api/brands")
def brands_create(body: Dict[str, Any] = Body(...)):
    from .. import brands

    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "브랜드 이름을 적어 주세요")
    return _brand_public(brands.create(name))


@app.put("/api/brands/{key}")
def brands_save(key: str, body: Dict[str, Any] = Body(...)):
    from .. import brands

    if key not in brands.keys():
        raise HTTPException(404, "없는 브랜드")
    return _brand_public(brands.save(key, body))


@app.delete("/api/brands/{key}")
def brands_delete(key: str):
    from .. import brands

    brands.delete(key)
    return {"brands": [_brand_public(b) for b in brands.all_public()]}


@app.put("/api/brands/{key}/logo")
async def brands_logo(key: str, request: Request, name: str = Query("logo.png")):
    """로고 올리기 (PNG 권장, 투명 배경이면 흰색 버전도 자동으로 만든다)."""
    from .. import brands

    if key not in brands.keys():
        raise HTTPException(404, "없는 브랜드")
    data = b"".join([chunk async for chunk in request.stream()])
    if len(data) < 100:
        raise HTTPException(400, "로고 파일이 비어 있어요")
    return _brand_public(brands.put_logo(key, data, os.path.splitext(name)[1].lower()))


@app.post("/api/brands/{key}/clip")
def brands_clip(key: str, body: Dict[str, Any] = Body(...)):
    """오프닝/엔딩 영상 등록 {kind: intro|outro, path} — 비우면 해제."""
    from .. import brands

    kind = str(body.get("kind") or "")
    if kind not in ("intro", "outro") or key not in brands.keys():
        raise HTTPException(400, "intro/outro 와 브랜드를 확인해 주세요")
    path = str(body.get("path") or "")
    if not path:
        return _brand_public(brands.save(key, {kind: ""}))
    p = Path(path)
    if not p.exists() or p.suffix.lower() not in VIDEO_EXT:
        raise HTTPException(400, "영상 파일이 아니에요")
    return _brand_public(brands.put_clip(key, kind, p))


@app.get("/api/brands/{key}/card.jpg")
def brands_card(key: str, kind: str = Query("ending"), job: str = Query("")):
    """오프닝/엔딩 카드 미리보기 — 완성본과 같은 함수(cards.preview_png)."""
    from ..cards import CardInfo, preview_png
    from ..channels import get as _channel
    from .. import brands

    ch = _channel(key)
    logo = brands.asset_path(ch.logo, st.BUNDLED_BRAND)
    info = CardInfo(title=ch.name if kind == "opening" else "", company=ch.company, phone=ch.phone, site=ch.site,
                    message=ch.message, logo=str(logo) if logo else "", theme=ch.card_theme)
    j = st.JOBS.get(job)
    video = j.clean_video if j and j.clean_video else None
    out = preview_png(kind, info, video, 1280, 720)
    return FileResponse(out, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/bgm-library")
def bgm_library():
    """assets/bgm 로열티프리 음원 목록 + 출처."""
    from ..bgm import user_tracks

    d = st.APP_ROOT / "assets" / "bgm"
    src = d / "sources.json"
    sources = json.loads(src.read_text(encoding="utf-8")) if src.exists() else {}
    files = user_tracks(st.APP_ROOT / "assets")
    return {"files": [{"name": p.name, "stem": p.stem, "title": (sources.get(p.stem) or {}).get("title", p.stem),
                       "note": (sources.get(p.stem) or {}).get("note", ""), "mood": (sources.get(p.stem) or {}).get("mood", ""),
                       "artist": (sources.get(p.stem) or {}).get("artist", "")} for p in files]}


@app.get("/api/bgm-file/{name}")
def bgm_file(name: str):
    from ..bgm import resolve as bgm_resolve

    f = bgm_resolve("file:" + name, st.APP_ROOT / "assets")
    if not f:
        raise HTTPException(404, "없는 배경음악")
    return FileResponse(f)


@app.post("/api/sound-plan")
def sound_plan(body: Dict[str, Any] = Body(...)):
    """편집실 표시용 사운드 계획: 효과음 큐(규칙 적용·밀도 한도) + BGM 더킹 곡선 + 말하는 구간."""
    from ..sound import sound_plan_public
    from ..transcribe import captions_from_json

    caps = captions_from_json(body.get("captions") or [])
    total = float(body.get("total") or (max((c.end for c in caps), default=0.0) + 1.0))
    from ..fx import auto_zooms, clean_items, cues_of

    out = sound_plan_public(caps, total, auto=bool(body.get("auto_sfx", True)), placed=cues_of(clean_items(body.get("items"))))
    out["zooms"] = auto_zooms(caps, st.build_config({}).subtitle.zoom_strength) if body.get("punch_zoom") else []
    return out


@app.post("/api/highlights")
def highlights(body: Dict[str, Any] = Body(...)):
    """중요한 말 찾기 — 어느 문장의 어느 단어에 무엇을 넣을지 계획만 돌려준다 (넣는 건 편집실)."""
    from ..fx import clean_items, of_kind
    from ..highlight import plan_highlights
    from ..transcribe import captions_from_json

    items = clean_items(body.get("items"))
    marks = plan_highlights(captions_from_json(body.get("captions") or []), level=int(body.get("level") or 2), move=bool(body.get("move")),
                            vocab=list(st.load_settings().get("vocab") or []), busy=[(z["at"], z["at"] + z["dur"]) for z in of_kind(items, "zoom")])
    return {"marks": marks}


@app.get("/api/jobs/{jid}/view")
def view(jid: str):
    """편집실 재생용 가벼운 영상 — 없으면 만들기 시작하고 상태를 돌려준다."""
    return st.proxy_state(_job(jid))


@app.get("/api/bgm/{mood}.wav")
def bgm(mood: str):
    from ..bgm import MOODS, mood_path

    if mood not in MOODS:
        raise HTTPException(404, "없는 분위기")
    return FileResponse(mood_path(mood), media_type="audio/wav")


@app.get("/api/brand/{name}")
def brand(name: str):
    return FileResponse(st._brand_file(name))


def font_files() -> List[Dict[str, str]]:
    """assets/fonts 의 글꼴 파일 목록 — 미리보기(libass WASM)가 내려받아 렌더와 같은 글꼴을 쓴다."""
    from ..styles import fonts_dir

    d = fonts_dir()
    if not d.exists():
        return []
    return [{"file": p.name, "url": f"/api/fonts/{p.name}"} for p in sorted(d.iterdir())
            if p.suffix.lower() in (".ttf", ".otf", ".woff2", ".woff")]


@app.get("/api/fonts")
def fonts_list():
    return font_files()


@app.post("/api/ass")
def ass_text(body: Dict[str, Any] = Body(...)):
    """편집실 미리보기용 ASS — 내보내기(subtitles.burn_subtitles)와 같은 build_ass 를 같은 인자로 부른다.

    body = {captions: [...편집본 시간 자막...], style, pos, align, scale, offset, anim, width, height, keywords?}
    미리보기 = 결과물: 같은 ASS 문서를 libass(WASM)가 그리므로 글꼴·줄바꿈·애니메이션이 픽셀 단위로 같다.
    """
    from ..styles import Layout, build_ass
    from ..transcribe import captions_from_json

    caps = captions_from_json(body.get("captions") or [])
    w, h = int(body.get("width") or 1920), int(body.get("height") or 1080)
    lay = Layout.from_dict(body)
    style = body.get("style") or "pop"
    text = build_ass(caps, style, w, h, keywords=set(body.get("keywords") or []), layout=lay, auto_emph=False)
    # 인포카드·챕터 카드도 같은 문서에 — 완성본(subtitles.burn_subtitles + extra_ass)과 같은 생성기
    if body.get("cards"):
        from ..infocards import Card, cards_ass_parts, merge_ass

        cards = [Card(id=str(c.get("id", "")), kind=str(c.get("kind", "number")), at=float(c.get("at", 0)), dur=float(c.get("dur", 2.8)),
                      title=str(c.get("title", "")), sub=str(c.get("sub", "")), text=str(c.get("text", "")), unit=str(c.get("unit", "")))
                 for c in body["cards"] if isinstance(c, dict)]
        styles, events = cards_ass_parts(cards, w, h, accent=str(body.get("accent") or "#F28C28"), sub_pos=str(body.get("pos") or "bottom"))
        text = merge_ass(text, styles, events)
    if body.get("items"):       # 직접 넣은 글자 — 완성본과 같은 생성기
        from ..fx import clean_items
        from ..infocards import merge_ass as _merge_txt
        from ..texts import text_ass

        styles, events = text_ass(clean_items(body["items"]), w, h)
        if events:
            text = _merge_txt(text, styles, events)
    # 이중 자막(번역 한 줄) — 완성본(pipeline._finish → translate.trans_ass_parts)과 같은 생성기
    tr = body.get("trans")
    if isinstance(tr, dict) and tr.get("lang") and tr.get("lines"):
        from ..infocards import merge_ass as _merge
        from ..translate import trans_ass_parts

        lines = [None] * len(caps)
        by = {}
        for ln in tr["lines"]:
            if isinstance(ln, dict) and ln.get("text"):
                by[(round(float(ln.get("start", 0)), 2))] = str(ln["text"])
        for i, c in enumerate(caps):
            lines[i] = by.get(round(c.start, 2))
        styles, events = trans_ass_parts(caps, lines, w, h, str(tr["lang"]), style_key=style, pos=lay.pos, align=lay.align, scale=lay.scale, offset=lay.offset)
        text = _merge(text, styles, events)
    return Response(content=text, media_type="text/x-ssa; charset=utf-8")


@app.get("/api/fonts/{name}")
def fonts(name: str):
    from ..styles import fonts_dir

    p = fonts_dir() / os.path.basename(name)
    if not p.exists():
        raise HTTPException(404, "없는 글꼴")
    return FileResponse(p)


@app.get("/api/sfx-library")
def sfx_library():
    """assets/sfx 실음원 목록 + 출처."""
    from ..procut import sfx_library as lib

    d = st.APP_ROOT / "assets" / "sfx"
    src = d / "sources.json"
    sources = json.loads(src.read_text(encoding="utf-8")) if src.exists() else {}
    return {"files": {k: str(v) for k, v in lib(st.APP_ROOT / "assets").items()}, "sources": sources}
