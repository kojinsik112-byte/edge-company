# 캡컷 AI 편집기 (autoedit)

촬영 원본 하나만 넣으면 **무음 컷 → 자동 자막 → 숏츠 생성 → 인트로/아웃트로/BGM**까지
한 번에 끝내는, 캡컷 스타일의 AI 자동 편집 CLI 도구입니다. 당신은 촬영만, 편집은 AI가 합니다.

```
촬영본.mp4  ──▶  ✂️ 무음 컷  ──▶  💬 자막  ──▶  📱 숏츠  ──▶  🎬 인트로/아웃트로/BGM  ──▶  완성본 + 숏츠들
```

## 🎬 엣지 스튜디오 (화면 프로그램) — 새로 추가

바탕화면 **"엣지 스튜디오"** 아이콘(또는 `엣지 스튜디오.bat`)을 더블클릭하면 프로그램 창이 뜹니다.

1. **영상 넣기** — 창에 영상을 끌어다 놓으면 바로 AI 분석 시작 (컷 강도·받아쓰기 정확도·용어 사전 설정 가능)
2. **AI 분석** — 무음·추임새·반복 컷 → 받아쓰기 → (API 키 있으면) AI 오타 교정 + 핵심 단어 선정
3. **자막 편집** — 영상 옆에서 자막을 직접 고칩니다
   - 글자·띄어쓰기 수정, **Enter = 줄바꿈**, **Ctrl+Enter = 커서 위치에서 두 줄로 나누기**, 합치기, 삭제
   - **찾아 바꾸기**(예: "아그로" → "아크로" 한 번에), **오타 의심 단어 물결 밑줄**(음성인식 확신도 낮은 단어) + "확인 필요" 필터
   - 단어 칩을 눌러 **강조 4종**: 포인트색 · 크게 · 형광펜 · 빨강 (숫자는 자동으로 포인트색)
   - 줄마다 **위치(위/가운데/아래)·정렬(왼/가운데/오른쪽)**, 전체 글자 크기·높이 미세조정
   - 줄마다 **효과음** 8종(띠리링·딩·뽁·휙·두둥·반짝·딩동·딸깍, 미리듣기) + "강조 단어 효과음 자동"
   - **자막 디자인 7종**: 팝(캡컷식 단어 강조) · 클린 · 박스 · 예능 · 네온 · 엣지 브랜드 · 시네마 — 카드 = 내 영상 실제 렌더링
   - 고칠 때마다 자동 저장. 나중에 홈의 **"최근 작업"** 에서 다시 열어 고칠 수 있음
