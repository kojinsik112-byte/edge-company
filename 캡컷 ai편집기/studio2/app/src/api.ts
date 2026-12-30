/** 파이썬 사이드카(FastAPI) 호출. Tauri 안에서는 127.0.0.1:8818 직접, 브라우저 개발 모드에서는 Vite 프록시(/api). */
import type { BatchState, BgmTrack, Brand, BrandList, BrollCue, BrollLibrary, Caption, ChannelPreset, EngineState, InfoCard, InitData, Job, JobExtras, KakaoStatus, PrivacyState, QueuedFile, Seg, SetupState, SoundPlan, UpdateInfo, BleepPlan, TransState, FxItem, Look, LookClip, HighlightMark, ViewClip } from './types'

declare global {
  interface Window { __TAURI_INTERNALS__?: unknown }
}

export const isTauri = (): boolean => typeof window !== 'undefined' && !!window.__TAURI_INTERNALS__

export const API_BASE = isTauri() ? 'http://127.0.0.1:8818' : ''

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(API_BASE + path, { ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) } })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) {
    const msg = (data && (data.detail || data.error)) || `요청에 실패했어요 (${r.status})`
    throw Object.assign(new Error(typeof msg === 'string' ? msg : JSON.stringify(msg)), { status: r.status, data })
  }
  return data as T
}

