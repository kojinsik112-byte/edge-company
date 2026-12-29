import JASSUB from 'jassub'
// 워커는 abslink 등 의존성을 쓰므로 Vite 가 번들한 URL 을 넘기고(?worker&url), 워커가 런타임에 import() 하는
// emscripten 글루·WASM 은 ?url 자산으로 넘긴다 — 개발(dev 서버)·배포(Tauri 번들) 모두 같은 경로 규칙.
import jassubWorkerUrl from 'jassub/dist/worker/worker.js?worker&url'
import wasmWorkerUrl from 'jassub/dist/wasm/jassub-worker.js?url'
import wasmUrl from 'jassub/dist/wasm/jassub-worker.wasm?url'
import modernWasmWorkerUrl from 'jassub/dist/wasm/jassub-worker-modern.js?url'
import modernWasmUrl from 'jassub/dist/wasm/jassub-worker-modern.wasm?url'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { currentKeep, getState, select, setPlaying, setTime, useStore } from '../store'
import { captionsFromSentences, editDuration, fmt, toEdit } from '../timemap'
import type { Sentence } from '../types'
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
      if ((e.target as HTMLElement)?.tagName === 'TEXTAREA' || (e.target as HTMLElement)?.tagName === 'INPUT') return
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
    const inst = new JASSUB({
      video: v,  // 캔버스는 JASSUB 가 영상 바로 뒤에 만들고 destroy 때 지운다 (React 재마운트에도 안전)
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
  const accent = channels.find((c) => c.key === style.channel)?.accent || '#F28C28'
  const bleep = useStore((s) => s.bleep)
  const trans = useStore((s) => s.trans)
  const assKey = useMemo(() => {
    const raw = captionsFromSentences(sents, keep)
    // 미리보기 = 결과물: 비속어는 가린 글자로, 이중 자막은 번역 줄을 같이
    const caps = bleep && bleep.masked.length === raw.length ? raw.map((c, i) => ({ ...c, text: bleep.masked[i] })) : raw
    const bl = style.translate_bilingual
    const lines = bl && trans?.lines[bl] && trans.lines[bl].length === raw.length ? trans.lines[bl] : null
    const tr = lines ? { lang: bl, lines: raw.map((c, i) => ({ start: c.start, end: c.end, text: lines[i] || '' })).filter((x) => x.text) } : null
    return JSON.stringify({
      caps, style: style.style, pos: style.pos, align: style.align,
      scale: style.scale, offset: style.offset, anim: style.anim, w: dims.w, h: dims.h, cards, accent, trans: tr,
    })
  }, [sents, keep, style, dims, cards, accent, bleep, trans])
  useEffect(() => {
    if (!subsReady || !dims.w) return
    const inst = subs.current
    if (!inst) return
    const t = setTimeout(async () => {
      try {
        const body = JSON.parse(assKey)
        const text = await api.ass({
          captions: body.caps, style: body.style, pos: body.pos, align: body.align, scale: body.scale,
          offset: body.offset, anim: body.anim, width: body.w, height: body.h, cards: body.cards, accent: body.accent, trans: body.trans,
        })
        if (subs.current !== inst) return
        await inst.renderer.setTrack(text)
        await inst.resize(true)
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
      const g = c.createGain(); g.gain.value = target / rec.peak
      src.connect(g).connect(c.destination)
      src.start(base + Math.max(0, cue.at - t0))
      live.current.push(src)
    }
  }
  useEffect(() => { void scheduleSfx(); return stopSfx }, [playing, sound, style.sfx_level])  // eslint-disable-line react-hooks/exhaustive-deps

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

  const src = job?.clean_video ? api.media(job.clean_video, job.cut ? keep.length : undefined) : ''

  return (
    <div className="pane preview">
      <div className="stage grow" style={{ flex: 1, width: '100%', minHeight: 0 }}>
        <div style={{ position: 'relative', display: 'inline-block', maxHeight: '100%' }}>
          <video
            ref={vref} src={src} preload="auto"
            onLoadedMetadata={(e) => setDims({ w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight })}
            onTimeUpdate={onTime} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
            onSeeked={() => { void scheduleSfx(); const el = bgmEl.current; if (el?.duration && vref.current) el.currentTime = vref.current.currentTime % el.duration }}
            onClick={() => setPlaying(!playing)}
          />
        </div>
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
