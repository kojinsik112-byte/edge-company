/** 앱 전역 상태 — 작은 외부 스토어 (useSyncExternalStore). */
import { useSyncExternalStore } from 'react'
import { api, checkUpdate, engineState } from './api'
import { captionsFromSentences, normalizeKeep, sentencesFromCaptions, subtract } from './timemap'
import type { AnalyzeOptions, BatchState, BgmTrack, Brand, BrollCue, BrollLibrary, EngineState, InfoCard, InitData, Job, JobExtras, PrivacyState, QueuedFile, Seg, Sentence, SetupState, SoundPlan, StyleSettings, UpdateInfo, BleepPlan, TransState } from './types'

export type Screen = 'setup' | 'home' | 'working' | 'room' | 'export' | 'batch' | 'brand'

export interface State {
  screen: Screen
  init: InitData | null
  offline: boolean
  job: Job | null
  sentences: Sentence[]
  cur: string | null              // 선택한 문장 id
  time: number                    // 편집본 재생 위치
  playing: boolean
  analyze: AnalyzeOptions
  style: StyleSettings
  dirty: boolean                  // 끈/켠 문장이 서버와 아직 안 맞음
  syncing: boolean                // 서버에서 컷을 다시 자르는 중
  toast: string | null
  sound: SoundPlan | null         // 효과음 자리·BGM 더킹 곡선 (서버 계산, 문장·설정 바뀌면 갱신)
  bgmTracks: BgmTrack[]           // assets/bgm 로열티프리 음원
  channels: Brand[]               // 채널 = 브랜드 키트 목록 (엣지컴퍼니 / 아크로 / 사용자가 만든 것)
  setup: SetupState | null        // 첫 실행 준비 상태 (모델·GPU)
  engine: EngineState | null      // 셸이 보는 엔진 런타임 상태 (설치본)
  offlineSince: number            // 엔진 응답 없음 시작 시각 (0 = 정상)
  update: UpdateInfo | null       // 새 버전이 있으면
  updatePct: number               // 업데이트 내려받기 진행률 (-1 = 안 함)
  brollLib: BrollLibrary | null   // B롤 라이브러리(폴더) 스캔 결과
  broll: BrollCue[]               // 지금 자막·설정으로 깔릴 B롤 자리 (서버 계산)
  batch: BatchState | null        // 일괄 편집 큐 상태 (엔진이 가짐)
  queue: QueuedFile[]             // 시작 전: 놓은 영상 목록
  cards: InfoCard[]               // 지금 자막·설정으로 얹힐 숫자·챕터 카드 (서버 계산, 완성본과 같은 규칙)
  extras: JobExtras               // 이 영상에만 해당하는 선택 (챕터 제목·뺀 카드·안 가릴 사람) — 프로젝트에 저장
  privacy: PrivacyState | null    // 얼굴·번호판 스캔 상태·트랙 목록
  bleep: BleepPlan | null         // 비속어 삐 자리 (서버 계산, 완성본과 같은 규칙)
  trans: TransState | null        // 번역 상태 + 줄
}
const EMPTY_EXTRAS: JobExtras = { cards_titles: {}, cards_skip: [], privacy_skip: [], bleep_skip: [], bleep_words: [], trans_edits: {} }

const DEFAULT_STYLE: StyleSettings = {
  style: 'edge', pos: 'bottom', align: 'center', scale: 100, offset: 0, anim: 'auto', punch_zoom: true,
  shorts: 3, shorts_subs: true, channel: 'edge',
  auto_sfx: true, sfx_level: 0, bgm_choice: '', bgm_level: 0,
  broll_on: false, broll_dir: '', broll_density: 'normal', broll_skip: [],
  privacy_faces: false, privacy_plates: false, privacy_keep_main: true, privacy_mode: 'blur',
  cards_numbers: true, cards_chapters: true,
  bleep_on: false, bleep_level: 'strong', bleep_mode: 'beep', translate_langs: [], translate_bilingual: '',
}

