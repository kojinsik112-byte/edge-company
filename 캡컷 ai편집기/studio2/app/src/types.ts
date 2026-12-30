export type EmphKind = 'color' | 'big' | 'marker' | 'red'

export interface Word {
  start: number
  end: number
  text: string
  prob?: number
}

/** 서버(API)가 주고받는 자막 한 칸 — 편집본 시간 기준 */
export interface Caption {
  start: number
  end: number
  text: string
  words: Word[]
  emph: Record<string, EmphKind> | null
  pos: 'bottom' | 'middle' | 'top' | null
  align: 'left' | 'center' | 'right' | null
  sfx: string | null
  zoom: boolean | null
  size?: number | null       // 이 문장만 글자 크기(%) — 확대 자막
  dy?: number | null         // 이 문장만 높이(화면 높이 %, +면 위로)
}

/** 편집실 대본 패널의 문장 — 원본 시간 기준(컷을 다시 해도 흔들리지 않는 기준점) */
export interface Sentence {
  id: string
  srcStart: number
  srcEnd: number
  text: string
  words: Word[]              // 원본 시간
  emph: Record<number, EmphKind>
  pos: Caption['pos']
  align: Caption['align']
  sfx: string | null
  zoom: boolean | null
  size?: number | null
  dy?: number | null
  off: boolean               // 끈 문장 (회색·취소선, 영상에서 잘림, 언제든 복원)
  reason?: string | null     // 엔진이 잘라낸 이유 (반복·추임새·잡담·AI 판단). 없으면 사람이 끈 것
}

/** 엔진이 분석 때 잘라낸 문장 — 원본 시간, 글자 보관 (복원하면 받아쓰기 없이 그대로 돌아온다) */
export interface DroppedCaption extends Caption { reason: string }

export interface CutAudit {
  cuts: number; boundaries: number; breath_clips: number; borderline: number; word_clips: number
  thresh_db: number | null; floor_db: number | null; speech_db: number | null
}

export interface ProCutInfo {
  level: string; fade_frames: number; jcut: number; punch: number
  xfade: number; jcuts: number; punch_in: number; hard: number; stutters: number; moved_end: number; moved_start: number
}

export type Seg = [number, number]

export interface CutInfo {
  source: string
  keep: Seg[]
  total: number
  base_keep?: Seg[]
  dropped?: DroppedCaption[]
  audit?: CutAudit | null
  pro?: ProCutInfo | null
}

export interface StepInfo { key: string; label: string; state: 'wait' | 'run' | 'done' | 'skip' }

export interface Job {
  id: string
  name: string
  stage: 'ready' | 'analyzing' | 'review' | 'rendering' | 'done' | 'error'
  steps: StepInfo[]
  step: string
  progress: number
  detail: string
  error: string
  log: string[]
  elapsed: number
  clean_video: string | null
  out_dir: string
  result: { final?: string | null; shorts?: string[]; shorts_info?: ShortInfo[]; thumbnail?: string | null; thumbnails?: string[]; srt?: string | null; meta?: string; steps?: string[]; audio?: AudioReport; upload?: UploadInfo; channel?: string; broll?: unknown[]; deliver_dir?: string; extras_dir?: string; privacy?: PrivacySummary; cards?: InfoCard[]; bleep?: { count: number; mode: string; hits: BleepHit[] }; translations?: Record<string, string> }
  duration: number
  poster: string | null
  n_captions: number
  narration: string[]
  cut: CutInfo | null
}

export interface StyleInfo {
  key: string; label: string; desc: string; font_ok: boolean; text: string; active: string | null; keyword: string | null
  box: boolean; box_color: string; glow: string | null; size: number; size_v: number; max_chars: number; max_chars_v: number
  outline: number; outline_color: string; font: string; bold: boolean
  anim: AnimKind
  pos: number; pos_v: number   // 아래에서부터 기본 높이 (화면 높이 비율) — 가로/세로 영상
}

/** 단어 애니메이션 — 엔진(styles.ANIMS)과 같은 키 */
export type AnimKind = 'auto' | 'pop' | 'bounce' | 'typing' | 'sweep' | 'none'


export interface ProjectCard { dir: string; name: string; saved: string; done: boolean; thumb: string | null; mtime: number }

