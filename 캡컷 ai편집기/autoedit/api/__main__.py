"""python -m autoedit.api  → 127.0.0.1:8818 에서 엣지 스튜디오 API 서버 실행."""

from __future__ import annotations

import os
import sys


def main() -> None:
    import uvicorn

    from .app import app

    port = int(os.environ.get("EDGE_STUDIO_API_PORT", "8818"))
    log_level = "warning" if "--quiet" in sys.argv else "info"
    uvicorn.run(app, host="127.0.0.1", port=port, log_level=log_level)


if __name__ == "__main__":
    main()
