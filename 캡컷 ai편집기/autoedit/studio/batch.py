"""일괄 편집 — 영상 여러 개를 순서대로 '분석 → 완성본'까지 사람 손 없이 끝낸다.

- 한 번에 한 작업(WORK_LOCK)을 그대로 지킨다. 화면에서 하던 작업이 있으면 그 뒤에 이어 돈다.
- 큐는 DATA_DIR/batch.json 에 저장 → 엔진이 다시 떠도 남은 영상부터 이어서 한다.
- 다 끝나면 보고문을 만들어 OUT_ROOT 에 저장하고, 카카오톡이 연결돼 있으면 '나에게 보내기'.
- 취소는 '지금 영상이 끝나면' 멈춘다 (진행 중인 인코딩을 끊어 깨진 파일을 남기지 않는다).
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..utils import logger

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}


class Batch:
    def __init__(self, store: Path, out_root: Path):
        self.store = store
        self.out_root = out_root
        self.id = ""
        self.items: List[Dict[str, Any]] = []
        self.options: Dict[str, Any] = {}
        self.notify = True
        self.state = "idle"          # idle / running / cancelling / done
        self.created = 0.0
        self.finished = 0.0
        self.report = ""
        self.report_sent: Optional[bool] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.current_job: Any = None  # 지금 도는 Job (화면에 진행률 보여주려고)

    # ── 저장/복원 ─────────────────────────────────────────────
    def _save(self) -> None:
        data = {"id": self.id, "items": self.items, "options": self.options, "notify": self.notify,
                "state": self.state, "created": self.created, "finished": self.finished,
                "report": self.report, "report_sent": self.report_sent}
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            self.store.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def load(self) -> bool:
        if not self.store.exists():
            return False
        try:
            d = json.loads(self.store.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            return False
        self.id, self.items, self.options = d.get("id", ""), d.get("items", []), d.get("options", {})
        self.notify, self.state = bool(d.get("notify", True)), d.get("state", "idle")
        self.created, self.finished = float(d.get("created", 0)), float(d.get("finished", 0))
        self.report, self.report_sent = d.get("report", ""), d.get("report_sent")
        return True

    def public(self) -> Dict[str, Any]:
        done = sum(1 for i in self.items if i["state"] == "done")
        failed = sum(1 for i in self.items if i["state"] == "error")
        return {
            "id": self.id, "state": self.state, "items": self.items, "notify": self.notify,
            "created": self.created, "finished": self.finished, "done": done, "failed": failed,
            "total": len(self.items), "report": self.report, "report_sent": self.report_sent,
            "current": self.current_job.public() if self.current_job is not None else None,
            "elapsed": round((self.finished or time.time()) - self.created) if self.created else 0,
        }

    # ── 큐 만들기 ─────────────────────────────────────────────
    @staticmethod
    def expand(paths: List[str]) -> List[Path]:
        """파일·폴더 섞인 목록 → 영상 파일 목록 (폴더는 바로 아래 영상만, 이름순)."""
        out: List[Path] = []
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                out += sorted(x for x in pp.iterdir() if x.is_file() and x.suffix.lower() in VIDEO_EXT)
            elif pp.is_file() and pp.suffix.lower() in VIDEO_EXT:
                out.append(pp)
        seen, uniq = set(), []
        for x in out:
            k = str(x.resolve()).lower()
            if k not in seen:
                seen.add(k); uniq.append(x)
        return uniq

    def start(self, paths: List[str], options: Dict[str, Any], notify: bool,
              run_item: Callable[[Dict[str, Any], Dict[str, Any], "Batch"], None]) -> Dict[str, Any]:
        with self._lock:
            if self.state in ("running", "cancelling"):
                raise RuntimeError("이미 일괄 편집이 돌고 있어요")
            files = self.expand(paths)
            if not files:
                raise ValueError("영상 파일이 없어요 (mp4·mov·mkv·avi·webm)")
            self.id = time.strftime("%Y%m%d-%H%M%S")
            self.items = [{"src": str(f), "name": f.stem, "state": "wait", "out_dir": "", "error": "",
                           "summary": {}, "started": 0, "finished": 0} for f in files]
            self.options, self.notify = dict(options), bool(notify)
            self.state, self.created, self.finished = "running", time.time(), 0.0
            self.report, self.report_sent, self.current_job = "", None, None
            self._save()
            self._thread = threading.Thread(target=self._run, args=(run_item,), daemon=True, name="batch")
            self._thread.start()
            return self.public()

    def resume(self, run_item) -> bool:
        """엔진 재시작 뒤: 안 끝난 항목이 있으면 이어서 (하던 항목은 처음부터 다시)."""
        if self.state not in ("running", "cancelling"):
            return False
        pending = [i for i in self.items if i["state"] in ("wait", "analyzing", "rendering")]
        for i in pending:
            i["state"] = "wait"
        missing = [i for i in pending if not Path(i["src"]).exists()]
        for i in missing:
            i["state"], i["error"] = "error", "원본 영상을 찾을 수 없어요"
        if not any(i["state"] == "wait" for i in self.items):
            self._finish()
            return False
        logger.info("일괄 편집 이어서: 남은 %d개", sum(1 for i in self.items if i["state"] == "wait"))
        self.state = "running"
        self._save()
        self._thread = threading.Thread(target=self._run, args=(run_item,), daemon=True, name="batch")
        self._thread.start()
        return True

    def cancel(self) -> None:
        if self.state == "running":
            self.state = "cancelling"
            self._save()

    def clear(self) -> None:
        if self.state in ("running", "cancelling"):
            return
        self.state, self.items, self.report, self.report_sent = "idle", [], "", None
        try:
            self.store.unlink()
        except Exception:  # noqa: BLE001
            pass

    # ── 실행 ─────────────────────────────────────────────────
    def _run(self, run_item) -> None:
        for item in self.items:
            if self.state == "cancelling":
                break
            if item["state"] != "wait":
                continue
            item["started"] = time.time()
            self._save()
            try:
                run_item(item, self.options, self)
                if item["state"] not in ("error",):
                    item["state"] = "done"
            except Exception as exc:  # noqa: BLE001
                item["state"], item["error"] = "error", f"{exc}"
                logger.warning("일괄 편집 실패 %s: %s", item["name"], traceback.format_exc())
            item["finished"] = time.time()
            self.current_job = None
            self._save()
        for item in self.items:
            if item["state"] == "wait":
                item["state"] = "skipped"
        self._finish()

    def _finish(self) -> None:
        self.state, self.finished, self.current_job = "done", time.time(), None
        self.report = self.make_report()
        try:
            # 보고문 파일은 앱 데이터 폴더(reports/)에 — 바탕화면 완성본 폴더에는 영상만 둔다
            rep = self.store.parent / "reports"
            rep.mkdir(parents=True, exist_ok=True)
            (rep / f"일괄편집_보고_{self.id}.txt").write_text(self.report, encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        if self.notify:
            try:
                from .. import notify

                self.report_sent = notify.send_to_me(self.report)
            except Exception as exc:  # noqa: BLE001
                logger.warning("카카오 보고 실패: %s", exc)
                self.report_sent = False
        self._save()

    # ── 보고문 ───────────────────────────────────────────────
    def make_report(self) -> str:
        done = [i for i in self.items if i["state"] == "done"]
        failed = [i for i in self.items if i["state"] == "error"]
        skipped = [i for i in self.items if i["state"] == "skipped"]
        secs = int((self.finished or time.time()) - self.created)
        took = f"{secs // 3600}시간 {secs % 3600 // 60}분" if secs >= 3600 else f"{secs // 60}분 {secs % 60}초"
        shorts = sum(int(i["summary"].get("shorts", 0)) for i in done)
        lines = [f"[엣지 스튜디오] 일괄 편집 끝 · {time.strftime('%m/%d %H:%M')}",
                 f"완성 {len(done)}개 · 실패 {len(failed)}개" + (f" · 안 함 {len(skipped)}개" if skipped else "")
                 + f" · 숏츠 {shorts}개 · {took} 걸림"]
        for n, i in enumerate(done, 1):
            s = i["summary"]
            bits = [s.get("length", "")]
            if s.get("captions"):
                bits.append(f"자막 {s['captions']}")
            if s.get("cuts"):
                bits.append(f"컷 {s['cuts']}곳")
            if s.get("shorts"):
                bits.append(f"숏츠 {s['shorts']}")
            if s.get("broll"):
                bits.append(f"B롤 {s['broll']}")
            lines.append(f"{n}. {i['name']} — " + " · ".join(b for b in bits if b))
        for i in failed:
            lines.append(f"✕ {i['name']} — {i['error'][:60]}")
        lines.append(f"저장: {self.out_root}")
        return "\n".join(lines)
