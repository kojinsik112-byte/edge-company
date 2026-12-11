"""업데이트 안내 파일(latest.json) 만들기 — 설치 파일(.msi)과 서명(.sig)으로 자동 업데이트 피드를 쓴다.

사용:  python studio2/release/make_latest.py 2.0.1 "고친 내용 한 줄"
  → studio2/app/src-tauri/target/release/bundle/msi/latest.json
그다음 GitHub 릴리스(태그 v2.0.1)에 EdgeStudio_<버전>_x64_ko-KR.msi · .msi.sig · latest.json 세 파일을 올리면
설치된 앱이 켜질 때 '새 버전 설치' 버튼이 뜬다. (앱의 updater endpoint = releases/latest/download/latest.json)
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app" / "src-tauri" / "target" / "release" / "bundle" / "msi"
REPO = "kojinsik112-byte/edge-company"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    version = sys.argv[1].lstrip("v")
    notes = sys.argv[2] if len(sys.argv) > 2 else ""
    msis = sorted(ROOT.glob("*.msi"))
    if not msis:
        print("설치 파일이 없어요 — 먼저 `npx tauri build` 를 실행하세요:", ROOT)
        return 1
    src = msis[-1]
    src_sig = src.with_suffix(src.suffix + ".sig")
    if not src_sig.exists():
        print("서명 파일이 없어요 (TAURI_SIGNING_PRIVATE_KEY 로 빌드했는지 확인):", src_sig)
        return 1
    # GitHub 릴리스 자산 이름은 한글·공백이 바뀌므로 영문 이름으로 복사해 올린다
    msi = ROOT / f"EdgeStudio_{version}_x64_ko-KR.msi"
    sig = msi.with_suffix(msi.suffix + ".sig")
    shutil.copyfile(src, msi)
    shutil.copyfile(src_sig, sig)
    out = {
        "version": version,
        "notes": notes,
        "pub_date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {
            "windows-x86_64": {
                "signature": sig.read_text(encoding="utf-8").strip(),
                "url": f"https://github.com/{REPO}/releases/download/v{version}/{msi.name}",
            }
        },
    }
    dest = ROOT / "latest.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("만들었어요:", dest)
    print("올릴 파일:", msi.name, "·", sig.name, "· latest.json  → 릴리스 태그 v" + version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