export interface InitData {
  settings: Record<string, unknown>
  api_key: boolean
  langs?: { code: string; name: string }[]
  styles: StyleInfo[]
  anims: Record<AnimKind, string>
  fonts: { file: string; url: string }[]
  emphasis: Record<string, string>
  fx: FxCatalog
  sfx: Record<string, string>
  sfx_desc: Record<string, string>
  sfx_groups: { label: string; keys: string[] }[]
  projects: ProjectCard[]
  genres: { key: string; label: string; desc: string }[]
  bgm_moods: Record<string, string>
  bgm_files: string[]
  out_root: string
  active: Job | null
}

export type CutLevel = 'none' | 'gentle' | 'normal' | 'strong'
export type Accuracy = 'base' | 'small' | 'medium' | 'large-v3'

export interface AnalyzeOptions { cut: CutLevel; accuracy: Accuracy }

export interface StyleSettings {
  style: string
  pos: 'bottom' | 'middle' | 'top'
  align: 'left' | 'center' | 'right'
  scale: number
  offset: number
  anim: AnimKind
  punch_zoom: boolean
  shorts: number
  shorts_subs: boolean
  channel: string
  // ── 사운드 (Phase 4) ──
  auto_sfx: boolean          // 규칙 효과음 (숫자→딩, 반전→두둥, 항목→뽁, 전환→휙, 결론→반짝)
  auto_zoom: boolean              // 자동 강조 때 화면도 확대
  auto_highlight: 0 | 1 | 2 | 3   // 자동 강조: 중요한 말에 띠링·크게·확대 (0 끔 / 조금 / 보통 / 많이)
  sfx_level: -6 | 0 | 4      // 효과음 세기 보정(dB). 기준 피크 -14dBFS
  bgm_choice: string         // '' | 'file:<이름>.mp3' | 'mood:<분위기>'
  bgm_level: -4 | 0 | 3      // 더킹 곡선 보정(dB)
  // ── B롤 자동 삽입 (내 사진·영상 폴더, AI 생성 없음) ──
  broll_on: boolean
  broll_dir: string          // 라이브러리 폴더 (하위 폴더 이름 = 키워드)
  broll_density: 'few' | 'normal' | 'many'
  broll_skip: string[]       // 사람이 끈 cue id
  // ── 2.2 · 얼굴·번호판 가리기 (흐림/모자이크만, AI 생성 없음) ──
  privacy_faces: boolean
  privacy_plates: boolean
  privacy_keep_main: boolean // 촬영자(가장 크고 오래 나오는 얼굴)는 안 가림
  privacy_mode: 'blur' | 'pixel'
  // ── 2.2 · 숫자 인포카드 · 챕터 소제목 카드 ──
  cards_numbers: boolean
  cards_chapters: boolean
  // ── 2.3 · 비속어 삐 · 다국어 자막 ──
  bleep_on: boolean
  bleep_level: 'strong' | 'all'   // 강한 욕만 / 가벼운 비속어까지
  bleep_mode: 'beep' | 'mute'
  translate_langs: string[]       // en/ja/zh/vi/es/id/th
  translate_bilingual: string     // 화면에 같이 굽는 언어 ('' = SRT 만)
}
/** 이 영상에만 해당하는 선택 — 프로젝트 파일에 저장 (설정이 아님) */
export interface JobExtras { cards_titles: Record<string, string>; cards_skip: string[]; privacy_skip: string[]; bleep_skip: string[]; bleep_words: string[]; trans_edits: Record<string, Record<string, string>>; items: FxItem[]; look: Look; canvas: CanvasSet }