export const api = {
  init: () => req<InitData>('/api/init'),
  ping: () => req<{ ok: boolean; version: string }>('/api/ping?alive=1'),
  projects: () => req<InitData['projects']>('/api/projects'),
  openProject: (dir: string) => req<Job>('/api/projects/open', { method: 'POST', body: JSON.stringify({ dir }) }),
  createJob: (path: string) => req<Job>('/api/jobs', { method: 'POST', body: JSON.stringify({ path }) }),
  pick: () => req<Job | { cancelled: true }>('/api/pick', { method: 'POST', body: '{}' }),
  job: (id: string) => req<Job>(`/api/jobs/${id}`),
  active: () => req<{ job: Job | null }>('/api/active'),
  analyze: (id: string, options: Record<string, unknown>) =>
    req<Job>(`/api/jobs/${id}/analyze`, { method: 'POST', body: JSON.stringify({ options }) }),
  render: (id: string, options: Record<string, unknown>, captions: Caption[]) =>
    req<Job>(`/api/jobs/${id}/render`, { method: 'POST', body: JSON.stringify({ options, captions }) }),
  captions: (id: string) => req<{ captions: Caption[]; keywords: string[]; cut: Job['cut'] } & JobExtras>(`/api/jobs/${id}/captions`),
  extras: (id: string, e: Partial<JobExtras>) => req<{ ok: boolean } & JobExtras>(`/api/jobs/${id}/extras`, { method: 'POST', body: JSON.stringify(e) }),
  saveCaptions: (id: string, captions: Caption[]) =>
    req<{ ok: boolean; saved: string }>(`/api/jobs/${id}/captions`, { method: 'POST', body: JSON.stringify({ captions }) }),
  sentences: (id: string, off: Seg[], on: Seg[] = []) =>
    req<{ captions: Caption[]; cut: Job['cut']; clean_video: string; v: number }>(`/api/jobs/${id}/sentences`, {
      method: 'POST', body: JSON.stringify({ off, on }),
    }),
  /** 미리보기용 ASS — 내보내기와 같은 엔진(styles.build_ass)이 같은 인자로 만든 문서 */
  ass: async (body: Record<string, unknown>): Promise<string> => {
    const r = await fetch(`${API_BASE}/api/ass`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    if (!r.ok) throw new Error('자막을 그리지 못했어요')
    return r.text()
  },
  fontUrl: (file: string) => `${API_BASE}/api/fonts/${encodeURIComponent(file)}`,
  settings: (s: Record<string, unknown>) => req<Record<string, unknown>>('/api/settings', { method: 'POST', body: JSON.stringify(s) }),
  open: (path: string) => req<{ ok: boolean }>('/api/open', { method: 'POST', body: JSON.stringify({ path }) }),

  async upload(file: File): Promise<Job> {
    const r = await fetch(`${API_BASE}/api/upload?name=${encodeURIComponent(file.name)}`, { method: 'PUT', body: file })
    if (!r.ok) throw new Error('영상을 올리지 못했어요')
    return (await r.json()) as Job
  },

  media: (p: string, v?: number) => `${API_BASE}/api/media?p=${encodeURIComponent(p)}${v ? `&v=${v}` : ''}`,
  preview: (style: string, jobId: string | undefined, q: Record<string, string | number>) => {
    const qs = new URLSearchParams({ ...(jobId ? { job: jobId } : {}), ...Object.fromEntries(Object.entries(q).map(([k, v]) => [k, String(v)])) })
    return `${API_BASE}/api/preview/${style}.jpg?${qs}`
  },
  sfxUrl: (name: string) => `${API_BASE}/api/sfx-file/${name}`,
  bgmUrl: (choice: string) => choice.startsWith('file:')
    ? `${API_BASE}/api/bgm-file/${encodeURIComponent(choice.slice(5))}`
    : choice.startsWith('mood:') ? `${API_BASE}/api/bgm/${choice.slice(5)}.wav` : '',
  bgmLibrary: () => req<{ files: BgmTrack[] }>('/api/bgm-library'),
  channels: () => req<{ channels: ChannelPreset[] }>('/api/channels'),
  batchResend: () => req<BatchState>('/api/batch/resend', { method: 'POST', body: '{}' }),
  brands: () => req<BrandList>('/api/brands'),
  brandCreate: (name: string) => req<Brand>('/api/brands', { method: 'POST', body: JSON.stringify({ name }) }),
  brandSave: (key: string, patch: Partial<Brand>) => req<Brand>(`/api/brands/${key}`, { method: 'PUT', body: JSON.stringify(patch) }),
  brandDelete: (key: string) => req<{ brands: Brand[] }>(`/api/brands/${key}`, { method: 'DELETE' }),
  brandClip: (key: string, kind: 'intro' | 'outro', path: string) => req<Brand>(`/api/brands/${key}/clip`, { method: 'POST', body: JSON.stringify({ kind, path }) }),
  brandCard: (key: string, kind: 'opening' | 'ending', jobId?: string, v?: number) => `${API_BASE}/api/brands/${key}/card.jpg?kind=${kind}${jobId ? `&job=${jobId}` : ''}&v=${v || 0}`,
  async brandLogo(key: string, file: File): Promise<Brand> {
    const r = await fetch(`${API_BASE}/api/brands/${key}/logo?name=${encodeURIComponent(file.name)}`, { method: 'PUT', body: file })
    if (!r.ok) throw new Error('로고를 올리지 못했어요')
    return (await r.json()) as Brand
  },
  batch: () => req<BatchState>('/api/batch'),
  batchExpand: (paths: string[]) => req<{ files: QueuedFile[] }>('/api/batch/expand', { method: 'POST', body: JSON.stringify({ paths }) }),
  batchStart: (paths: string[], options: Record<string, unknown>, notify: boolean) =>
    req<BatchState>('/api/batch', { method: 'POST', body: JSON.stringify({ paths, options, notify }) }),
  batchCancel: () => req<BatchState>('/api/batch/cancel', { method: 'POST', body: '{}' }),
  batchClear: () => req<BatchState>('/api/batch/clear', { method: 'POST', body: '{}' }),
  kakao: () => req<KakaoStatus>('/api/notify/kakao'),
  kakaoKey: (rest_key: string) => req<{ url: string }>('/api/notify/kakao/key', { method: 'POST', body: JSON.stringify({ rest_key }) }),
  kakaoCode: (code: string) => req<{ ok: boolean } & KakaoStatus>('/api/notify/kakao/code', { method: 'POST', body: JSON.stringify({ code }) }),
  kakaoTest: () => req<{ ok: boolean } & KakaoStatus>('/api/notify/kakao/test', { method: 'POST', body: '{}' }),
  kakaoDisconnect: () => req<KakaoStatus>('/api/notify/kakao', { method: 'DELETE' }),
  pickDir: (title: string) => req<{ path: string } | { cancelled: true }>('/api/pick-dir', { method: 'POST', body: JSON.stringify({ title }) }),
  brollScan: (dir: string) => req<BrollLibrary>(`/api/broll/scan?dir=${encodeURIComponent(dir)}`),
  brollPlan: (captions: Caption[], total: number, options: Record<string, unknown>) =>
    req<{ cues: BrollCue[] }>('/api/broll/plan', { method: 'POST', body: JSON.stringify({ captions, total, options }) }),
  /** 인포카드·챕터 카드 자리 — 완성본과 같은 규칙(infocards.plan_cards) */
  cardsPlan: (captions: Caption[], total: number, options: Record<string, unknown>, titles: Record<string, string>, skip: string[]) =>
    req<{ cards: InfoCard[] }>('/api/cards-plan', { method: 'POST', body: JSON.stringify({ captions, total, options, titles, skip }) }),
  /** 비속어 삐 자리 — 완성본과 같은 규칙(bleep.plan_bleep) */
  bleepPlan: (captions: Caption[], options: Record<string, unknown>, skip: string[], words: string[]) =>
    req<BleepPlan>('/api/bleep-plan', { method: 'POST', body: JSON.stringify({ captions, options, skip, words }) }),
  translateStart: (id: string, langs: string[]) => req<{ ok: boolean; error?: string }>(`/api/jobs/${id}/translate`, { method: 'POST', body: JSON.stringify({ langs }) }),
  translateLines: (id: string, captions: Caption[], langs: string[]) =>
    req<TransState>(`/api/jobs/${id}/translate-lines`, { method: 'POST', body: JSON.stringify({ captions, langs }) }),
  translateEdit: (id: string, lang: string, src: string, text: string) =>
    req<{ ok: boolean }>(`/api/jobs/${id}/translate-edit`, { method: 'POST', body: JSON.stringify({ lang, src, text }) }),
  privacyScan: (id: string, faces: boolean, plates: boolean) =>
    req<PrivacyState>(`/api/jobs/${id}/privacy-scan`, { method: 'POST', body: JSON.stringify({ faces, plates }) }),
  privacyGet: (id: string, faces: boolean, plates: boolean, keepMain: boolean) =>
    req<PrivacyState>(`/api/jobs/${id}/privacy?faces=${faces ? 1 : 0}&plates=${plates ? 1 : 0}&keep_main=${keepMain ? 1 : 0}`),
  setup: (model?: string) => req<SetupState>(`/api/setup${model ? `?model=${encodeURIComponent(model)}` : ''}`),
  setupModel: (model: string) => req<SetupState['model']>('/api/setup/model', { method: 'POST', body: JSON.stringify({ model }) }),
  setupDone: () => req<{ ok: boolean }>('/api/setup/done', { method: 'POST', body: '{}' }),
  /** 사운드 계획 — 완성본과 같은 규칙으로 효과음 자리·BGM 더킹 곡선을 계산 */
  mySfx: (open: boolean) => req<Pick<InitData, 'sfx' | 'sfx_desc' | 'sfx_groups'>>('/api/my-sfx', { method: 'POST', body: JSON.stringify({ open }) }),
  highlights: (captions: Caption[], items: FxItem[], level: number, move: boolean) => req<{ marks: HighlightMark[] }>('/api/highlights', { method: 'POST', body: JSON.stringify({ captions, items, level, move }) }),
  view: (id: string) => req<ViewClip>(`/api/jobs/${id}/view`),
  soundPlan: (captions: Caption[], total: number, auto_sfx: boolean, items: FxItem[], punch_zoom: boolean) =>
    req<SoundPlan>('/api/sound-plan', { method: 'POST', body: JSON.stringify({ captions, total, auto_sfx, items, punch_zoom }) }),
  /** 사진 넣기 — 프로젝트 폴더로 복사된다 */
  async addImage(id: string, file: Blob, name: string): Promise<{ path: string; w: number; h: number }> {
    const r = await fetch(`${API_BASE}/api/jobs/${id}/image?name=${encodeURIComponent(name)}`, { method: 'PUT', body: file })
    const d = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(d.detail || '사진을 넣지 못했어요')
    return d
  },
  /** 멈춘 화면에 보정을 입힌 사진 — 완성본과 같은 계산 */
  async lookStill(id: string, t: number, look: Look): Promise<{ url: string; faces: number }> {
    const r = await fetch(`${API_BASE}/api/jobs/${id}/look.jpg`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ t, look }) })
    if (!r.ok) throw new Error('보정 미리보기를 만들지 못했어요')
    return { url: URL.createObjectURL(await r.blob()), faces: Number(r.headers.get('X-Faces') || 0) }
  },
  lookClip: (id: string, look: Look) => req<LookClip>(`/api/jobs/${id}/look-clip`, { method: 'POST', body: JSON.stringify({ look }) }),
  lookClipCancel: (id: string) => req<LookClip>(`/api/jobs/${id}/look-clip`, { method: 'POST', body: JSON.stringify({ cancel: true }) }),
  lookClipState: (id: string) => req<LookClip>(`/api/jobs/${id}/look-clip`),
  linesUrl: (i: number, w: number, h: number) => `${API_BASE}/api/fx-lines/${i}.png?w=${Math.round(w)}&h=${Math.round(h)}`,
  frame: (id: string, t: number) => `${API_BASE}/api/jobs/${id}/frame.jpg?t=${t.toFixed(1)}`,

  /** SSE 구독: 상태가 바뀔 때마다 Job 전체. 끝나면 onEnd. */
  events(id: string, onJob: (j: Job) => void, onEnd: () => void): () => void {
    const es = new EventSource(`${API_BASE}/api/jobs/${id}/events`)
    es.onmessage = (e) => { try { onJob(JSON.parse(e.data) as Job) } catch { /* ignore */ } }
    es.addEventListener('end', () => { es.close(); onEnd() })
    es.onerror = () => { es.close(); onEnd() }
    return () => es.close()
  },
}