let state: State = {
  screen: 'home', init: null, offline: false, job: null, sentences: [], cur: null, time: 0, playing: false,
  analyze: { cut: 'normal', accuracy: 'large-v3' },
  style: DEFAULT_STYLE, dirty: false, syncing: false, toast: null, sound: null, bgmTracks: [], channels: [], setup: null, engine: null, offlineSince: 0, update: null, updatePct: -1, brollLib: null, broll: [], batch: null, queue: [], cards: [], extras: EMPTY_EXTRAS, privacy: null, bleep: null, trans: null,
}
const subs = new Set<() => void>()
function set(patch: Partial<State> | ((s: State) => Partial<State>)) {
  const p = typeof patch === 'function' ? patch(state) : patch
  state = { ...state, ...p }
  subs.forEach((fn) => fn())
}
export function useStore<T>(sel: (s: State) => T): T {
  return useSyncExternalStore((fn) => { subs.add(fn); return () => subs.delete(fn) }, () => sel(state))
}
export const getState = () => state

let toastTimer: number | undefined
export function toast(msg: string) {
  set({ toast: msg })
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => set({ toast: null }), 2600)
}

// ── 파생값 ─────────────────────────────────────────────────────────────
export function baseKeep(j: Job | null): Seg[] {
  if (!j?.cut) return j ? [[0, j.duration]] : []
  return normalizeKeep((j.cut.base_keep || j.cut.keep) as Seg[], j.cut.total)
}
/** 지금 재생 중인 깨끗한 영상(clean)의 컷 */
export function currentKeep(j: Job | null): Seg[] {
  if (!j?.cut) return j ? [[0, j.duration]] : []
  return normalizeKeep(j.cut.keep as Seg[], j.cut.total)
}
/** 사람이 끈 문장을 뺀 최종 컷 */
export function wantedKeep(j: Job | null, sents: Sentence[]): Seg[] {
  const off: Seg[] = sents.filter((s) => s.off).map((s) => [s.srcStart, s.srcEnd])
  return subtract(baseKeep(j), off)
}

const OFF_KEY = (id: string) => `edge.off.${id}`  // id = 프로젝트 폴더 (작업 id 는 열 때마다 바뀜)
function loadOff(id: string): Sentence[] {
  try { return JSON.parse(localStorage.getItem(OFF_KEY(id)) || '[]') as Sentence[] } catch { return [] }
}
function saveOff(id: string, sents: Sentence[]) {
  localStorage.setItem(OFF_KEY(id), JSON.stringify(sents.filter((s) => s.off && !s.reason)))
}