// ── 2.4 · 직접 넣는 것 (줌·사진·글자·효과음) — 엔진 fx.py 와 같은 모양. 위치는 화면 비율(%), y 는 바닥에서 위로
/** 자동 강조 계획 한 곳 (엔진 highlight.py) */
export interface HighlightMark { i: number; at: number; why: string; word: string; emph: Record<string, 'color' | 'big' | 'marker' | 'red'>; size: number | null; item: FxItem | null }
/** 재생용 가벼운 영상 — w·h 는 원본 크기, file 이 비면 원본을 그대로 튼다 */
export interface ViewClip { state: 'none' | 'running' | 'done' | 'error'; file?: string; w?: number; h?: number; key?: string }
export type FxKind = 'zoom' | 'image' | 'text' | 'sfx'
export interface FxItem {
  id: string; kind: FxKind
  at: number                 // 원본 시간(초) — 컷을 다시 해도 그 장면에 붙어 있다
  dur: number; x: number; y: number
  sfx?: string | null; sfx_db?: number
  type?: string; strength?: number                                                                     // zoom
  path?: string; w?: number; h?: number | null; full?: boolean; round?: number; shadow?: boolean; opacity?: number; ar?: number  // image (ar = 사진 가로/세로)
  text?: string; preset?: string; font?: string; color?: string; size?: number; sx?: number; sy?: number; rot?: number          // text
  fx?: string                // image·text 움직임
  name?: string              // sfx
}
/** 인물 보정·조명·색감 (0~100, 색감은 -100~100) */
export type LookKey = 'smooth' | 'white' | 'tone' | 'eyes' | 'sparkle' | 'face' | 'spot' | 'bright' | 'contrast' | 'warm' | 'sat' | 'sharp'
export type Look = Partial<Record<LookKey, number>>
export interface CanvasSet {
  ratio?: 'src' | '9:16' | '16:9' | '1:1' | '4:5' | '3:4' | 'custom'; w?: number; h?: number
  res?: number               // 짧은 변 (0 = 원본, 1080 / 1440 / 2160)
  fit?: 'cover' | 'blur' | 'white' | 'black'; cx?: number; cy?: number; zoom?: number
  quality?: 'high' | 'ultra'; speed?: number
}
export interface FxCatalog {
  zooms: { key: string; label: string; desc: string }[]; image_fx: Record<string, string>
  texts: { presets: { key: string; label: string; color: string; line: string; box: string | null; font: string; size: number }[]; fonts: Record<string, string>; fx: Record<string, string> }
  faces: { key: string; label: string; values: Look }[]; grades: { key: string; label: string; values: Look }[]
}
/** 실시간 보정용 얼굴 자리 — upto 초까지 찾음 */
export interface FaceScan { state: 'none' | 'running' | 'done' | 'error'; upto: number; pct?: number; key?: string; tracks: { t: number[]; v: number[][]; skin: number[] }[] }
/** 비속어 삐 자리 하나 */
export interface BleepHit { id: string; cap: number; word: string; masked: string; start: number; end: number; level: 'strong' | 'mild' }
export interface BleepPlan { hits: BleepHit[]; masked: string[]; level: string }
/** 번역 상태 + 지금 자막에 맞는 번역 줄(캐시) */
export interface TransState { lines: Record<string, (string | null)[]>; engine: 'claude' | 'offline'; engine_label: string; model_ready: boolean; download: { state: string; pct: number; error: string }; state: 'idle' | 'running' | 'done' | 'error'; pct: number; error: string; langs: string[] }
/** 인포카드 한 장 — 숫자(number) 또는 챕터(chapter) */
export interface InfoCard { id: string; kind: 'number' | 'chapter'; at: number; dur: number; title: string; sub: string; text: string; unit: string }
/** 가리기 스캔이 찾은 한 개체(사람 얼굴 / 번호판) */
export interface PrivacyTrack { id: string; kind: 'face' | 'plate'; start: number; end: number; n: number; size: number; main: boolean; thumb: string }
export interface PrivacyScan { key: string; duration: number; faces: boolean; plates: boolean; note: string; tracks: PrivacyTrack[]; n_faces: number; n_plates: number }
export interface PrivacySummary { faces: number; plates: number; found_faces: number; found_plates: number; main_kept: boolean; note: string }
export interface PrivacyState { state: 'idle' | 'running' | 'done' | 'error'; pct: number; error: string; scan: PrivacyScan | null; summary: PrivacySummary | null }
/** B롤 라이브러리 키워드 (폴더 이름) */
export interface BrollKeyword { key: string; count: number; videos: number; sample: string | null }
export interface BrollLibrary { ok: boolean; dir: string; keywords: BrollKeyword[]; total: number }
/** 계획된 B롤 한 자리 — 어느 문장의 어느 말에 무엇이 깔리는지 */
export interface BrollCue { id: string; start: number; dur: number; keyword: string; asset: string; is_video: boolean; text: string }