/** Tauri 창에 파일을 끌어다 놓으면 '경로'를 준다. 브라우저에서는 File 객체. */
export async function listenFileDrop(onPaths: (paths: string[]) => void, onHover: (over: boolean) => void): Promise<() => void> {
  if (!isTauri()) return () => {}
  const { getCurrentWebview } = await import('@tauri-apps/api/webview')
  const un = await getCurrentWebview().onDragDropEvent((ev) => {
    const p = ev.payload
    if (p.type === 'enter' || p.type === 'over') onHover(true)
    else if (p.type === 'leave') onHover(false)
    else if (p.type === 'drop') { onHover(false); onPaths(p.paths) }
  })
  return un
}

/** 폴더 고르기 — 설치본은 윈도우 대화상자, 브라우저 개발 모드는 파이썬 쪽 창 */
export async function pickDirectory(title: string): Promise<string | null> {
  if (isTauri()) {
    const { open } = await import('@tauri-apps/plugin-dialog')
    const r = await open({ directory: true, multiple: false, title })
    return typeof r === 'string' ? r : null
  }
  const r = await api.pickDir(title)
  return 'path' in r ? r.path : null
}

/** 영상 여러 개 고르기 (일괄 편집) */
export async function pickVideosNative(): Promise<string[]> {
  if (!isTauri()) return []
  const { open } = await import('@tauri-apps/plugin-dialog')
  const r = await open({ multiple: true, filters: [{ name: '영상', extensions: ['mp4', 'mov', 'mkv', 'avi', 'webm', 'm4v'] }] })
  return Array.isArray(r) ? r : typeof r === 'string' ? [r] : []
}
/** 바깥 주소 열기 — 설치본은 기본 브라우저, 개발 모드는 새 탭 */
export async function openUrl(url: string): Promise<void> {
  if (isTauri()) { const { open } = await import('@tauri-apps/plugin-shell'); await open(url); return }
  window.open(url, '_blank', 'noopener')
}