4. **완성** — 본편 + 세로 숏츠 + 썸네일 + 업로드 정보. 결과는 `바탕화면\캡컷_완성본\(영상이름)\`

> 효과음은 프로그램이 직접 합성 → 저작권 걱정 없음. 자막 글꼴은 설치 시 무료(OFL) 글꼴을 `assets/fonts` 에 받습니다(없으면 맑은 고딕).

## 🧪 엣지 스튜디오 2.0 (개발 중 · `studio2/`)

마스터 프롬프트(`MASTER_PROMPT_엣지스튜디오2.md`)에 따라 만드는 데스크탑 편집실. **Phase 3 자막 엔진**까지 끝난 상태.

```
studio2/app            Tauri 2 + React 19 + TypeScript (홈 → 편집실 → 내보내기)
studio2/app/src-tauri  Rust 셸: 파이썬 엔진을 사이드카로 띄우고 창을 닫으면 함께 끝냄
autoedit/api           FastAPI 로컬 서버 (기존 autoedit/studio/server.py 를 API 로 승격, 포트 8818)
autoedit/procut.py     전문가 컷 도구: HDR→SDR 톤매핑, render_cut_pro(크로스페이드·J컷·펀치인), 실음원 효과음 믹스, 훅 자막, 음량 마감
autoedit/cutpoints.py  컷 지점 결정(Phase 2): 컷 강도 프로필 3단, 오디오 에너지 곡선, 호흡 기반 경계 보정, 더듬·잡담 판정, 컷 검증
autoedit/styles.py     자막 엔진(Phase 3): 7개 프리셋, 한국어 줄바꿈(wrap_ko), 단어 애니메이션 5종, 자동 강조, ASS 생성(build_ass) — 미리보기·내보내기 공용
autoedit/thumbs.py     썸네일 3안(A/B/C 레이아웃, Pretendard, 엣지 색)
assets/glossary_ko.txt 용어집(한 줄 한 단어): 음성인식 힌트·오타 교정·제품명 자동 강조에 쓴다
assets/sfx/            Epidemic Sound(Higgsfield MCP) 실음원 효과음 + sources.json (출처·라이선스 기록, mp3 는 git 제외)
```

### Phase 2 · 전문가 컷이 하는 일 (`autoedit/cutpoints.py` + `procut.render_cut_pro`)

- **컷 강도 3단** — 홈 화면 '잘라내기': 가볍게(무음·추임새) / 보통(+더듬·같은 말 반복) / 세게(+잡담 "네·그렇죠·음 그니까"). 수치는 전부 `cutpoints.PROFILES` 한 곳.
- **컷 지점 보정** — 단어 시각만 믿지 않고 10ms RMS 에너지 곡선을 읽어 ① 단어 끝 → 소리가 바닥에 닿는 첫 지점 + 80ms ② 그 여유 안에서 숨이 시작되면 숨 직전 ③ 들어오는 쪽은 말 앞 들숨을 통째로 살림 ④ 조용한 곳이 없으면(주변 소리) 창 안에서 가장 조용한 지점.
- **컷 질감** — 컷마다 2프레임 크로스페이드(재료는 잘린 틈에서 가져와 편집본 길이가 안 변함) + 문장 사이 컷엔 J컷(소리 먼저, 영상 100ms 뒤) + 구간마다 100%↔104% 펀치인 번갈아. 틈이 2프레임 미만이면 하드컷.
- **되돌릴 수 있음** — 엔진이 잘라낸 문장(반복·추임새·잡담·AI 판단)은 `cut.dropped` 에 원본 시간·글자로 남아 대본 패널에 회색 '정리한 문장'으로 보이고, 체크 한 번이면 받아쓰기 없이 그대로 복원(`POST /sentences` 의 `on`).
- **검증** — 분석마다 `cut.audit`: 컷 경계 ±20ms 최대 레벨이 문턱+3dB 이상이면 '숨·소리 중간 잘림', 남긴 단어의 앞뒤 여유 60ms 미만이면 '단어 잘림'. 대본 패널 머리에 "컷 N곳 · 호흡 보정 M" 으로 요약.

### Phase 3 · 자막 엔진이 하는 일 (`autoedit/styles.py` + `POST /api/ass` + 편집실 libass 미리보기)

- **엔진 하나** — 자막은 전부 ASS 문서(`styles.build_ass`)로 만들고 libass 가 그린다. 내보내기(`subtitles.burn_subtitles`, ffmpeg `subtitles` 필터)와 편집실 미리보기(JASSUB = libass WASM, `<video>` 위 캔버스)가 **같은 함수·같은 인자·같은 글꼴 파일(`assets/fonts`, `/api/fonts`)**을 쓰므로 "미리보기 = 결과물". drawtext 는 쓰지 않는다.
- **7 프리셋 + 단어 애니메이션** — 팝(팝업)·클린(없음)·박스(타이핑)·예능(바운스)·네온(스윕)·엣지 브랜드(팝업)·시네마(없음)가 기본이고, 스타일 패널 '단어 움직임'으로 바꿀 수 있다(`Layout.anim`, 채널별 설정에 저장). 팝업=말하는 단어가 90ms 에 커짐, 바운스=커졌다 돌아옴, 타이핑=아직 안 말한 단어는 투명, 스윕=말한 단어가 차례로 포인트색.
- **한국어 줄바꿈** — `wrap_ko`: 어절(띄어쓰기) 경계에서만, 한 줄 **14자** 이내, 줄 길이를 고르게. 조사·의존명사(게·수·것·때…)가 줄 머리에 오면 앞 줄로, '안·못·그·한' 같은 어절이 줄 끝에 남으면 다음 줄로. 한 화면 **2줄**, 넘치면 글자를 줄이지 않고 줄 단위로 다음 화면(단어 타이밍 그대로). 사람이 넣은 Enter 는 그대로.
- **자동 강조** — 분석 때 문장당 최대 2개: 부정·경고(절대·주의·하지 마…)=**빨강** > 숫자 > 가격말(원·할인·무료…) > 용어집 제품명 =**포인트색** > 감정어(진짜·대박·완전…)=**크게**. Anthropic API 키가 있으면 Claude(`director.ai_direct`)가 고르고 없으면 같은 규칙의 휴리스틱. 편집실에서 단어를 눌러 바꿀 수 있고, 사람이 고친 문장은 다시 건드리지 않는다.
- **세로 숏츠** — 세로 해상도면 글자 크기 `size_v`(폭 기준, 더 크게)·위치 `pos_v`(아래에서 30%, 폰 UI 안전영역 위)로 따로 배치한다.
- **검증 방법** — 편집실에서 문장을 클릭한 프레임(캔버스)과 내보낸 `_edited.mp4` 의 같은 시각 프레임을 나란히 비교. 둘 다 같은 ASS 를 libass 가 그린 결과라 글꼴·줄바꿈·색·위치가 같아야 한다.

### 개발 환경 띄우기

```powershell
# 1) 파이썬 엔진 (한 번 띄워 두면 앱이 그대로 씀)
.\.venv\Scripts\python.exe -m autoedit.api
# 2) 앱 (개발 모드: 브라우저 http://localhost:1420 또는 Tauri 창)
cd studio2\app ; npm install ; npm run dev        # 브라우저로
cd studio2\app ; npx tauri dev                    # 데스크탑 창으로 (Rust 툴체인 필요)
```

편집실 동작: 대본 문장을 **클릭 → 그 구간 재생**, **체크 끄기 → 영상에서 빠짐**(회색·취소선으로 남고 다시 켜면 복원), 단어 클릭 → 강조(포인트색·크게·빨강·형광), 문장별 효과음·확대, 스타일 패널에서 프리셋·위치·크기·단어 움직임. 미리보기 자막은 libass(WASM)가 내보내기와 같은 ASS 를 그린다. 내보내기 전에 끈 문장을 서버 컷에 반영하고 렌더한다.

### 이 PC 에 설치한 것 (2026-12-10, Phase 1 작업 중 기록)

| 항목 | 내용 |
|---|---|
| Python 가상환경 | `캡컷 ai편집기/.venv` (Python 3.12) — `requirements.txt` + `fastapi uvicorn[standard] python-multipart sse-starlette` |
| GPU 받아쓰기 | `nvidia-cublas-cu12`, `nvidia-cudnn-cu12` (RTX 5060 Ti, faster-whisper large-v3 가 CUDA 로 돎) |
| `av` 고정 | `av>=11,<16` (av 19 는 faster-whisper 와 안 맞음) |
| ffmpeg | `imageio-ffmpeg` 내장 ffmpeg 7.1 (libass·NVENC·zscale 포함), 시스템 설치 없음 |
| Rust | rustup 으로 cargo/rustc 1.100 (`%USERPROFILE%\.cargo\bin`) |
| MSVC | Visual Studio 2022 Build Tools + C++ 워크로드 (winget, Tauri 빌드용) |
| Node | v24 / npm 11 (이미 있었음), `studio2/app` 의존성 `npm install` |
| Anthropic API 키 | **없음** → AI 스마트 편집·오타 교정은 꺼진 채 동작 (`api_key.txt` 또는 `ANTHROPIC_API_KEY` 를 넣으면 켜짐) |

## 기능

- **AI 스마트 편집** — Claude가 자막 내용을 이해해 **같은 뜻 반복·비문·꼬인 문장·잡담**을 잘라냄 (Anthropic API 키 필요, 없으면 글자비교 휴리스틱으로 폴백)
- **말하는 구간만 남기기** — AI가 찾은 실제 발화(단어 단위)만 남기고 준비·응시·무음·문장 내 멈칫까지 제거
- **추임새 자동 제거** — "어", "아", "음" 같은 추임새만 있는 구간을 영상·자막에서 통째로 제거
- **자동 자막 생성** — Whisper 음성 인식으로 자막(SRT)을 만들고 영상 해상도에 맞춰 구워 넣음
- **자막 오타 수정** — 만들어진 `.srt`를 고친 뒤 다시 구울 수 있음 (`자막수정반영.bat`)
- **숏츠 자동 생성** — 말소리 밀도로 하이라이트를 골라 세로형(9:16) 숏츠 N개 생성 (세로 자막 포함)
- **인트로/아웃트로/BGM** — 정해둔 자원을 앞뒤로 붙이고 배경음악을 낮은 볼륨으로 믹싱

각 단계는 켜고 끌 수 있고, 필요한 자원(인트로 등)이 없으면 자동으로 건너뜁니다.

### 자막 오타 수정 방법

AI 음성인식은 가끔 단어를 잘못 알아듣습니다. 고치는 법:

1. `편집하기.bat`로 한 번 편집하면 **바탕화면 `캡컷_완성본\(영상이름)\`** 폴더에 `(이름).srt` 자막과 `(이름)_clean.mp4`가 생깁니다.
2. 그 폴더의 `(이름).srt`를 **메모장으로 열어** 오타를 고치고 저장합니다.
3. **원래 영상**을 `자막수정반영.bat` 위로 드래그하면, 무음컷·음성인식 없이 **수정된 자막으로 빠르게 다시** 완성 영상과 숏츠를 만듭니다.

명령줄로는: `autoedit reburn output\이름_clean.mp4 output\이름.srt -o output`

---

## 🪟 Windows 사용자 — 가장 쉬운 방법 (명령어 몰라도 OK)

영상은 **본인 컴퓨터에서** 편집합니다. 어디 올릴 필요 없고, 용량 제한도 없습니다.

1. **파이썬 설치** (한 번만)
   - https://www.python.org/downloads/ 에서 다운로드 → 설치
   - ⚠️ 설치 첫 화면에서 **"Add Python to PATH"** 체크 필수!
2. 이 폴더(`캡컷 ai편집기`)를 컴퓨터에 내려받습니다.
   ([GitHub에서 **Code → Download ZIP**] 으로 받아 압축 풀기)
3. **`설치.bat`** 더블클릭 → 자동으로 모든 게 설치됩니다 (ffmpeg 포함, 몇 분 소요)
4. 편집할 영상을 **`편집하기.bat`** 위로 **마우스로 끌어다 놓기(드래그&드롭)**
5. 끝! 잠시 기다리면 **바탕화면 `캡컷_완성본\(영상이름)\`** 폴더에 **완성 영상 + 자막 + 숏츠**가 생깁니다.

> ffmpeg는 `설치.bat`이 자동으로 챙기므로 따로 설치할 필요가 없습니다.

---

## 설치 (명령줄 / 개발자용)

### 1) 파이썬 패키지

```bash
pip install -r requirements.txt
# 또는 패키지로 설치 (autoedit 명령 등록)
pip install -e .
```

`imageio-ffmpeg` 가 함께 설치되어 **ffmpeg 가 자동 동봉**됩니다 — 시스템에 ffmpeg가 없어도 동작합니다.
직접 설치하고 싶다면(더 빠름):

```bash
# macOS
brew install ffmpeg
# Ubuntu / Debian
sudo apt install ffmpeg
```

> 자막 생성에 쓰는 `faster-whisper` 는 첫 실행 시 모델을 자동으로 내려받습니다.
> 한글 자막을 영상에 구울 때는 시스템에 한글 폰트(예: `NanumGothic`)가 있어야 합니다.

## 사용법

```bash
# 전체 자동 편집 (출력은 ./output 폴더)
autoedit edit 촬영본.mp4