// ── 동작 ───────────────────────────────────────────────────────────────
export async function boot() {
  // 설치본: 엔진 런타임이 아직 없으면(첫 실행) 준비 화면으로 — 엔진 API 는 그 뒤에 뜬다
  try {
    const eng = await engineState()
    set({ engine: eng })
    if (eng.mode === 'needs_bootstrap' || eng.mode === 'bootstrapping' || eng.mode === 'error') {
      set({ screen: 'setup', offline: false })
      return
    }
  } catch { /* 브라우저 개발 모드 */ }
  try {
    const init = await api.init()
    const saved = init.settings as Partial<StyleSettings & AnalyzeOptions>
    const setup = await api.setup().catch(() => null)
    set({
      init, setup, offline: false, offlineSince: 0,
      screen: setup && !setup.onboarded ? 'setup' : state.screen === 'setup' ? 'home' : state.screen,
      style: { ...DEFAULT_STYLE, ...pick(saved, ['style', 'pos', 'align', 'scale', 'offset', 'anim', 'punch_zoom', 'shorts', 'shorts_subs', 'channel', 'auto_sfx', 'sfx_level', 'bgm_choice', 'bgm_level', 'broll_on', 'broll_dir', 'broll_density', 'broll_skip', 'privacy_faces', 'privacy_plates', 'privacy_keep_main', 'privacy_mode', 'cards_numbers', 'cards_chapters', 'bleep_on', 'bleep_level', 'bleep_mode', 'translate_langs', 'translate_bilingual']) },
      analyze: { cut: saved.cut || 'normal', accuracy: saved.accuracy || 'large-v3' },
    })
    // 일괄 편집이 돌고 있으면 그 화면으로. 아니면 돌고 있는 개별 작업(앱 재시작 전 작업 등)에 붙는다
    const b = await api.batch().catch(() => null)
    if (b) set({ batch: b })
    if (b && (b.state === 'running' || b.state === 'cancelling')) {
      if (state.screen === 'home') set({ screen: 'batch' })
    } else if (init.active && (init.active.stage === 'analyzing' || init.active.stage === 'rendering')) {
      set({ job: init.active, screen: init.active.stage === 'rendering' ? 'export' : 'working' })
      follow(init.active.id)
    }
    if (state.update === null) void checkUpdate().then((u) => { if (u) set({ update: u }) })
    watchActive()
    watchBatch()
    void refreshBatch()
  } catch {
    set((s) => ({ offline: true, offlineSince: s.offlineSince || Date.now() }))
    window.setTimeout(boot, 1500)
  }
}

export async function refreshSetup(model?: string) {
  try { set({ setup: await api.setup(model) }) } catch { /* 엔진이 아직 안 떴음 */ }
}
export async function refreshEngine() {
  try { set({ engine: await engineState() }) } catch { /* 개발 모드 */ }
}
export async function finishSetup() {
  try { await api.setupDone() } catch { /* 저장 실패해도 진행 */ }
  set((s) => ({ screen: 'home', setup: s.setup ? { ...s.setup, onboarded: true } : s.setup }))
}
export function setUpdatePct(pct: number) { set({ updatePct: pct }) }
function pick<T extends object>(o: Partial<T>, keys: (keyof T)[]): Partial<T> {
  const r: Partial<T> = {}
  for (const k of keys) if (o[k] !== undefined) r[k] = o[k]
  return r
}

export async function startWithPath(path: string) {
  try {
    const job = await api.createJob(path)
    await startAnalyze(job)
  } catch (e) { toast((e as Error).message) }
}
export async function startWithFile(file: File) {
  try {
    toast('영상을 받고 있어요')
    const job = await api.upload(file)
    await startAnalyze(job)
  } catch (e) { toast((e as Error).message) }
}
async function startAnalyze(job: Job) {
  const { analyze, style } = state
  // auto_emph: 분석 때 문장당 핵심어 1~2개를 미리 강조(숫자·가격·제품명=포인트색, 감정=크게, 경고=빨강) → 편집실에서 단어마다 바꿀 수 있다
  // 새로 분석하면 예전 분석에서 끈 문장 목록은 버린다 (시간이 우연히 같아 새 문장이 꺼진 채 열리는 것 방지)
  localStorage.removeItem(OFF_KEY(job.out_dir))
  const j = await api.analyze(job.id, { ...analyze, ...style, smart_edit: true, ai_typo_fix: true, auto_emph: true })
  set({ job: j, screen: 'working', sentences: [], cur: null, time: 0 })
  follow(j.id)
}

let unfollow: (() => void) | null = null
let activeTimer = 0

