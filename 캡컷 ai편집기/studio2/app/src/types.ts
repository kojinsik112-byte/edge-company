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
  result: { final?: string | null; shorts?: string[]; shorts_info?: ShortInfo[]; thumbnail?: string | null; thumbnails?: string[]; srt?: string | null; meta?: string; steps?: string[]; audio?: AudioReport; upload?: UploadInfo; channel?: string }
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
}

/** 단어 애니메이션 — 엔진(styles.ANIMS)과 같은 키 */
export type AnimKind = 'auto' | 'pop' | 'bounce' | 'typing' | 'sweep' | 'none'


export interface ProjectCard { dir: string; name: string; saved: string; done: boolean; thumb: string | null; mtime: number }

export interface InitData {
  settings: Record<string, unknown>
  api_key: boolean
  styles: StyleInfo[]
  anims: Record<AnimKind, string>
  fonts: { file: string; url: string }[]
  emphasis: Record<string, string>
  sfx: Record<string, string>
  sfx_desc: Record<string, string>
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
  channel: 'edge' | 'acro'
  // ── 사운드 (Phase 4) ──
  auto_sfx: boolean          // 규칙 효과음 (숫자→딩, 반전→두둥, 항목→뽁, 전환→휙, 결론→반짝)
  sfx_level: -6 | 0 | 4      // 효과음 세기 보정(dB). 기준 피크 -14dBFS
  bgm_choice: string         // '' | 'file:<이름>.mp3' | 'mood:<분위기>'
  bgm_level: -4 | 0 | 3      // 더킹 곡선 보정(dB)
}

/** 서버가 계산한 사운드 계획 — 타임라인·미리듣기가 그대로 쓴다 (완성본과 같은 규칙) */
export interface SoundCue { at: number; name: string; label: string; why: string; prio: number; source: 'manual' | 'auto' | 'overlay' }
export interface SoundPlan {
  cues: SoundCue[]
  speech: [number, number][]
  duck: [number, number][]           // (t, dB) 0.1초 간격 목표 곡선
  levels: { speech: number; gap: number; edge: number; fade_ms: number }
  count: number; max_per_10s: number; min_gap: number | null
}
export interface BgmTrack { name: string; stem: string; title: string; note: string }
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