# 특정 단계만 끄기
autoedit edit 촬영본.mp4 --no-shorts
autoedit edit 촬영본.mp4 --no-subtitles --no-branding

# 숏츠 5개, 출력 폴더 지정
autoedit edit 촬영본.mp4 --shorts-count 5 -o 결과폴더

# 설정 파일로 세밀하게 제어
autoedit init-config            # config.yaml 템플릿 생성
autoedit edit 촬영본.mp4 -c config.yaml
```

`autoedit` 명령을 설치하지 않았다면 모듈로 실행해도 됩니다:

```bash
python -m autoedit.cli edit 촬영본.mp4
```

## 출력물

```
output/
├── 촬영본_edited.mp4     # 완성된 강의영상
├── 촬영본.srt            # 자막 파일
└── shorts/
    ├── 촬영본_short1.mp4  # 세로형 숏츠
    ├── 촬영본_short2.mp4
    └── 촬영본_short3.mp4
```

## 인트로/아웃트로/BGM 설정

`assets/` 폴더에 `intro.mp4`, `outro.mp4`, `bgm.mp3` 를 넣으면 자동으로 사용됩니다.
파일명/경로는 `config.yaml` 의 `branding` 항목에서 바꿀 수 있습니다. 없는 자원은 건너뜁니다.

## 설정 옵션 (config.yaml)

| 섹션 | 주요 항목 | 설명 |
|------|-----------|------|
| `silence` | `noise_db`, `min_silence`, `keep_pad` | 무음 판정 기준(dB), 잘라낼 최소 무음 길이, 말 앞뒤 여유 |
| `subtitle` | `model`, `language`, `burn_in`, `font` | Whisper 모델 크기, 언어, 번인 여부, 폰트 |
| `shorts` | `count`, `min_duration`, `max_duration` | 숏츠 개수와 길이 범위 |
| `branding` | `intro`, `outro`, `bgm`, `bgm_volume` | 브랜딩 자원 경로와 BGM 볼륨 |
| `output` | `width`, `height`, `fps`, `crf`, `preset` | 출력 해상도/프레임/화질/인코딩 속도 |

전체 옵션은 `config.example.yaml` 을 참고하세요.

## 동작 방식 (요약)

1. **무음 컷** — `ffmpeg silencedetect` 로 무음 구간을 찾고 그 여집합(말소리)만 이어 붙입니다.
2. **자막** — 오디오를 16kHz WAV로 추출 → `faster-whisper` 로 인식 → SRT 작성 → `subtitles` 필터로 번인.
3. **숏츠** — 자막의 초당 글자수로 하이라이트 후보를 점수화 → 겹치지 않게 상위 N개 선택 → 9:16 cover-crop + 자막.
4. **브랜딩** — 본 영상에 BGM을 믹싱하고 인트로/아웃트로를 규격 통일 후 이어 붙입니다.

## 라이선스

MIT
