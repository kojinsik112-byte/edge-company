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

마스터 프롬프트(`MASTER_PROMPT_엣지스튜디오2.md`)에 따라 만드는 데스크탑 편집실. **Phase 6 제품 마감**까지 끝난 상태 (설치 파일 .msi · 첫 실행 안내 · 자동 업데이트).

```
studio2/app            Tauri 2 + React 19 + TypeScript (홈 → 편집실 → 내보내기)
studio2/app/src-tauri  Rust 셸: 파이썬 엔진을 사이드카로 띄우고 창을 닫으면 함께 끝냄
autoedit/api           FastAPI 로컬 서버 (기존 autoedit/studio/server.py 를 API 로 승격, 포트 8818)
autoedit/procut.py     전문가 컷 도구: HDR→SDR 톤매핑, render_cut_pro(크로스페이드·J컷·펀치인), 실음원 효과음 믹스, 훅 자막, 음량 마감
autoedit/cutpoints.py  컷 지점 결정(Phase 2): 컷 강도 프로필 3단, 오디오 에너지 곡선, 호흡 기반 경계 보정, 더듬·잡담 판정, 컷 검증
autoedit/styles.py     자막 엔진(Phase 3): 7개 프리셋, 한국어 줄바꿈(wrap_ko), 단어 애니메이션 5종, 자동 강조, ASS 생성(build_ass) — 미리보기·내보내기 공용
autoedit/sound.py      사운드 엔진(Phase 4): 효과음 트리거 규칙·밀도 한도, 실음원 믹스(-14dBFS), BGM 더킹 곡선(amultiply), -16 LUFS 마감·볼륨 튐 검사
autoedit/thumbs.py     썸네일 3안(A/B/C 레이아웃, Pretendard) + plan_specs(표정 피크·선명 프레임 + 훅 문구 자동 기획)
autoedit/highlights.py 숏츠 하이라이트(Phase 5): 훅 강도(질문·숫자·반전) + 말 밀도 + 완결성으로 15~45초 창 N개
autoedit/faces.py      얼굴(Phase 5): mediapipe Tasks 검출·블렌드셰이프 표정 점수(없으면 OpenCV), 펀치인 앵커, 표정 피크·선명 프레임
autoedit/channels.py   채널 프리셋 2개(엣지컴퍼니 / 아크로): 썸네일 칩·포인트색·기본 태그·명함 회사명
autoedit/setup_tools.py 첫 실행 준비(Phase 6): GPU 확인, 음성 인식 모델 내려받기·진행률 (GET/POST /api/setup)
studio2/app/src-tauri/engine/  설치본 엔진 꾸러미: run_engine.py(진입점)·bootstrap.ps1(임베디드 파이썬+패키지 설치)·requirements-engine/gpu.txt (+빌드 때 scripts/stage-engine.mjs 가 autoedit·assets 복사, 복사본은 git 제외)
studio2/release/make_latest.py 자동 업데이트 피드(latest.json) 생성
assets/models/         mediapipe 얼굴 모델 2개 — 첫 실행 때 자동 내려받음 (git 제외)
assets/glossary_ko.txt 용어집(한 줄 한 단어): 음성인식 힌트·오타 교정·제품명 자동 강조에 쓴다
assets/sfx/            Epidemic Sound(Higgsfield MCP) 실음원 효과음 6종 + sources.json (출처·라이선스 기록, mp3 는 git 제외)
assets/bgm/            로열티프리 BGM(Epidemic Sound) + sources.json — 자동 작곡 없음, 라이브러리만 (mp3 는 git 제외)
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

### Phase 4 · 사운드가 하는 일 (`autoedit/sound.py` + `POST /api/sound-plan` + 편집실 미리듣기)

- **효과음 트리거(규칙 + AI 연출)** — 문장을 읽어 숫자·가격→**딩**(ping), 반전·놀람(놀랍게도·무려·알고 보니…)→**두둥**(boom), 항목 전환(첫째·다음으로·마지막으로…)→**뽁**(pop), 장면 전환(앞 자막과 0.9초 이상 틈)·줌인→**휙**(whoosh), 결론·강조(핵심·추천·드디어·감사합니다…)→**반짝**(sparkle). 사람이 문장에 고른 효과음(`cap.sfx`)이 항상 우선. **문장당 1개, 10초 창 2개, 0.8초 안 중복 금지, '휙'은 15초에 한 번** (`plan_sfx`·`thin_by_priority`). 우선순위 높은 것부터 받아들이므로 밀도 때문에 빠지는 건 항상 덜 중요한 쪽.
- **실음원 믹스** — `assets/sfx` 의 로열티프리 음원(없으면 엔진 합성음)을 `mix_sfx_files` 로 섞는다. 레벨은 파일마다 피크를 측정해 **피크 -14dBFS**, 단 **음성 트루피크보다 6dB 이상 아래**로 자동 보정(스타일 패널 '효과음 세기' -6/0/+4dB).
- **BGM 더킹** — 곡을 영상 길이만큼 반복·-16 LUFS 로 통일한 뒤, 자막 시간으로 만든 '말하는 구간'(0.7초 미만 숨은 합침)에 맞춘 게인 곡선을 WAV 로 써서 `amultiply` 로 곱한다: **말할 때 -18dB · 침묵/전환부 -8dB · 인트로/아웃트로 -5dB · 300ms 램프**, 처음 1초 페이드인·끝 2초 페이드아웃. 사이드체인 컴프레서가 아니라 곡선이라 미리보기와 결과가 같고 재현된다.
- **마감** — 효과음·BGM 을 섞은 최종 파일을 **통합 -16 LUFS / 트루피크 -1.5dBTP** 로 정규화(2패스 측정, `procut.normalize_loudness`)하고 측정값을 `result.audio.master` 에 남긴다. 노이즈 제거(afftdn)는 분석 단계 `normalize_source` 에서 이미 적용. `level_jumps` 가 ebur128 단기 라우드니스로 **1초에 8dB 넘는 '볼륨 튐'** 횟수를 센다. 숏츠도 같은 효과음·마감을 거친다.
- **편집실** — 타임라인 4트랙(영상·자막·효과음·배경음악): 효과음 자리는 서버가 완성본과 같은 규칙으로 계산해(`/api/sound-plan`) 이름·이유(숫자·가격 / 장면 전환…)와 함께 표시, 배경음악 트랙엔 더킹 곡선. 재생하면 효과음은 Web Audio 로 그 시각에 예약 재생(같은 mp3·같은 -14dB 기준), 배경음악은 곡선대로 게인이 움직인다. 내보내기 화면엔 측정 리포트(LUFS·트루피크·볼륨 튐·효과음 밀도·더킹 설정).
- **검증 방법** — `_edited.mp4` 를 `sound.measure_loudness`/`level_jumps` 로 재측정: 통합 라우드니스 -16±1 LUFS, 볼륨 튐 0건, 효과음 10초당 2개 이하(`density_report`). BGM 더킹은 말하는 구간과 쉬는 구간의 BGM 레벨 차 ≈ 10dB 를 믹스 전 bed 와 비교해 확인.

### Phase 5 · 숏츠·썸네일·업로드 정보가 하는 일 (`highlights.py` · `faces.py` · `thumbs.plan_specs` · `metadata.py` · `channels.py`)

- **숏츠 선정** — 문장 경계로만 15~45초 창을 만들고 점수 = 0.45×훅 강도(첫 문장의 질문·숫자·반전) + 0.3×말 밀도(초당 글자) + 0.25×완결성(종결어미·뒤에 숨). 서로 50% 넘게 겹치지 않게 N개. **말이 있는 구간 길이로 몇 개까지 되는지 먼저 계산**(`how_many_fit`)해서 40초짜리 영상에 3개를 억지로 만들지 않는다 — 결과 화면과 `_업로드정보.txt` 에 구간·훅·이유가 적힌다.
- **세로 리프레임** — 가로 원본은 `track.face_track`(이제 `faces.py` 기반)으로 얼굴을 따라 9:16 을 자른다. 세로 원본은 그대로. 숏츠 자막은 세로 전용 크기·위치(`size_v`·`pos_v`, 폰 UI 피함).
- **펀치인 얼굴 앵커** — 전문가 컷의 펀치인 구간은 얼굴이 보이면 얼굴 중심으로 확대, 없으면 화면 중앙·위 40%.
- **썸네일 3안** — 프레임: 얼굴이 있으면 표정 피크(블렌드셰이프 웃음·입 벌림·눈썹) 3장, 없으면 **선명도(라플라시안 분산) + 노출 + 대비 − 카메라 움직임** 상위 3장. 문구: 훅 점수 높은 실제 대사 3개(2줄 이내, 숫자는 포인트색). 과장 문구는 만들지 않는다. 대표 `_썸네일.png` = A안.
- **업로드 정보** — 제목 5안(훅 문장 2 + 키워드 템플릿 3), 설명란(요약·타임스탬프·채널 서명·해시태그), 태그(채널 기본 태그 + 키워드; 서술어 꼴 토큰 제외), 챕터. `_업로드정보.txt` + `.json`(편집실이 프로젝트를 다시 열 때 읽음). 내보내기 화면에서 제목 클릭 = 복사.
- **채널 프리셋** — 엣지컴퍼니 / 아크로 ARCO. 썸네일 칩·포인트색·기본 해시태그·명함 회사명·로고가 한 번에 바뀐다 (`GET /api/channels`).
- **검증 방법** — 숏츠: 1080×1920, 15~45초, -16±1 LUFS, 자막이 하단 안전영역 안. 썸네일: 3장 모두 다른 시각·선명한 프레임·문구가 대사 그대로. 제목·태그에 '최고·유일·100%·완벽' 없음.

### Phase 6 · 제품 마감이 하는 일 (설치 파일 · 첫 실행 · 자동 업데이트)

- **설치 파일(.msi)** — `npx tauri build` (WiX, 한국어). 빌드 직전 `scripts/stage-engine.mjs` 가 엔진 소스(`autoedit/**/*.py`)·글꼴·효과음·얼굴 모델(`assets/`)을 `src-tauri/engine/` 에 모아 리소스로 넣는다(디렉터리 통째 — 글로브 맵은 하위 폴더를 평탄화해 WiX ICE30 중복 오류가 나므로 쓰지 않는다). 설치 파일에는 앱 + 엔진 소스 + 에셋만 들어가 작다. 파이썬 런타임과 패키지(약 300MB, NVIDIA GPU 면 CUDA 런타임 약 2GB 추가)는 **첫 실행 때** `bootstrap.ps1` 이 `%LOCALAPPDATA%\EdgeStudio\engine` 에 내려받아 설치한다(임베디드 파이썬 3.12 + pip). 셸(`lib.rs`)은 `engine_state`/`bootstrap_engine` 명령으로 진행 상황을 화면에 넘기고, 준비가 끝나면 `python.exe run_engine.py` 로 엔진을 띄운다. 주의 두 가지: ① `bootstrap.ps1` 은 UTF-8 **BOM** 필수(Windows PowerShell 5.1 이 한글을 깨뜨려 구문 오류) ② Tauri 가 주는 리소스 경로는 `\\?\C:\…` 확장 형식이라 PowerShell 이 못 읽는다 → `plain_path` 로 접두어를 떼서 넘긴다. 실패 기록은 `%LOCALAPPDATA%\EdgeStudio\engine\bootstrap.log`. 개발 환경(저장소 `.venv`)은 그대로 쓴다.
- **첫 실행 안내(`screens/Setup.tsx`)** — ① 편집 엔진 준비(실제 status.json 진행률) ② 음성 인식 모델(가장 정확 3.1GB / 정확+빠름 1.6GB / 보통 480MB, 폴더 크기로 진행률) ③ 시작하기. 설명 없이 끝까지 가도록 세 단계뿐이고, 끝나면 설정 `onboarded` 가 켜져 다시 안 나온다. 엔진이 15초 넘게 응답이 없으면 제목줄에 '편집 엔진이 응답하지 않아요 · 다시 시작' 버튼.
- **자동 업데이트** — `tauri-plugin-updater`. 앱이 켜질 때 `https://github.com/kojinsik112-byte/edge-company/releases/latest/download/latest.json` 을 확인해 새 버전이 있으면 제목줄에 '새 버전 x.y.z 설치' 버튼 → 내려받기 진행률 → 설치 후 재시작. 서명 키는 저장소 밖 `%USERPROFILE%\.tauri\edge-studio.key` (공개키만 `tauri.conf.json` 에). **릴리스 절차**: `tauri.conf.json`·`Cargo.toml` 버전 올림 → `TAURI_SIGNING_PRIVATE_KEY=%USERPROFILE%\.tauri\edge-studio.key` 로 `npx tauri build` → `python studio2/release/make_latest.py 2.0.1 "고친 내용"` → GitHub 릴리스(태그 `v2.0.1`)에 `.msi`·`.msi.sig`·`latest.json` 업로드.
- **검증 방법** — `msiexec /a <msi> /qn TARGETDIR=<폴더>` 로 풀어 `engine/` 구성 확인 → 앱 실행 → 첫 실행 안내가 뜨고 엔진 준비가 끝나면 홈 → 영상 하나로 완성본까지. 영어 오류·콘솔·경로 입력창 0, 모든 문구 한국어.

