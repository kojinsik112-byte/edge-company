import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { currentKeep, getState, select, setPlaying, setTime, useStore } from '../store'
import { editDuration, fmt, toEdit } from '../timemap'
import type { Sentence, StyleInfo } from '../types'

export default function Preview() {
  const job = useStore((s) => s.job)
  const sents = useStore((s) => s.sentences)
  const cur = useStore((s) => s.cur)
  const time = useStore((s) => s.time)
  const playing = useStore((s) => s.playing)
  const style = useStore((s) => s.style)
  const init = useStore((s) => s.init)
  const vref = useRef<HTMLVideoElement>(null)
  const [dims, setDims] = useState({ w: 16, h: 9 })
  const [shown, setShown] = useState({ w: 0, h: 0 }) // 화면에 보이는 영상 크기(px) — 자막 글자 크기 기준
  const keep = useMemo(() => currentKeep(job), [job])
  const total = editDuration(keep)

  // 편집본 시간 기준 문장 구간 (미리보기 건너뛰기·자막용)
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
  useEffect(() => {
    const v = vref.current
    if (!v) return
    const ro = new ResizeObserver(() => { const r = v.getBoundingClientRect(); setShown({ w: r.width, h: r.height }) })
    ro.observe(v)
    return () => ro.disconnect()
  }, [])
  const seekBy = (d: number) => { const v = vref.current; if (v) { v.currentTime = Math.max(0, v.currentTime + d); setTime(v.currentTime) } }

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

  // 영상은 프레임 단위로 멈추므로 문장 시작보다 살짝 앞에 설 수 있다 → 약간의 여유
  const now = ranges.find((r) => !r.s.off && time >= r.a - 0.1 && time < r.b)
  const stInfo = init?.styles.find((s) => s.key === style.style)
  const vertical = dims.h > dims.w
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
          {now && stInfo && <CaptionOverlay s={now.s} st={stInfo} vertical={vertical} shown={shown} pos={style.pos} align={style.align} scale={style.scale} time={time} keep={keep} />}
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


/** Phase 3에서 libass(WASM) 렌더러로 바뀔 자리. 지금은 같은 색·상자·강조 규칙으로 HTML 로 보여준다. */
function CaptionOverlay({ s, st, vertical, shown, pos, align, scale, time, keep }: {
  s: Sentence; st: StyleInfo; vertical: boolean; shown: { w: number; h: number }; pos: string; align: string; scale: number; time: number; keep: [number, number][]
}) {
  // 엔진(styles.py)과 같은 규칙: 세로 영상은 너비 × size_v, 가로 영상은 높이 × size
  const fontSize = `${(vertical ? shown.w * st.size_v : shown.h * st.size) * (scale / 100)}px`
  const lines = s.text.split('\n')
  let idx = 0
  const srcT = (() => { let acc = 0; for (const [a, b] of keep) { if (time <= acc + (b - a)) return a + (time - acc); acc += b - a } return 0 })()
  return (
    <div className="caption-layer">
      <div className={`cap ${pos} ${align} ${st.box ? 'boxed' : ''}`} style={{ fontSize, color: st.text, fontFamily: st.font ? `'${st.font}', Pretendard` : 'Pretendard', fontWeight: st.bold ? 700 : 500, WebkitTextStroke: st.outline && !st.box ? `${st.outline * 0.08}em ${st.outline_color}` : undefined, paintOrder: 'stroke fill' }}>
        {lines.map((ln, li) => (
          <div key={li}>
            <span className="line" style={st.box ? { background: st.box_color } : undefined}>
              {ln.split(/\s+/).filter(Boolean).map((tk) => {
                const i = idx++
                const w = s.words[i]
                const speaking = !!w && srcT >= w.start && srcT < w.end   // 지금 말하는 단어만 색이 바뀐다
                const k = s.emph[i]
                const col = k === 'red' ? '#FF5A5A' : k === 'color' || k === 'big' ? (st.keyword || st.active || '#FFA43B') : speaking && st.active ? st.active : undefined
                return <span key={i} className="w" style={{ color: col, fontSize: k === 'big' ? '1.18em' : undefined, background: k === 'marker' ? 'rgba(255,240,80,.9)' : undefined }}>{tk} </span>
              })}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}