export async function pickVideoNative(): Promise<string | null> {
  if (!isTauri()) return null
  const { open } = await import('@tauri-apps/plugin-dialog')
  const r = await open({ multiple: false, filters: [{ name: '영상', extensions: ['mp4', 'mov', 'mkv', 'avi', 'webm', 'm4v'] }] })
  return typeof r === 'string' ? r : null
}

// ── 셸(Rust) 명령 — 설치본에서만. 브라우저 개발 모드에서는 '개발' 상태를 돌려준다
export async function engineState(): Promise<EngineState> {
  if (!isTauri()) return { mode: 'dev', status: null, runtime_dir: '' }
  const { invoke } = await import('@tauri-apps/api/core')
  return invoke<EngineState>('engine_state')
}
export async function bootstrapEngine(): Promise<boolean> {
  if (!isTauri()) return false
  const { invoke } = await import('@tauri-apps/api/core')
  return invoke<boolean>('bootstrap_engine')
}
export async function restartEngine(): Promise<boolean> {
  if (!isTauri()) return false
  const { invoke } = await import('@tauri-apps/api/core')
  return invoke<boolean>('restart_engine')
}

// ── 자동 업데이트 (GitHub 릴리스 latest.json · 서명 검증은 플러그인이 한다)
export async function checkUpdate(): Promise<UpdateInfo | null> {
  if (!isTauri()) return null
  try {
    const { check } = await import('@tauri-apps/plugin-updater')
    const u = await check()
    return u ? { version: u.version, date: u.date, body: u.body } : null
  } catch { return null }
}
export async function installUpdate(onProgress: (pct: number) => void): Promise<void> {
  const { check } = await import('@tauri-apps/plugin-updater')
  const { relaunch } = await import('@tauri-apps/plugin-process')
  const u = await check()
  if (!u) return
  let total = 0, got = 0
  await u.downloadAndInstall((ev) => {
    if (ev.event === 'Started') total = ev.data.contentLength || 0
    else if (ev.event === 'Progress') { got += ev.data.chunkLength; if (total) onProgress(Math.round((got / total) * 100)) }
    else if (ev.event === 'Finished') onProgress(100)
  })
  await relaunch()
}