### 2.0.1 → 2.0.2 · 실제 4K 영상(5분 21초, 3840×2160)에서 드러난 문제와 고친 것 (2026-12-17)
- **그래픽카드 인코딩** — `ffmpeg.encode_args()` 한 곳에서 인코더를 정한다. NVIDIA 카드가 있으면 `h264_nvenc`(`-cq` = 기존 crf 값, 프리셋 p1~p7 매핑), 없으면 `libx264`. 입력이 하나뿐인 명령은 `-hwaccel cuda` 로 디코딩도 GPU. 12개 인코딩 지점 전부 이 함수를 쓴다(`EDGE_NO_NVENC=1` 이면 강제 CPU). 실측(위 영상 20초 구간): CPU 40.8초 → GPU 12.1초 → 디코딩까지 GPU 9.2초. 전체 분석 7분 30초+ → **3분 3초**.
- **진행 표시** — `ffmpeg.PROGRESS_LABEL` 로 단계 이름(음질 개선 / 손떨림 분석 / 화면 보정 / 인코딩)을 "m:ss / M:SS" 앞에 붙인다. 예전엔 손떨림 분석 중에 직전 단계의 "인코딩 5:21 / 5:21" 이 남아 멈춘 듯 보였다.
- **끊긴 분석 이어받기** — 분석 시작 때 `%LOCALAPPDATA%\EdgeStudio\inflight.json`(원본 경로·옵션·시도 횟수) 을 쓰고 끝나면 지운다. 엔진이 다시 뜰 때 남아 있으면 같은 설정으로 처음부터 다시 돌린다(최대 2회, 원본이 없으면 포기). 화면은 `/api/init` 의 `active` 로 그 작업에 붙는다.
- **시작 화면 자동 연결** — 홈 화면에서 4초마다 `/api/active` 를 봐서 돌고 있는 작업이 있으면 그 화면으로 옮긴다(앱만 다시 켰을 때, 이어받기로 시작된 작업).
- **엔진 종료 정리** — 셸이 엔진을 끝낼 때 `taskkill /T` 로 손자(ffmpeg)까지 함께 끝낸다. 예전엔 창을 닫아도 4K 인코딩이 혼자 남아 CPU 를 먹었다.
- **settings.json BOM** — `utf-8-sig` 로 읽는다. BOM 이 붙은 파일을 조용히 무시하고 기본값으로 돌던 문제.
- **검증 방법** — 테스트 영상 분석 중 엔진을 `taskkill /T` 로 죽이고 다시 띄워 `/api/init` 의 active 에 "이전에 끊긴 분석을 이어서 시작합니다" 가 뜨고, 끝난 뒤 `inflight.json` 이 사라지는지. 완성본 스트림의 encoder 태그가 `h264_nvenc` 인지(`av.open(...).streams.video[0]`).