/** 시작 화면에 있을 때 엔진에 이미 돌고 있는 작업(다른 창·자동 실행·앱 재시작 전 작업)이 있으면 그 화면으로 붙는다. */
function watchActive() {
  if (activeTimer) return
  activeTimer = window.setInterval(async () => {
    if (state.screen !== 'home' || state.job) return
    // 일괄 편집이 돌고 있으면 그 화면으로 (개별 작업 화면으로 끌려가지 않게)
    const b = await api.batch().catch(() => null)
    if (b && (b.state === 'running' || b.state === 'cancelling')) { set({ batch: b, screen: 'batch' }); return }
    const a = await api.active().then((r) => r.job).catch(() => null)
    if (a && (a.stage === 'analyzing' || a.stage === 'rendering')) {
      set({ job: a, screen: a.stage === 'rendering' ? 'export' : 'working' })
      follow(a.id)
    }
  }, 4000)
}
function follow(id: string) {
  unfollow?.()
  unfollow = api.events(id, (j) => set({ job: j }), async () => {
    unfollow = null
    const j = await api.job(id).catch(() => null)
    if (!j) return
    set({ job: j })
    if (j.stage === 'review') { if (state.screen !== 'export') await enterRoom(j) }
    else if (j.stage === 'done') set({ screen: 'export' })
    else if (j.stage === 'error') toast(j.error || '작업을 끝내지 못했어요')
  })
}

export async function openProject(dir: string) {
  try {
    const j = await api.openProject(dir)
    set({ job: j })
    if (j.stage === 'review' || j.stage === 'done') await enterRoom(j)
    else { set({ screen: 'working' }); follow(j.id) }
  } catch (e) { toast((e as Error).message) }
}

async function enterRoom(j: Job) {
  const { captions, cards_titles, cards_skip, privacy_skip, bleep_skip, bleep_words, trans_edits } = await api.captions(j.id)
  set({ extras: { cards_titles: cards_titles || {}, cards_skip: cards_skip || [], privacy_skip: privacy_skip || [], bleep_skip: bleep_skip || [], bleep_words: bleep_words || [], trans_edits: trans_edits || {} }, cards: [], privacy: null, bleep: null, trans: null })
  void refreshPrivacy()
  refreshBleep()
  refreshTrans()
  const keep = currentKeep(j)
  // 엔진이 분석 때 잘라낸 문장(반복·추임새·잡담)도 회색으로 보여 준다 — 체크 한 번이면 글자 그대로 돌아온다
  const live = sentencesFromCaptions(captions, keep)
  const dropped: Sentence[] = (j.cut?.dropped || []).map((d, i) => {
    const s = sentencesFromCaptions([d], [[0, j.cut!.total]])[0]
    const restored = live.find((l) => Math.abs(l.srcStart - s.srcStart) < 0.05)
    // 이미 살려 둔 문장이면 자막 쪽을 그대로 쓰되 '엔진이 잘랐던 것'이라는 표시만 남긴다 (다시 끄면 회색으로)
    return restored ? { ...restored, reason: d.reason } : { ...s, id: `d${i}_${Math.round(d.start * 1000)}`, off: true, reason: d.reason }
  })
  const fresh = [...live.filter((l) => !dropped.some((d) => d.id === l.id)), ...dropped]
  // 지난번에 끈 문장: 아직 서버 영상에 남아 있으면 '끔' 표시만 되살리고, 이미 잘렸으면 회색 문장으로 되돌려 넣는다
  const off = loadOff(j.out_dir)
  const same = (a: Sentence, b: Sentence) => Math.abs(a.srcStart - b.srcStart) < 0.05
  const merged = [
    ...fresh.map((f) => (off.some((o) => same(o, f)) ? { ...f, off: true } : f)),
    ...off.filter((o) => !fresh.some((f) => same(f, o))).map((o) => ({ ...o, off: true })),
  ].sort((a, b) => a.srcStart - b.srcStart)
  const dirty = merged.some((s) => s.off && keep.some(([a, b]) => s.srcStart >= a - 0.05 && s.srcEnd <= b + 0.05))
  set({ job: j, sentences: merged, screen: 'room', cur: merged[0]?.id || null, time: 0, dirty })
}

export function select(id: string | null) { set({ cur: id }) }
export function setTime(t: number) { set({ time: t }) }
export function setPlaying(p: boolean) { set({ playing: p }) }
export function go(screen: Screen) { set({ screen }) }

