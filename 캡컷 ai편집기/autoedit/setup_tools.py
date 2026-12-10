"""첫 실행 준비 (엣지 스튜디오 2.0 · Phase 6).

  gpu_info()            — NVIDIA GPU 이름·CUDA 라이브러리 유무
  model_status(name)    — 음성 인식 모델이 내려받아져 있는지 + 진행률
  prepare_model(name)   — 백그라운드로 내려받기 (huggingface_hub, 진행률은 폴더 크기로)
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Optional

from .utils import logger

# 설치 전 안내에 쓰는 대략 크기(MB) — 실제 받은 양은 폴더 크기로 센다
MODEL_SIZE_MB = {"base": 150, "small": 480, "medium": 1500, "large-v3": 3100, "large-v3-turbo": 1600}
MODEL_LABEL = {"base": "빠름 (정확도 낮음)", "small": "보통", "medium": "정확", "large-v3": "가장 정확 (권장)",
               "large-v3-turbo": "정확 + 빠름"}

_jobs: Dict[str, dict] = {}
_lock = threading.Lock()


def gpu_info() -> dict:
    name = ""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        name = (r.stdout or "").strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""
    except Exception:  # noqa: BLE001
        name = ""
    try:
        from .transcribe import _cuda_dll_dirs

        cuda = bool(_cuda_dll_dirs())
    except Exception:  # noqa: BLE001
        cuda = False
    return {"gpu": name, "cuda": cuda}


def _repo(name: str) -> str:
    from faster_whisper.utils import _MODELS

    return _MODELS.get(name, name)


def _cache_dir() -> Path:
    from huggingface_hub.constants import HF_HUB_CACHE

    return Path(HF_HUB_CACHE)


def _repo_dir(name: str) -> Path:
    return _cache_dir() / ("models--" + _repo(name).replace("/", "--"))


def _dir_mb(p: Path) -> float:
    total = 0
    if p.exists():
        for f in p.rglob("*"):
            try:
                if f.is_file() or f.is_symlink():
                    total += f.stat().st_size
            except OSError:
                pass
    return total / 1e6


def _ready(name: str) -> bool:
    d = _repo_dir(name) / "snapshots"
    if not d.exists():
        return False
    return any((s / "model.bin").exists() for s in d.iterdir())


def model_status(name: str) -> dict:
    with _lock:
        j = dict(_jobs.get(name, {}))
    size = MODEL_SIZE_MB.get(name, 1000)
    have = _dir_mb(_repo_dir(name))
    ready = _ready(name) and not j.get("running")
    pct = 100 if ready else int(min(99, have / size * 100))
    return {"model": name, "label": MODEL_LABEL.get(name, name), "ready": ready, "running": bool(j.get("running")),
            "pct": pct, "have_mb": round(have), "size_mb": size, "error": j.get("error", "")}


def prepare_model(name: str) -> dict:
    """내려받기 시작(이미 받았으면 바로 ready). 진행률은 model_status 로."""
    if _ready(name):
        return model_status(name)
    with _lock:
        if _jobs.get(name, {}).get("running"):
            return model_status(name)
        _jobs[name] = {"running": True, "error": "", "started": time.time()}

    def work():
        try:
            from huggingface_hub import snapshot_download

            logger.info("음성 인식 모델 내려받기: %s", _repo(name))
            snapshot_download(_repo(name), allow_patterns=["config.json", "preprocessor_config.json", "model.bin",
                                                           "tokenizer.json", "vocabulary.*"])
            with _lock:
                _jobs[name]["running"] = False
        except Exception as exc:  # noqa: BLE001
            logger.warning("모델 내려받기 실패: %s", exc)
            with _lock:
                _jobs[name].update(running=False, error="모델을 내려받지 못했어요. 인터넷 연결을 확인하고 다시 눌러 주세요")

    threading.Thread(target=work, daemon=True).start()
    return model_status(name)


def engine_version() -> str:
    try:
        from .studio.server import APP_VERSION

        return str(APP_VERSION)
    except Exception:  # noqa: BLE001
        return "2.0.0"


def disk_free_gb(path: Optional[Path] = None) -> float:
    import shutil

    p = path or Path(os.environ.get("LOCALAPPDATA", Path.home()))
    try:
        return round(shutil.disk_usage(p).free / 1e9, 1)
    except OSError:
        return 0.0