### 2.1 · 판매용 기능 1단계 (2026-12-23) — "밤새 일괄 편집 + 카톡 보고", "B롤 자동 삽입", "브랜드 키트"
회장 지시 "판매해도 대박 날 기능"의 1단계. 셋 다 **AI 편집자 한 명** 포지션(§1)을 강화하는 것만 골랐다. 제품 이미지는 AI 로 만들지 않는다.

| 기능 | 어디서 | 엔진 | 검증 |
|---|---|---|---|
| **일괄 편집** — 영상 여러 개·폴더째 놓으면 순서대로 분석→완성본·숏츠·썸네일. 끝나면 보고문 저장(`캡컷_완성본/_일괄편집_보고_*.txt`) + **카카오톡 '나에게 보내기'**. 큐는 `%LOCALAPPDATA%\EdgeStudio\batch.json` → 엔진이 다시 떠도 남은 영상부터 이어서. 취소는 '지금 영상 끝나면'. | 홈(여러 개 드롭·폴더째 넣기) → 일괄 편집 화면 | `studio/batch.py`, `notify.py`(표준 라이브러리만, 토큰은 `kakao.json` 에만) | 2개(1:41·0:30) → 1분 53초, 숏츠 2, 카톡 수신 확인 |
| **B롤 자동 삽입** — 폴더의 하위 폴더 이름이 키워드(`실링팬/`, `전동커튼,커튼/`). 말에 그 이름이 나오는 순간 **회장 실제 사진·영상**을 컷어웨이(사진 3초 켄번즈 / 영상 무음 4초). 첫 2초·끝 1.5초 비움, 한 문장 1개, 빈도 적게20s/보통10s/많이5s. 편집실에서 자리마다 '빼기' 가능(되돌리기 O). | 편집실 스타일 패널 → B롤 자동 삽입 | `broll.py` (`plan_broll`/`apply_broll`), `_finish` 맨 앞(자막보다 아래 층) | 테스트 영상 2곳 삽입, 말소리 유지 |
| **브랜드 키트** — 로고(흰색 버전 자동 생성)·포인트색·칩·기본 자막 스타일·명함(회사·전화·사이트·한 줄)·워터마크 위치/크기·오프닝/엔딩 카드 on/off·카드 배경·인트로/아웃트로 영상·기본 해시태그. 기본 2개(엣지컴퍼니/아크로)는 고치거나 되돌릴 수 있고 새 브랜드도 만든다. `channels.py` 는 이제 `brands.py` 를 읽는다. | 홈·편집실 → 브랜드 키트 화면 | `brands.py`(`brands.json`, 파일은 `brand/`), `build_config` 가 명함·로고·카드·인트로를 브랜드에서 읽음 | 아크로 브랜드로 렌더 → 워터마크·엔딩 카드(전화·한 줄)·B롤 2곳 확인 |