export function updateSentence(id: string, patch: Partial<Sentence>) {
  set((s) => ({ sentences: s.sentences.map((x) => (x.id === id ? { ...x, ...patch } : x)) }))
}

/** 문장 체크 끄기/켜기. 끄면 바로 미리보기에서 건너뛰고, 서버 컷은 내보내기 전에 맞춘다. */
export async function toggleSentence(id: string) {
  const s = state.sentences.find((x) => x.id === id)
  const j = state.job
  if (!s || !j) return
  const nextOff = !s.off
  updateSentence(id, { off: nextOff })
  saveOff(j.out_dir, state.sentences)
  set({ dirty: true })
  // 이미 서버 영상에서 잘려 있던 문장을 다시 켜면 바로 되살려야 들을 수 있다
  const inClean = currentKeep(j).some(([a, b]) => s.srcStart >= a - 0.05 && s.srcEnd <= b + 0.05)
  if (!nextOff && !inClean) await syncCut()
}

/** 끈 문장을 서버 컷에 반영 (영상 다시 자르기). */
export async function syncCut(): Promise<boolean> {
  const j = state.job
  if (!j || !j.cut) return true
  if (!state.dirty) return true
  set({ syncing: true })
  try {
    const off: Seg[] = state.sentences.filter((s) => s.off && !s.reason).map((s) => [s.srcStart, s.srcEnd])
    const on: Seg[] = state.sentences.filter((s) => !s.off && s.reason).map((s) => [s.srcStart, s.srcEnd])
    const res = await api.sentences(j.id, off, on)
    const fresh = await api.job(j.id)
    set({ job: { ...fresh, cut: res.cut, clean_video: res.clean_video }, dirty: false })
    return true
  } catch (e) {
    toast((e as Error).message)
    return false
  } finally {
    set({ syncing: false })
  }
}

