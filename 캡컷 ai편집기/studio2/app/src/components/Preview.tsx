import JASSUB from 'jassub'
// 워커는 abslink 등 의존성을 쓰므로 Vite 가 번들한 URL 을 넘기고(?worker&url), 워커가 런타임에 import() 하는
// emscripten 글루·WASM 은 ?url 자산으로 넘긴다 — 개발(dev 서버)·배포(Tauri 번들) 모두 같은 경로 규칙.
import jassubWorkerUrl from 'jassub/dist/worker/worker.js?worker&url'
import wasmWorkerUrl from 'jassub/dist/wasm/jassub-worker.js?url'
import wasmUrl from 'jassub/dist/wasm/jassub-worker.wasm?url'
import modernWasmWorkerUrl from 'jassub/dist/wasm/jassub-worker-modern.js?url'
import modernWasmUrl from 'jassub/dist/wasm/jassub-worker-modern.wasm?url'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { baseRect, canvasSize, imageState, zoomMatrix, zoomState } from '../fx'
import { addImageFile, currentKeep, editItems, getState, loadFaces, lookOn, pickItem, redo, removeItem, select, setFaces, setPlaying, setSrcDims, setStyle, setTime, undo, updateItem, useStore } from '../store'
import { LookGL, liveFaces } from '../look'
import { captionsFromSentences, editDuration, fmt, toEdit } from '../timemap'
import type { FxItem, Sentence } from '../types'
import Icon from '../ui/Icon'