- 주의: **앱 창을 닫으면 엔진이 꺼져 일괄 편집도 멈춘다** (창은 최소화). 안 끝난 항목은 다음 실행 때 이어서 한다.
- 카카오 연결: 일괄 편집 화면 → '카카오톡 연결' → REST 키 → 로그인 → code 붙여넣기. 개발 PC 는 저장소 `.env` 의 키를 1회 자동으로 가져온다.
- 새 API: `/api/batch*`, `/api/notify/kakao*`, `/api/broll/scan|plan`, `/api/brands*`, `/api/pick-dir`.

### 2.2.1 · 판매용 기능 2단계 (2026-12-28) — "얼굴·번호판 가리기", "숫자 카드", "챕터 소제목" + 저장·화질 정리
회장 지시 2가지를 먼저 고쳤다: **① 저장 구조** — 바탕화면 `캡컷_완성본` 에는 `<이름>.mp4` **한 개**만, 숏츠·썸네일·업로드 정보는 옆 `<이름>_추가자료\` 폴더. 작업 파일(_clean/_source/자막/프로젝트)은 `%LOCALAPPDATA%\EdgeStudio\projects\<이름>\` 로 숨겼다(홈 화면 '지난 작업'은 두 곳 다 읽음). **② 화질** — 원인은 재인코딩이 아니라(NVENC 4단 연쇄 PSNR 51dB, 눈으로 구분 불가) **HDR(HLG/PQ) 폰 영상을 SDR 로 안 바꾼 채** bt2020 태그로 내보낸 것. 이제 `procut.to_sdr` 가 맨 앞에서 **한 번만** 톤매핑(zscale, GPU 디코드)하고, 최종 인코딩은 `p5 cq14 multipass fullres lookahead 32` 로 올렸다(+23% 용량, PSNR 53dB).

| 기능 | 어디서 | 엔진 | 검증 |
|---|---|---|---|
| **얼굴·번호판 가리기** — 지나가는 사람 얼굴(촬영자=가장 크고 오래 나오는 큰 얼굴은 제외)·차량 번호판을 찾아 **흐림/모자이크**. 편집실에서 '이 영상에서 찾기' → 사람(번호판)마다 썸네일 보고 '안 가림' 선택. 안 찾아도 완성본 때 자동. AI 로 얼굴을 바꾸거나 만들지 않는다. | 편집실 → 가리기 탭 | `privacy.py` — YuNet(OpenCV, Apache-2.0) + YOLOv9-t 번호판(open-image-models, MIT, onnxruntime) · 초당 10장 검출 → IoU 추적 → 원본 해상도 rawvideo 파이프로 흐림 → NVENC. **윈도우 기본 파이프(4KB)로는 16배 느려** 64MB 파이프를 직접 만든다(`_big_pipe`). `_finish` 맨 앞에서 clean 을 바꿔 숏츠도 가려진다 | 1080p 43초: 스캔 34초·적용 12초. 4K 4:42: 스캔 100초. 번호판은 키보드·모니터 오검출이 있어 모양 필터(높이 ≤9%·가로세로 1.7~6.5) 추가 — 실제 한국 번호판 영상으로는 아직 미검증 |
| **숫자 인포카드** — "35만원", "1400평", "24dB" 를 말하는 순간 왼쪽 위 작은 카드(숫자 네이비 + 단위 포인트색 + 앞 명사 라벨). 단위 없는 작은 수는 제외, 5초 간격 | 편집실 → 카드 탭 · 타임라인 '카드' 트랙 · 미리보기에 그대로 | `infocards.py` — 자막과 **같은 ASS 문서에 끼워 libass 한 번에** 굽는다(둥근 상자·그림자·슬라이드인 전부 ASS 드로잉, drawtext 없음). `/api/ass` 도 같은 생성기라 미리보기 = 결과물 | 성동자이 4K: 숫자 4 · 챕터 7 → 프레임 확인(`card_*.png`) |
| **챕터 소제목 카드** — 60초 넘고 챕터 2개 이상이면 주제가 바뀌는 지점에 '챕터 02 · 제목'. 제목은 API 키가 있으면 분석 때 Claude 가 1회(≤12자), 없으면 명사 규칙. 편집실에서 제목을 바로 고치고 카드를 뺄 수 있다(프로젝트에 저장, 다음 영상에 안 샘) | 같은 탭 | `metadata.build_chapters` 경계 + `infocards.plan_chapters` · 선택은 `_project.json` 의 `cards_titles/cards_skip/privacy_skip` | 제목 고침·카드 빼기 → `/api/cards-plan` 반영 확인 |

- 새 API: `/api/jobs/{id}/privacy-scan`(POST) · `/api/jobs/{id}/privacy`(GET) · `/api/jobs/{id}/extras`(POST) · `/api/cards-plan`(POST) · `/api/ass` 에 `cards`·`accent`.
- 새 설정: `privacy_faces/plates/keep_main/mode`, `cards_numbers/chapters` (기본: 가리기 끔 · 카드 켬). 의존성 `onnxruntime` 추가(`requirements-engine.txt`).
- 한계(솔직): 가리기는 검출이 놓친 프레임엔 못 씌운다(앞뒤 0.15초 합집합·끊김 0.7초 보간으로 완화). 숏츠엔 카드를 얹지 않는다. HDR 변환은 HDR 원본에만 돌며 5분 4K 기준 약 6분 추가.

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

## 2.2 · 화면 전면 개편 (2026-12-26)

- 전 화면을 밝은 톤으로 다시 디자인: 글꼴 Wanted Sans Variable, 선 아이콘 한 벌(`src/ui/Icon.tsx`), 새 앱 아이콘(`src-tauri/icons/source.svg` → `npx tauri icon`).
- 홈: 왼쪽 메뉴 + 엔진 상태, 자막 모양·채널·잘라내기를 시작 전에 고름. 잘라내기 세기는 예시 띠(`CutStrip`)로 보여 줌.
- 편집실: 스타일 패널을 자막 / 이 문장 / 소리 / B롤 탭으로 분리. 상단에 분석 → 편집 → 내보내기 단계 표시.
- 윈도우 기본 제목줄 대신 앱 상단바(`decorations: false`, `src/ui/WindowControls.tsx`), 확인·입력 창도 앱 자체 창(`src/ui/dialog.tsx`).