/** 사운드 계획 갱신 — 문장(켬/끔·효과음 선택)·자동 효과음 설정이 바뀔 때. 살짝 모아서 요청. */
let soundTimer: number | undefined
export function refreshSound() {
  window.clearTimeout(soundTimer)
  soundTimer = window.setTimeout(async () => {
    const j = state.job
    if (!j) { set({ sound: null }); return }
    const keep = currentKeep(j)
    const caps = captionsFromSentences(state.sentences, keep)
    const total = keep.reduce((a, [x, y]) => a + (y - x), 0)
    try { set({ sound: await api.soundPlan(caps, total, state.style.auto_sfx) }) } catch { /* 다음 변경 때 */ }
  }, 150)
}
let brollTimer = 0
/** B롤 자리 다시 계산 — 문장·컷·B롤 설정이 바뀔 때 (완성본과 같은 규칙) */
export function refreshBroll() {
  window.clearTimeout(brollTimer)
  brollTimer = window.setTimeout(async () => {
    const j = state.job
    const st = state.style
    if (!j || !st.broll_on || !st.broll_dir) { set({ broll: [] }); return }
    const keep = currentKeep(j)
    const caps = captionsFromSentences(state.sentences, keep)
    const total = keep.reduce((a, [x, y]) => a + (y - x), 0)
    try {
      const r = await api.brollPlan(caps, total, { broll_on: true, broll_dir: st.broll_dir, broll_density: st.broll_density, broll_skip: st.broll_skip })
      set({ broll: r.cues })
    } catch { /* 다음 변경 때 */ }
  }, 200)
}
let cardsTimer = 0
/** 숫자·챕터 카드 자리 다시 계산 — 문장·컷·카드 설정·제목이 바뀔 때 (완성본과 같은 규칙) */
export function refreshCards() {
  window.clearTimeout(cardsTimer)
  cardsTimer = window.setTimeout(async () => {
    const j = state.job
    const st = state.style
    if (!j || (!st.cards_numbers && !st.cards_chapters)) { set({ cards: [] }); return }
    const keep = currentKeep(j)
    const caps = captionsFromSentences(state.sentences, keep)
    const total = keep.reduce((a, [x, y]) => a + (y - x), 0)
    try {
      const r = await api.cardsPlan(caps, total, { cards_numbers: st.cards_numbers, cards_chapters: st.cards_chapters, channel: st.channel }, state.extras.cards_titles, state.extras.cards_skip)
      set({ cards: r.cards })
    } catch { /* 다음 변경 때 */ }
  }, 200)
}
let extrasTimer = 0
function setExtras(patch: Partial<JobExtras>) {
  set((s) => ({ extras: { ...s.extras, ...patch } }))
  const j = state.job
  if (!j) return
  window.clearTimeout(extrasTimer)
  extrasTimer = window.setTimeout(() => { void api.extras(j.id, state.extras).catch(() => {}) }, 400)
}
/** 카드 한 장 빼기/되돌리기 — id 만 기록 (되돌릴 수 있음) */
export function toggleCard(id: string) {
  const skip = state.extras.cards_skip.includes(id) ? state.extras.cards_skip.filter((x) => x !== id) : [...state.extras.cards_skip, id]
  setExtras({ cards_skip: skip })
  refreshCards()
}
export function restoreCards() { setExtras({ cards_skip: [] }); refreshCards() }
/** 챕터 제목 고치기 (빈 값이면 자동 제목으로) */
export function setChapterTitle(id: string, title: string) {
  const titles = { ...state.extras.cards_titles }
  if (title.trim()) titles[id] = title.slice(0, 20); else delete titles[id]
  setExtras({ cards_titles: titles })
  refreshCards()
}
let privacyTimer = 0
/** 가리기 스캔 상태·트랙 목록 — 스캔 중이면 1초마다 */
export async function refreshPrivacy() {
  window.clearTimeout(privacyTimer)
  const j = state.job
  if (!j) { set({ privacy: null }); return }
  const st = state.style
  try {
    const p = await api.privacyGet(j.id, st.privacy_faces, st.privacy_plates, st.privacy_keep_main)
    if (state.job?.id !== j.id) return
    set({ privacy: p })
    if (p.state === 'running') privacyTimer = window.setTimeout(() => void refreshPrivacy(), 1000)
  } catch { /* 엔진이 잠깐 없음 */ }
}
/** 얼굴·번호판 찾기 시작 — 둘 다 찾아 두면 켜고 끌 때 다시 안 찾아도 된다 */
export async function startPrivacyScan() {
  const j = state.job
  if (!j) return
  try {
    const p = await api.privacyScan(j.id, true, true)
    set({ privacy: p })
    privacyTimer = window.setTimeout(() => void refreshPrivacy(), 1000)
  } catch (e) { toast((e as Error).message) }
}
/** 이 사람(번호판)은 가림/안 가림 */
export function togglePrivacyTrack(id: string) {
  const skip = state.extras.privacy_skip.includes(id) ? state.extras.privacy_skip.filter((x) => x !== id) : [...state.extras.privacy_skip, id]
  setExtras({ privacy_skip: skip })
  void refreshPrivacy()
}
let bleepTimer = 0
/** 비속어 삐 자리 — 자막·설정이 바뀌면 서버가 완성본과 같은 규칙으로 다시 찾는다 */
export function refreshBleep() {
  window.clearTimeout(bleepTimer)
  bleepTimer = window.setTimeout(async () => {
    const j = state.job
    const st = state.style
    if (!j || !st.bleep_on) { set({ bleep: null }); return }
    const caps = captionsFromSentences(state.sentences, currentKeep(j))
    try {
      const r = await api.bleepPlan(caps, { bleep_level: st.bleep_level }, state.extras.bleep_skip, state.extras.bleep_words)
      set({ bleep: r })
    } catch { /* 다음 변경 때 */ }
  }, 200)
}
/** 이 자리는 그냥 두기 / 다시 가리기 */
export function toggleBleepHit(id: string) {
  const skip = state.extras.bleep_skip.includes(id) ? state.extras.bleep_skip.filter((x) => x !== id) : [...state.extras.bleep_skip, id]
  setExtras({ bleep_skip: skip })
  refreshBleep()
}
export function restoreBleep() { setExtras({ bleep_skip: [] }); refreshBleep() }
/** 가릴 말 직접 추가/빼기 (이 영상에만) */
export function setBleepWords(words: string[]) { setExtras({ bleep_words: words }); refreshBleep() }
let transTimer = 0
let transPoll = 0
/** 지금 자막에 맞는 번역(캐시)과 번역 상태 — 번역 중이면 1.5초마다 */
export function refreshTrans() {
  window.clearTimeout(transTimer)
  transTimer = window.setTimeout(async () => {
    window.clearTimeout(transPoll)
    const j = state.job
    const st = state.style
    if (!j || !st.translate_langs.length) { set({ trans: null }); return }
    const caps = captionsFromSentences(state.sentences, currentKeep(j))
    try {
      const r = await api.translateLines(j.id, caps, st.translate_langs)
      if (state.job?.id !== j.id) return
      set({ trans: r })
      const missing = st.translate_langs.some((l) => (r.lines[l] || []).some((x, i) => !x && caps[i]?.text.trim()))
      if (r.state === 'running' || r.download.state === 'running') transPoll = window.setTimeout(() => refreshTrans(), 1500)
      else if (missing && r.state !== 'error') void startTranslate()
    } catch { /* 엔진이 잠깐 없음 */ }
  }, 250)
}
/** 번역 시작 — 캐시에 없는 줄만 (첫 사용 땐 모델 467MB 내려받기) */
export async function startTranslate() {
  const j = state.job
  if (!j || !state.style.translate_langs.length) return
  try {
    const r = await api.translateStart(j.id, state.style.translate_langs)
    if (!r.ok && r.error) toast(r.error)
    transPoll = window.setTimeout(() => refreshTrans(), 1500)
  } catch (e) { toast((e as Error).message) }
}
/** 번역 한 줄 고치기 (빈 값 = 자동 번역으로) */
export async function setTransEdit(lang: string, src: string, text: string) {
  const j = state.job
  if (!j) return
  try { await api.translateEdit(j.id, lang, src, text) } catch { /* 다음에 */ }
  refreshTrans()
}
/** B롤 폴더 읽기 (키워드 = 하위 폴더 이름) */
export async function scanBroll(dir: string) {
  if (!dir) { set({ brollLib: null }); return }
  try { set({ brollLib: await api.brollScan(dir) }) } catch { set({ brollLib: null }) }
}
/** B롤 한 자리 끄기/켜기 — 되돌릴 수 있게 id 만 기록 */
export function toggleBrollCue(id: string) {
  const skip = state.style.broll_skip.includes(id) ? state.style.broll_skip.filter((x) => x !== id) : [...state.style.broll_skip, id]
  setStyle({ broll_skip: skip })
}
export async function loadBgmTracks() {
  try { set({ bgmTracks: (await api.bgmLibrary()).files }) } catch { set({ bgmTracks: [] }) }
  await loadBrands()
}
export async function loadBrands() {
  try { set({ channels: (await api.brands()).brands }) } catch { set({ channels: [] }) }
}

