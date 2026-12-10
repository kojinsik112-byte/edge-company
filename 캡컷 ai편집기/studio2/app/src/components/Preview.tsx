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

/** 미리보기 = 결과물. 자막은 내보내기와 같은 엔진(styles.build_ass → ASS)을 같은 libass 가 그린다 (WASM, JASSUB). */
export default function Preview() {
  const job = useStore((s) => s.job)
  const sents = useStore((s) => s.sentences)
  const cur = useStore((s) => s.cur)
  const time = useStore((s) => s.time)
  const playing = useStore((s) => s.playing)
  const style = useStore((s) => s.style)
  const init = useStore((s) => s.init)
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
  const assKey = useMemo(() => JSON.stringify({
    caps: captionsFromSentences(sents, keep), style: style.style, pos: style.pos, align: style.align,
    scale: style.scale, offset: style.offset, anim: style.anim, w: dims.w, h: dims.h,
  }), [sents, keep, style, dims])
  useEffect(() => {
    if (!subsReady || !dims.w) return
    const inst = subs.current
    if (!inst) return
    const t = setTimeout(async () => {
      try {
        const body = JSON.parse(assKey)
        const text = await api.ass({
          captions: body.caps, style: body.style, pos: body.pos, align: body.align, scale: body.scale,
          offset: body.offset, anim: body.anim, width: body.w, height: body.h,
        })
        if (subs.current !== inst) return
        await inst.renderer.setTrack(text)
        await inst.resize(true)
      } catch { /* 서버가 잠깐 없으면 다음 변경 때 다시 */ }
    }, 120)
    return () => clearTimeout(t)
  }, [assKey, subsReady, dims.w])

  const onTime = () => {
    const v = vref.current
    if (!v) return
    const t = v.currentTime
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
            onClick={() => setPlaying(!playing)}
          />
        </div>
      </div>
      <div className="controls">
        <button className="btn sm" onClick={() => setPlaying(!playing)} style={{ width: 64 }}>{playing ? '멈춤' : '재생'}</button>
        <span className="time">{fmt(time)} / {fmt(total)}</span>
        <div className="scrub" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); const t = ((e.clientX - r.left) / r.width) * total; setTime(t); if (vref.current) vref.current.currentTime = t }}>
          <i style={{ width: `${total ? (time / total) * 100 : 0}%` }} />
        </div>
        <span className="muted small">스페이스 재생 · ←→ 3초</span>
      </div>
    </div>
  )
}