/** 서버가 계산한 사운드 계획 — 타임라인·미리듣기가 그대로 쓴다 (완성본과 같은 규칙) */
export interface SoundCue { at: number; name: string; label: string; why: string; prio: number; source: 'manual' | 'auto' | 'overlay' | 'item'; db?: number }
export interface SoundPlan {
  cues: SoundCue[]
  speech: [number, number][]
  duck: [number, number][]           // (t, dB) 0.1초 간격 목표 곡선
  levels: { speech: number; gap: number; edge: number; fade_ms: number }
  count: number; max_per_10s: number; min_gap: number | null
  zooms?: FxItem[]                   // '강조 순간 확대' 자리 (편집본 시간)
}
export interface BgmTrack { name: string; stem: string; title: string; note: string; mood?: string; artist?: string }
/** 숏츠 한 개 — 어디를 왜 골랐는지 */
export interface ShortInfo { file: string; start: number; end: number; duration: number; hook: string; why: string[]; score: number }
/** 업로드 정보 — 제목 5안·설명·태그·챕터 (복사해서 바로 붙여넣기) */
export interface UploadInfo { titles: string[]; description: string; hashtags: string[]; tags: string[]; keywords: string[]; chapters: [number, string][] }
export interface ChannelPreset { key: string; name: string; chip: string; accent: string; tags: string[]; note: string }
export interface AudioReport {
  sfx?: { count: number; real: number; voice_tp: number; target_peak_db: number; max_per_10s: number; min_gap: number | null; cues: SoundCue[] }
  bgm?: { track: string; speech_sec: number; speech_ratio: number; segments: number; speech_db: number; gap_db: number; edge_db: number; fade_ms: number }
  master?: { lufs: number; tp: number; lra: number; target: number }
  jumps?: { jumps: number; where: [number, number][]; threshold_db: number }
}

/** 첫 실행 준비 상태 (GET /api/setup) */
export interface ModelStatus { model: string; label: string; ready: boolean; running: boolean; pct: number; have_mb: number; size_mb: number; error: string }
export interface SetupState {
  onboarded: boolean; version: string; gpu: string; cuda: boolean; disk_free_gb: number
  model: ModelStatus
  models: { key: string; label: string; size_mb: number; ready: boolean }[]
}
/** 셸(Rust)이 알려주는 엔진 런타임 상태 — 설치본에서만 의미 있음 */
export interface EngineState {
  mode: 'dev' | 'ready' | 'needs_bootstrap' | 'bootstrapping' | 'error'
  status: { step: string; pct: number; msg: string; done: boolean; error: string } | null
  runtime_dir: string
}
export interface UpdateInfo { version: string; date?: string; body?: string }

/** 일괄 편집 — 영상 여러 개를 순서대로 완성본까지 */
export interface BatchItem {
  src: string; name: string
  state: 'wait' | 'analyzing' | 'rendering' | 'done' | 'error' | 'skipped'
  out_dir: string; final?: string | null; thumb?: string | null; error: string; job?: string
  summary: { length?: string; captions?: number; cuts?: number; shorts?: number; broll?: number }
  started: number; finished: number
}
export interface BatchState {
  id: string; state: 'idle' | 'running' | 'cancelling' | 'done'
  items: BatchItem[]; notify: boolean; created: number; finished: number
  done: number; failed: number; total: number; report: string; report_sent: boolean | null
  current: Job | null; elapsed: number
}
export interface QueuedFile { src: string; name: string; duration: number }
export interface KakaoStatus { connected: boolean; has_key: boolean; last_sent: string; last_error: string }

/** 브랜드 키트 — 로고·포인트색·자막 스타일·명함·오프닝/엔딩·해시태그 한 벌 */
export interface Brand {
  key: string; name: string; chip: string; accent: string; style: string
  logo: string; logo_path: string | null
  company: string; phone: string; site: string; message: string; tags: string[]
  intro: string; intro_path: string | null; outro: string; outro_path: string | null
  card_theme: 'blur' | 'white' | 'navy'
  wm_on: boolean; wm_pos: 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left'; wm_size: number
  card_opening: boolean; card_ending: boolean
  note?: string; builtin: boolean; modified: boolean
}
export interface BrandList { brands: Brand[]; card_themes: Record<string, string>; wm_pos: Record<string, string> }