export function setStyle(patch: Partial<StyleSettings>) {
  set((s) => ({ style: { ...s.style, ...patch } }))
  void api.settings({ ...state.style }).catch(() => {})
  if ('broll_on' in patch || 'broll_dir' in patch || 'broll_density' in patch || 'broll_skip' in patch) refreshBroll()
  if ('cards_numbers' in patch || 'cards_chapters' in patch || 'channel' in patch) refreshCards()
  if ('privacy_faces' in patch || 'privacy_plates' in patch || 'privacy_keep_main' in patch) void refreshPrivacy()
  if ('bleep_on' in patch || 'bleep_level' in patch) refreshBleep()
  if ('translate_langs' in patch || 'translate_bilingual' in patch) refreshTrans()
}
export function setAnalyze(patch: Partial<AnalyzeOptions>) {
  set((s) => ({ analyze: { ...s.analyze, ...patch } }))
  void api.settings({ ...state.analyze }).catch(() => {})
}

/** 내보내기: 컷 맞추기 → 자막 저장 → 렌더 */
export async function startRender() {
  const j = state.job
  if (!j) return
  if (!(await syncCut())) return
  const job = state.job!
  const caps = captionsFromSentences(state.sentences, currentKeep(job))
  try {
    const st = state.style
    const r = await api.render(job.id, {
      ...st, auto_emph: false,
      bgm: !!st.bgm_choice, bgm_choice: st.bgm_choice,
      shorts: st.shorts, shorts_subs: st.shorts_subs,
    }, caps)
    set({ job: r, screen: 'export' })
    follow(r.id)
  } catch (e) { toast((e as Error).message) }
}

