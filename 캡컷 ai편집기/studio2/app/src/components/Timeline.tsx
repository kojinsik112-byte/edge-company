import { useMemo, useState } from 'react'
import { currentKeep, select, setTime, useStore } from '../store'
import { editDuration, toEdit } from '../timemap'

export default function Timeline() {
  const job = useStore((s) => s.job)
  const sents = useStore((s) => s.sentences)
  const cur = useStore((s) => s.cur)
  const time = useStore((s) => s.time)
  const [pps, setPps] = useState(24) // 1초당 픽셀
  const keep = useMemo(() => currentKeep(job), [job])
  const total = editDuration(keep)
  const W = Math.max(600, total * pps + 90)
  const X = (t: number) => 80 + t * pps

  const subs = sents.map((s) => {
    const a = toEdit(s.srcStart + 0.01, keep); const b = toEdit(s.srcEnd - 0.01, keep)
    return a === null || b === null ? null : { s, a, b: Math.max(b, a + 0.2) }
  }).filter((x): x is NonNullable<typeof x> => !!x)

  // 영상 트랙: 남긴 구간과, 원본에서 잘려 나간 자리(틈) 표시
  const blocks: { a: number; b: number; gap: boolean; label: string }[] = []
  let acc = 0
  keep.forEach(([a, b], i) => {
    const prevEnd = i === 0 ? 0 : keep[i - 1][1]
    if (a - prevEnd > 0.3) blocks.push({ a: acc, b: acc, gap: true, label: `${(a - prevEnd).toFixed(1)}초 잘림` })
    blocks.push({ a: acc, b: acc + (b - a), gap: false, label: `클립 ${i + 1}` })
    acc += b - a
  })
  const ticks: number[] = []
  const step = pps >= 40 ? 1 : pps >= 20 ? 5 : 10
  for (let t = 0; t <= total; t += step) ticks.push(t)

  const seek = (e: React.MouseEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const t = (e.clientX - r.left + e.currentTarget.scrollLeft - 80) / pps
    if (t >= 0 && t <= total) setTime(t)
  }

  return (
    <div className="pane timeline">
      <div className="tl" onClick={seek}>
        <input className="zoom" type="range" min={8} max={80} value={pps} onChange={(e) => setPps(Number(e.target.value))} onClick={(e) => e.stopPropagation()} />
        <div style={{ width: W, position: 'relative' }}>
          <div className="ruler">{ticks.map((t) => <span key={t} style={{ left: X(t) }}>{Math.floor(t / 60)}:{String(Math.floor(t % 60)).padStart(2, '0')}</span>)}</div>
          <div className="track"><div className="lbl">영상</div>
            {blocks.map((b, i) => b.gap
              ? <div key={i} className="blk gap" style={{ left: X(b.a) - 3, width: 6 }} title={b.label} />
              : <div key={i} className="blk video" style={{ left: X(b.a), width: Math.max(2, (b.b - b.a) * pps) }}>{b.label}</div>)}
          </div>
          <div className="track"><div className="lbl">자막</div>
            {subs.map(({ s, a, b }) => (
              <div key={s.id} className={`blk sub ${s.off ? 'off' : ''} ${s.id === cur ? 'cur' : ''}`} style={{ left: X(a), width: Math.max(4, (b - a) * pps) }}
                onClick={(e) => { e.stopPropagation(); select(s.id); setTime(a + 0.15) }} title={s.text}>{s.text.replace('\n', ' ')}</div>
            ))}
          </div>
          <div className="track"><div className="lbl">효과음</div>
            {subs.filter(({ s }) => s.sfx && !s.off).map(({ s, a }) => <div key={s.id} className="blk sfx" style={{ left: X(a) }}>{s.sfx}</div>)}
          </div>
          <div className="track"><div className="lbl">배경음악</div>
            <div className="blk bgm" style={{ left: X(0), width: Math.max(2, total * pps), opacity: 0.5 }}>배경음악은 다음 단계에서 들어가요</div>
          </div>
          <div className="playhead" style={{ left: X(time) }} />
        </div>
      </div>
    </div>
  )
}
