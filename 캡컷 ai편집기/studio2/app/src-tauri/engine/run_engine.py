"""설치본 엔진 실행 진입점 — 임베디드 파이썬은 작업 폴더를 sys.path 에 넣지 않으므로 이 파일 위치를 직접 넣는다."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)
# 임베디드 파이썬 + pip 로 설치한 패키지 (CUDA DLL 은 transcribe._cuda_dll_dirs 가 sys.prefix 기준으로 찾는다)
from autoedit.api.__main__ import main  # noqa: E402

main()