// ── 일괄 편집 ──
let batchTimer = 0
export async function queueBatch(paths: string[]) {
  try {
    const r = await api.batchExpand(paths)
    if (!r.files.length) { toast('영상 파일이 없어요 (mp4·mov·mkv·avi·webm)'); return }
    set((s) => {
      const have = new Set(s.queue.map((q) => q.src.toLowerCase()))
      return { queue: [...s.queue, ...r.files.filter((f) => !have.has(f.src.toLowerCase()))], screen: 'batch' }
    })
    void refreshBatch()
  } catch (e) { toast((e as Error).message) }
}
export function dequeue(src: string) { set((s) => ({ queue: s.queue.filter((q) => q.src !== src) })) }
export function clearQueue() { set({ queue: [] }) }
export async function refreshBatch() {
  try { set({ batch: await api.batch() }) } catch { /* 엔진이 잠깐 안 보임 */ }
}
/** 2초마다 상태 — 일괄 화면에 있거나 일괄 편집이 돌고 있는 동안만 */
export function watchBatch() {
  if (batchTimer) return
  batchTimer = window.setInterval(() => {
    const b = state.batch
    if (state.screen === 'batch' || (b && (b.state === 'running' || b.state === 'cancelling'))) void refreshBatch()
  }, 2000)
}
export async function startBatch(notify: boolean) {
  const paths = state.queue.map((q) => q.src)
  if (!paths.length) return
  const { analyze, style } = state
  try {
    const b = await api.batchStart(paths, { ...analyze, ...style, bgm: !!style.bgm_choice }, notify)
    set({ batch: b, queue: [] })
  } catch (e) { toast((e as Error).message) }
}
export async function resendBatch() { try { set({ batch: await api.batchResend() }); toast('카카오톡으로 보고를 다시 보냈어요') } catch (e) { toast((e as Error).message) } }
export async function cancelBatch() { try { set({ batch: await api.batchCancel() }) } catch (e) { toast((e as Error).message) } }
export async function clearBatch() { try { set({ batch: await api.batchClear() }) } catch (e) { toast((e as Error).message) } }

export function reset() {
  unfollow?.(); unfollow = null
  set({ screen: 'home', job: null, sentences: [], cur: null, time: 0, playing: false, dirty: false, cards: [], extras: EMPTY_EXTRAS, privacy: null, bleep: null, trans: null })
  void api.projects().then((projects) => set((s) => (s.init ? { init: { ...s.init, projects } } : {}))).catch(() => {})
}

// 개발 모드에서만: 브라우저 콘솔에서 상태 들여다보기
if (import.meta.env.DEV) (window as unknown as { __edge: unknown }).__edge = { getState }