/** 미리보기 = 결과물. 자막은 내보내기와 같은 엔진(styles.build_ass → ASS)을 같은 libass 가 그린다 (WASM, JASSUB). */
export default function Preview() {
  const job = useStore((s) => s.job)
  const sents = useStore((s) => s.sentences)
  const cur = useStore((s) => s.cur)
  const time = useStore((s) => s.time)
  const playing = useStore((s) => s.playing)
  const style = useStore((s) => s.style)
  const init = useStore((s) => s.init)
  const sound = useStore((s) => s.sound)
  const vref = useRef<HTMLVideoElement>(null)
  const [dims, setDims] = useState({ w: 0, h: 0 })
  const keep = useMemo(() => currentKeep(job), [job])
  const total = editDuration(keep)
  const items = useStore((s) => s.extras.items)
  const look = useStore((s) => s.extras.look)
  const canvas = useStore((s) => s.extras.canvas)
  const scan = useStore((s) => s.faceScan)
  const view = useStore((s) => s.view)
  const sel = useStore((s) => s.sel)
  const tab = useStore((s) => s.tab)
  const [cw, ch] = canvasSize(canvas, dims.w || 1920, dims.h || 1080)
  const [bk, bx, by] = baseRect(canvas, dims.w || 1920, dims.h || 1080, cw, ch)
  const list = useMemo(() => editItems(items, keep), [items, keep])
  const zooms = useMemo(() => [...list.filter((i) => i.kind === 'zoom'), ...(sound?.zooms || [])], [list, sound])
  const images = list.filter((i) => i.kind === 'image')
  const rate = canvas.speed || 1
  useEffect(() => { const v = vref.current; if (v) { v.playbackRate = rate; v.preservesPitch = true } }, [rate, playing])

  // 화면 틀(완성본 비율)을 빈 공간에 맞춘다
  const stage = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const [room, setRoom] = useState({ w: 0, h: 0 })
  useLayoutEffect(() => {
    const el = stage.current
    if (!el) return
    const ro = new ResizeObserver(() => setRoom({ w: el.clientWidth - 36, h: el.clientHeight - 36 }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const fk = Math.max(0, Math.min(room.w / cw, room.h / ch))
  const fw = Math.round(cw * fk), fh = Math.round(ch * fk)

  // 편집본 시간 기준 문장 구간 (미리보기 건너뛰기·현재 문장 표시용)
  const ranges = useMemo(() => sents.map((s) => {
    const a = toEdit(s.srcStart + 0.01, keep); const b = toEdit(s.srcEnd - 0.01, keep)
    return a !== null && b !== null ? { s, a, b: Math.max(b, a + 0.2) } : null
  }).filter((x): x is { s: Sentence; a: number; b: number } => !!x), [sents, keep])

  // 선택한 문장으로 이동(스토어 time 이 밖에서 바뀌면 영상도 따라간다)
  const lastSeek = useRef(-1)
  useEffect(() => {
    const v = vref.current
    if (!v) return
    if (Math.abs(v.currentTime - time) > 0.35 && time !== lastSeek.current) { v.currentTime = time; lastSeek.current = time }
  }, [time])

  useEffect(() => {
    const v = vref.current
    if (!v) return
    if (playing) void v.play().catch(() => setPlaying(false))
    else v.pause()
  }, [playing])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (el?.tagName === 'TEXTAREA' || el?.tagName === 'SELECT' || (el?.tagName === 'INPUT' && (el as HTMLInputElement).type !== 'range')) return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); redo(); return }
      if (el?.tagName === 'INPUT' && e.key.startsWith('Arrow')) return
      const st = getState()
      const it = st.sel ? st.extras.items.find((x) => x.id === st.sel) : null
      if (it && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); removeItem(it.id); return }
      if (it && it.kind !== 'sfx' && e.key.startsWith('Arrow')) {
        e.preventDefault()
        const d = e.shiftKey ? 2 : 0.5
        const lim = (n: number) => Math.min(100, Math.max(0, n))
        updateItem(it.id, { x: lim(it.x + (e.key === 'ArrowRight' ? d : e.key === 'ArrowLeft' ? -d : 0)), y: lim(it.y + (e.key === 'ArrowUp' ? d : e.key === 'ArrowDown' ? -d : 0)) })
        return
      }
      if (e.code === 'Space') { e.preventDefault(); setPlaying(!getState().playing) }
      if (e.key === 'ArrowLeft') seekBy(-3)
      if (e.key === 'ArrowRight') seekBy(3)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  const seekBy = (d: number) => { const v = vref.current; if (v) { v.currentTime = Math.max(0, v.currentTime + d); setTime(v.currentTime) } }

  // ── libass(WASM) 렌더러: 영상 위 캔버스. 글꼴은 엔진과 같은 assets/fonts 를 API 로 받아 쓴다.
  const subs = useRef<JASSUB | null>(null)
  const [subsReady, setSubsReady] = useState(false)
  useEffect(() => {
    const v = vref.current
    if (!v || !init) return
    const fonts = init.fonts.map((f) => api.fontUrl(f.file))
    const available: Record<string, string> = {}
    for (const f of init.fonts) available[f.file.replace(/\.(otf|ttf|woff2?)$/i, '').replace(/-/g, ' ').toLowerCase()] = api.fontUrl(f.file)
    // 캔버스는 '화면 틀' 크기 = 완성본 크기. 원본과 비율이 달라도 자막이 완성본과 같은 자리에 온다.
    const cvs = document.createElement('canvas')
    cvs.className = 'subs'
    frame.current?.appendChild(cvs)
    const inst = new JASSUB({
      canvas: cvs,
      subContent: '[Script Info]\nScriptType: v4.00+\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n',
      workerUrl: jassubWorkerUrl, wasmUrl, modernWasmUrl, wasmWorkerUrl, modernWasmWorkerUrl,
      fonts, availableFonts: available, defaultFont: 'pretendard',
      prescaleFactor: 1, maxRenderHeight: 1920,
    })
    subs.current = inst
    if (import.meta.env.DEV) (window as unknown as { __subs?: JASSUB }).__subs = inst
    void inst.ready.then(() => setSubsReady(true)).catch((e: unknown) => { console.warn('[subs] libass 초기화 실패', e); setSubsReady(false) })
    return () => { subs.current = null; setSubsReady(false); void inst.destroy() }
  }, [init])

  // 자막 문서: 문장·강조·스타일·크기·움직임이 바뀌면 엔진에서 ASS 를 새로 받아 바로 반영 (살짝 모아서)
  const cards = useStore((s) => s.cards)
  const channels = useStore((s) => s.channels)
  const brand = channels.find((c) => c.key === style.channel)
  const accent = brand?.accent || '#F28C28'
  const bleep = useStore((s) => s.bleep)
  const trans = useStore((s) => s.trans)
  const outDims = useRef({ w: cw, h: ch })
  outDims.current = { w: cw, h: ch }
  // 자막은 한 번에 하나만 그린다: 그리는 중에 온 요청은 마지막 것만 남긴다 (쌓이면 화면이 점점 밀린다)
  const drawing = useRef<{ busy: boolean; next: [number, boolean] | null; last: number }>({ busy: false, next: null, last: -1 })
  const drawSubs = (t: number, force = false) => {
    const d = drawing.current, i = subs.current
    if (!i?.renderer || (!force && Math.abs(t - d.last) < 0.001)) return
    if (d.busy) { d.next = [t, force || !!d.next?.[1]]; return }
    d.busy = true; d.last = t
    void i.manualRender({ mediaTime: t, width: outDims.current.w, height: outDims.current.h } as VideoFrameCallbackMetadata, force).catch(() => {}).finally(() => {
      d.busy = false
      const n = d.next; d.next = null
      if (n) drawSubs(n[0], n[1])
    })
  }
  const assKey = useMemo(() => {
    const raw = captionsFromSentences(sents, keep)
    // 미리보기 = 결과물: 비속어는 가린 글자로, 이중 자막은 번역 줄을 같이
    const caps = bleep && bleep.masked.length === raw.length ? raw.map((c, i) => ({ ...c, text: bleep.masked[i] })) : raw
    const bl = style.translate_bilingual
    const lines = bl && trans?.lines[bl] && trans.lines[bl].length === raw.length ? trans.lines[bl] : null
    const tr = lines ? { lang: bl, lines: raw.map((c, i) => ({ start: c.start, end: c.end, text: lines[i] || '' })).filter((x) => x.text) } : null
    return JSON.stringify({
      caps, style: style.style, pos: style.pos, align: style.align,
      scale: style.scale, offset: style.offset, anim: style.anim, w: cw, h: ch, cards, accent, trans: tr, items: list.filter((i) => i.kind === 'text'),
    })
  }, [sents, keep, style, cw, ch, cards, accent, bleep, trans, list])
  useEffect(() => {
    if (!subsReady || !dims.w) return
    const inst = subs.current
    if (!inst) return
    const t = setTimeout(async () => {
      try {
        const body = JSON.parse(assKey)
        const text = await api.ass({
          captions: body.caps, style: body.style, pos: body.pos, align: body.align, scale: body.scale,
          offset: body.offset, anim: body.anim, width: body.w, height: body.h, cards: body.cards, accent: body.accent, trans: body.trans, items: body.items,
        })
        if (subs.current !== inst) return
        await inst.renderer.setTrack(text)
        drawSubs(vref.current?.currentTime || 0, true)
      } catch { /* 서버가 잠깐 없으면 다음 변경 때 다시 */ }
    }, 120)
    return () => clearTimeout(t)
  }, [assKey, subsReady, dims.w])

  // ── 사운드 미리듣기 = 완성본과 같은 계획(store.sound). 효과음은 Web Audio 로 정확한 시각에 예약,
  //    배경음악은 더킹 곡선(말할 때 -18 / 쉴 때 -8 dB)을 게인 노드에 실시간 반영한다.
  const actx = useRef<AudioContext | null>(null)
  const bufs = useRef<Map<string, { buf: AudioBuffer; peak: number }>>(new Map())
  const live = useRef<AudioBufferSourceNode[]>([])
  const bgmEl = useRef<HTMLAudioElement | null>(null)
  const bgmGain = useRef<GainNode | null>(null)
  const ctx = () => (actx.current ||= new AudioContext())
  const stopSfx = () => { live.current.forEach((n) => { try { n.stop() } catch { /* 이미 끝남 */ } }); live.current = [] }
  const loadSfx = async (name: string) => {
    const have = bufs.current.get(name)
    if (have) return have
    const ab = await (await fetch(api.sfxUrl(name))).arrayBuffer()
    const buf = await ctx().decodeAudioData(ab)
    let peak = 0
    for (let c = 0; c < buf.numberOfChannels; c++) { const d = buf.getChannelData(c); for (let i = 0; i < d.length; i += 8) peak = Math.max(peak, Math.abs(d[i])) }
    const rec = { buf, peak: peak || 1 }
    bufs.current.set(name, rec)
    return rec
  }
  // 재생 시작·탐색 때: 현재 위치 뒤의 효과음을 예약 (피크 -14dBFS + 세기 보정 → 엔진과 같은 레벨)
  const scheduleSfx = async () => {
    const v = vref.current
    stopSfx()
    if (!v || v.paused || !sound?.cues.length) return
    const c = ctx(); if (c.state === 'suspended') await c.resume()
    const t0 = v.currentTime, base = c.currentTime
    const target = Math.pow(10, (-14 + style.sfx_level) / 20)
    for (const cue of sound.cues) {
      if (cue.at < t0 - 0.05) continue
      const rec = await loadSfx(cue.name).catch(() => null)
      if (!rec || vref.current?.paused) continue
      const src = c.createBufferSource(); src.buffer = rec.buf
      const g = c.createGain(); g.gain.value = (target / rec.peak) * Math.pow(10, (cue.db || 0) / 20)
      src.connect(g).connect(c.destination)
      src.start(base + Math.max(0, cue.at - t0) / rate)
      live.current.push(src)
    }
  }
  useEffect(() => { void scheduleSfx(); return stopSfx }, [playing, sound, style.sfx_level, rate])  // eslint-disable-line react-hooks/exhaustive-deps

  // 배경음악: 선택한 곡을 반복 재생하고 게인을 더킹 곡선에 맞춘다. (엔진은 곡을 -16 LUFS 로 맞추고 곱한다 — 미리듣기는 근사)
  useEffect(() => {
    const url = style.bgm_choice ? api.bgmUrl(style.bgm_choice) : ''
    bgmEl.current?.pause(); bgmEl.current = null
    if (!url) return
    const el = new Audio(); el.crossOrigin = 'anonymous'; el.loop = true; el.src = url; el.preload = 'auto'
    const c = ctx(); const g = c.createGain(); g.gain.value = 0
    c.createMediaElementSource(el).connect(g).connect(c.destination)
    bgmEl.current = el; bgmGain.current = g
    return () => { el.pause(); el.src = '' }
  }, [style.bgm_choice])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = bgmEl.current, v = vref.current
    if (!el || !v) return
    if (playing) { if (el.duration) el.currentTime = v.currentTime % el.duration; void ctx().resume(); void el.play().catch(() => {}) } else el.pause()
  }, [playing, style.bgm_choice])
  const duckAt = (t: number) => {
    const d = sound?.duck; if (!d?.length) return -8
    const i = Math.min(d.length - 1, Math.max(0, Math.round(t / 0.1)))
    return d[i][1]
  }
  const applyDuck = (t: number) => {
    const g = bgmGain.current; if (!g) return
    const db = duckAt(t) + style.bgm_level - 3
    g.gain.setTargetAtTime(Math.pow(10, db / 20), ctx().currentTime, 0.1)
  }

  const onTime = () => {
    const v = vref.current
    if (!v) return
    const t = v.currentTime
    applyDuck(t)
    // 끈 문장은 건너뛴다 (되돌리기 가능: 체크를 켜면 그대로 돌아온다)
    const hit = ranges.find((r) => r.s.off && t >= r.a && t < r.b - 0.05)
    if (hit) { v.currentTime = hit.b; return }
    setTime(t)
    const now = ranges.find((r) => !r.s.off && t >= r.a - 0.1 && t < r.b)
    if (now && now.s.id !== cur && !v.paused) select(now.s.id)
  }

  const box = { left: bx * fk, top: by * fk, width: (dims.w || cw) * bk * fk, height: (dims.h || ch) * bk * fk }

  // ── 실시간 보정: 재생 중에도 영상 위에 바로 그린다 (look.ts — 엔진 beauty.py 와 같은 식)
  const active = lookOn(look)
  const faceOn = ['smooth', 'white', 'tone', 'eyes', 'sparkle', 'face', 'spot'].some((k) => !!look[k as keyof typeof look])
  const [compare, setCompare] = useState(false)
  const lookCv = useRef<HTMLCanvasElement>(null)
  const gl = useRef<LookGL | null>(null)
  const [noGl, setNoGl] = useState(false)
  useEffect(() => { if (faceOn && !scan) void loadFaces() }, [faceOn, scan, job?.id])
  useEffect(() => () => { gl.current?.dispose(); gl.current = null }, [])
  const glKey = useRef('')
  const drawLook = (v: HTMLVideoElement): boolean => {
    const c = lookCv.current
    if (!c || !active || compare || noGl || v.readyState < 2 || !v.videoWidth) return false
    const r = Math.min(1, (box.width * (window.devicePixelRatio || 1)) / v.videoWidth)
    const w = Math.max(16, Math.round(v.videoWidth * r)), h = Math.max(16, Math.round(v.videoHeight * r))
    const key = `${v.currentTime}|${v.currentSrc}|${w}x${h}|${JSON.stringify(look)}|${scan?.upto}`
    if (key === glKey.current && !v.seeking) return true
    try {
      if (gl.current?.lost) { gl.current = null; setNoGl(true); return false }
      gl.current ||= new LookGL(c)
      const live = faceOn && scan ? liveFaces(scan.tracks, v.currentTime) : []
      gl.current.draw(v, v.videoWidth, v.videoHeight, look, live, w, h)
      glKey.current = key
      const n = !faceOn || !scan || v.currentTime > scan.upto ? null : live.length
      if (getState().faces !== n) setFaces(n)
      return true
    } catch (e) { console.warn('[look]', e); setNoGl(true); return false }
  }
  // 그래픽 가속을 못 쓰는 PC: 멈춘 화면만 엔진이 만든 사진으로 보여 준다
  const [still, setStill] = useState<{ url: string; key: string } | null>(null)
  const stillKey = `${JSON.stringify(look)}@${time.toFixed(2)}`
  useEffect(() => {
    if (!noGl || !job || playing || !active) { setStill(null); return }
    let dead = false
    const t = window.setTimeout(async () => {
      try {
        const r = await api.lookStill(job.id, vref.current?.currentTime ?? time, look)
        if (dead) { URL.revokeObjectURL(r.url); return }
        setStill((o) => { if (o) URL.revokeObjectURL(o.url); return { url: r.url, key: stillKey } })
      } catch { /* 다음 변경 때 */ }
    }, 180)
    return () => { dead = true; window.clearTimeout(t) }
  }, [stillKey, playing, job?.id, noGl])  // eslint-disable-line react-hooks/exhaustive-deps
  const showStill = !!still && !playing && !compare && still.key.split('@').pop() === time.toFixed(2)

  // ── 매 프레임: 줌·사진·번쩍·흑백·집중선·흐린 배경을 fx.ts(엔진과 같은 수식)로 그린다
  const under = useRef<HTMLDivElement>(null)
  const mover = useRef<HTMLDivElement>(null)
  const bg = useRef<HTMLCanvasElement>(null)
  const flash = useRef<HTMLDivElement>(null)
  const linesEl = useRef<HTMLImageElement>(null)
  const pics = useRef<Map<string, HTMLElement>>(new Map())
  const paint = () => {
    const v = vref.current
    if (!v) return
    const t = v.currentTime
    const st = zoomState(zooms as Parameters<typeof zoomState>[0], t)
    const [z, tx, ty] = st ? zoomMatrix(st, fw, fh) : [1, 0, 0]
    if (mover.current) mover.current.style.transform = `translate(${tx}px, ${ty}px) scale(${z})`
    if (under.current) under.current.style.filter = st && st.mono > 0 ? `grayscale(${st.mono})` : ''
    if (flash.current) flash.current.style.opacity = String(st?.flash || 0)
    if (linesEl.current) {
      linesEl.current.style.opacity = String((st?.lines || 0) * 0.86)
      if (st?.lines) { const u = api.linesUrl(Math.floor(t * 12) % 3, cw / 2, ch / 2); if (!linesEl.current.src.endsWith(u)) linesEl.current.src = u }
    }
    for (const it of images) {
      const el = pics.current.get(it.id)
      if (!el) continue
      const s = imageState(it as Parameters<typeof imageState>[0], t)
      el.style.opacity = String(s ? s.a : 0)
      el.style.pointerEvents = s ? 'auto' : 'none'
      if (s) el.style.transform = `translate(-50%, -50%) translate(${s.ox * fw}px, ${s.oy * fh}px) scale(${s.s})`
    }
    const looked = drawLook(v)
    if (lookCv.current) lookCv.current.style.visibility = looked ? 'visible' : 'hidden'
    const c = bg.current
    if (c && v.videoWidth) {
      const W = c.width = Math.max(8, cw >> 4), H = c.height = Math.max(8, ch >> 4)
      const k = Math.max(W / v.videoWidth, H / v.videoHeight)
      c.getContext('2d')?.drawImage(looked && gl.current ? gl.current.canvas : v, (W - v.videoWidth * k) / 2, (H - v.videoHeight * k) / 2, v.videoWidth * k, v.videoHeight * k)
    }
    drawSubs(t)
  }
  const paintRef = useRef(paint)
  paintRef.current = paint
  useEffect(() => { paintRef.current() })
  useEffect(() => {
    if (!playing) return
    let id = 0
    const loop = () => { paintRef.current(); id = requestAnimationFrame(loop) }
    id = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(id)
  }, [playing])
  useEffect(() => { if (zooms.some((x) => x.type === 'lines')) for (let i = 0; i < 3; i++) new Image().src = api.linesUrl(i, cw / 2, ch / 2) }, [zooms, cw, ch])

  // ── 화면에서 끌어 옮기기
  const dragItem = (e: React.PointerEvent, it: FxItem) => {
    if (e.button !== 0) return
    e.stopPropagation(); e.preventDefault()
    setPlaying(false); pickItem(it.id)
    const x0 = e.clientX, y0 = e.clientY
    const move = (ev: PointerEvent) => {
      const snap = (n: number) => { const q = Math.min(100, Math.max(0, n)); return Math.abs(q - 50) < 1 ? 50 : Math.round(q * 10) / 10 }
      updateItem(it.id, { x: snap(it.x + ((ev.clientX - x0) / fw) * 100), y: snap(it.y - ((ev.clientY - y0) / fh) * 100) })
    }
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up) }
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up)
  }
  const styleInfo = init?.styles.find((x) => x.key === style.style)
  const subBase = style.pos === 'bottom' ? (ch > cw ? styleInfo?.pos_v ?? 0.13 : styleInfo?.pos ?? 0.08) * 100 : style.pos === 'middle' ? 50 : ch > cw ? 84 : 92
  const dragSub = (e: React.PointerEvent) => {
    e.stopPropagation(); e.preventDefault()
    const y0 = e.clientY, o0 = style.offset
    const move = (ev: PointerEvent) => { const v = Math.min(97, Math.max(1, subBase + o0 - ((ev.clientY - y0) / fh) * 100)); setStyle({ offset: Math.round((v - subBase) * 10) / 10 }) }
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up) }
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up)
  }
  const textBox = (it: FxItem) => {
    const p = init?.fx.texts.presets.find((x) => x.key === it.preset)
    const fs = (ch > cw ? cw * 0.075 : ch * 0.085) * (p?.size || 1.2) * (it.size ?? 100) / 100 * fk
    const rows = (it.text || '').split('\n')
    const wide = Math.max(...rows.map((l) => [...l].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 0.95 : 0.5), 0)))
    return { width: Math.max(24, wide * fs * (it.sx ?? 100) / 100), height: rows.length * fs * 1.15 * (it.sy ?? 100) / 100 }
  }
  const shown = (it: FxItem) => time >= it.at - 0.05 && time < it.at + it.dur + 0.05
  const [over, setOver] = useState(false)

  const src = job?.clean_video ? (view?.state === 'done' && view.file ? api.media(view.file) : api.media(job.clean_video, job.cut ? keep.length : undefined)) : ''
  const resume = useRef<{ t: number; play: boolean } | null>(null)
  const oldSrc = useRef(src)
  if (oldSrc.current !== src) { resume.current = { t: time, play: playing }; oldSrc.current = src }

  return (
    <div className="pane preview">
      <div className={`stage grow ${over ? 'over' : ''}`} ref={stage} style={{ flex: 1, width: '100%', minHeight: 0 }}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); for (const f of Array.from(e.dataTransfer.files)) if (f.type.startsWith('image/')) void addImageFile(f, f.name) }}>
        <div className="frame" ref={frame} style={{ width: fw, height: fh, background: canvas.fit === 'white' ? '#fff' : '#000' }} onClick={() => { if (sel) pickItem(null); else setPlaying(!playing) }}>
          <div className="under" ref={under}>
            {canvas.fit === 'blur' && <canvas ref={bg} className="bg" />}
            <div className="mover" ref={mover}>
              <video
                ref={vref} src={src} crossOrigin="anonymous" preload="auto" style={box}
                onLoadedMetadata={(e) => {
                  const v = e.currentTarget
                  if (view?.w && view.h) { setDims({ w: view.w, h: view.h }); setSrcDims(view.w, view.h) }
                  else { setDims({ w: v.videoWidth, h: v.videoHeight }); setSrcDims(v.videoWidth, v.videoHeight) }
                  v.playbackRate = rate
                  if (resume.current) { v.currentTime = resume.current.t; if (resume.current.play) void v.play().catch(() => {}); resume.current = null }
                }}
                onLoadedData={() => paintRef.current()}
                onTimeUpdate={onTime} onPlay={() => setPlaying(true)} onPause={() => { if (!resume.current) setPlaying(false) }}
                onSeeked={() => { paintRef.current(); void scheduleSfx(); const el = bgmEl.current; if (el?.duration && vref.current) el.currentTime = vref.current.currentTime % el.duration }}
              />
              <canvas ref={lookCv} className="still" style={{ ...box, visibility: 'hidden' }} />
              {showStill && <img className="still" src={still!.url} alt="" style={box} />}
            </div>
            <img ref={linesEl} className="lines" alt="" style={{ opacity: 0 }} />
          </div>
          {images.map((it) => (
            <div key={it.id} className={`pic ${sel === it.id ? 'sel' : ''} ${it.shadow && !it.full ? 'shadow' : ''}`} ref={(el) => { if (el) pics.current.set(it.id, el); else pics.current.delete(it.id) }}
              onPointerDown={(e) => { if (!it.full) dragItem(e, it) }} onClick={(e) => { e.stopPropagation(); pickItem(it.id) }}
              style={it.full ? { left: '50%', top: '50%', width: '100%', height: '100%' } : { left: `${it.x}%`, top: `${100 - it.y}%`, width: fw * (it.w ?? 50) / 100, height: it.h ? fh * it.h / 100 : (fw * (it.w ?? 50) / 100) / (it.ar || 1) }}>
              <img src={api.media(it.path!)} alt="" draggable={false} onLoad={(e) => { const im = e.currentTarget; const ar = im.naturalWidth / im.naturalHeight; if (!it.ar || Math.abs(it.ar - ar) > 0.01) { it.ar = ar; const p = im.parentElement!; if (!it.h && !it.full) p.style.height = `${p.clientWidth / ar}px` } }}
                style={{ objectFit: it.full ? 'cover' : 'fill', borderRadius: it.full ? 0 : Math.min(fw * (it.w ?? 50) / 100, it.h ? fh * it.h / 100 : (fw * (it.w ?? 50) / 100) / (it.ar || 1)) * (it.round || 0) / 100 }} />
            </div>
          ))}
          <div ref={flash} className="flash" />
          {brand?.wm_on && brand.logo_path && <img className="logo" alt="" src={api.media(brand.logo_path)} title="브랜드 키트의 로고 — 완성본에 이 자리로 들어가요"
            style={{ width: fw * Math.min(80, Math.max(5, brand.wm_size)) / 100, [brand.wm_pos.startsWith('top') ? 'top' : 'bottom']: Math.min(fw, fh) * 0.04, [brand.wm_pos.endsWith('left') ? 'left' : 'right']: Math.min(fw, fh) * 0.04 }} />}
          {!playing && list.filter((i) => i.kind === 'text' && shown(i)).map((it) => (
            <div key={it.id} className={`hit ${sel === it.id ? 'sel' : ''}`} title="끌어서 옮기기" style={{ left: `${it.x}%`, top: `${100 - it.y}%`, transform: `translate(-50%, -50%) rotate(${it.rot || 0}deg)`, ...textBox(it) }}
              onPointerDown={(e) => dragItem(e, it)} onClick={(e) => e.stopPropagation()} />
          ))}
          {!playing && list.filter((i) => i.kind === 'zoom' && i.id === sel && !['flash', 'mono', 'shake'].includes(i.type || '')).map((it) => (
            <div key={it.id} className="target" title="다가갈 곳 — 끌어서 옮기기" style={{ left: `${it.x}%`, top: `${100 - it.y}%` }} onPointerDown={(e) => dragItem(e, it)} onClick={(e) => e.stopPropagation()} />
          ))}
          {!playing && tab === 'look' && fh > 0 && (
            <div className="subline" style={{ bottom: `${Math.min(97, Math.max(1, subBase + style.offset))}%` }} title="자막 높이 — 위아래로 끌기" onPointerDown={dragSub} onClick={(e) => e.stopPropagation()}><b>{(subBase + style.offset).toFixed(1)}%</b></div>
          )}
        </div>
        {active && <button className="cmp" onPointerDown={() => setCompare(true)} onPointerUp={() => setCompare(false)} onPointerLeave={() => setCompare(false)}>{noGl && playing ? '이 PC에서는 멈춘 화면에서만 보정이 보여요' : compare ? '보정 전' : '누르고 있으면 보정 전'}</button>}
      </div>
      <div className="controls">
        <button className="playbtn" aria-label={playing ? '멈춤' : '재생'} title="스페이스" onClick={() => setPlaying(!playing)}><Icon name={playing ? 'pause' : 'play'} size={18} /></button>
        <span className="time"><b>{fmt(time)}</b> / {fmt(total)}</span>
        <div className="scrub" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); const t = ((e.clientX - r.left) / r.width) * total; setTime(t); if (vref.current) vref.current.currentTime = t }}>
          <i style={{ width: `${total ? (time / total) * 100 : 0}%` }} />
        </div>
        <span className="keys"><kbd>Space</kbd>재생<kbd>←</kbd><kbd>→</kbd>3초</span>
      </div>
    </div>
  )
}
