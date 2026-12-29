import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { currentKeep, refreshBroll, refreshCards, refreshBleep, refreshTrans, refreshSound, select, setTime, useStore } from '../store'
import { editDuration, toEdit } from '../timemap'
import Icon from '../ui/Icon'

/** 5트랙 타임라인: 영상 · 자막 · 카드 · 효과음 · 배경음악. 효과음 자리와 더킹 곡선은 서버(sound.py)가 완성본과 같은 규칙으로 계산한다. */
export default function Timeline() {
  const job = useStore((s) => s.job)
  const sents = useStore((s) => s.sentences)
  const cur = useStore((s) => s.cur)
  const time = useStore((s) => s.time)
  const sound = useStore((s) => s.sound)
  const style = useStore((s) => s.style)
  const tracks = useStore((s) => s.bgmTracks)
  const init = useStore((s) => s.init)
  const cards = useStore((s) => s.cards)
  const [pps, setPps] = useState(24) // 1초당 픽셀
  const keep = useMemo(() => currentKeep(job), [job])
  const total = editDuration(keep)
  const W = Math.max(600, total * pps + 90)
  const X = (t: number) => 80 + t * pps

  // 문장·켬/끔·효과음 선택·자동 효과음 설정이 바뀌면 사운드 계획을 다시 받는다
  const sentKey = sents.map((s) => `${s.id}:${s.off ? 0 : 1}:${s.sfx || ''}:${s.zoom ?? ''}`).join('|')
  useEffect(() => { refreshSound(); refreshBroll(); refreshCards(); refreshBleep(); refreshTrans() }, [sentKey, keep, style.auto_sfx])
  const bleep = useStore((s) => s.bleep)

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

  // 배경음악 더킹 곡선 (dB → 트랙 높이). 말할 때 -18 / 쉴 때 -8 / 인트로·아웃트로 -5
  const duck = sound?.duck || []
  const trackH = 24
  const yOf = (db: number) => trackH - ((Math.max(-24, Math.min(0, db)) + 24) / 24) * (trackH - 3) - 1
  const curve = duck.length > 1 ? duck.map(([t, db]) => `${(t * pps).toFixed(1)},${yOf(db).toFixed(1)}`).join(' ') : ''
  const bgmName = style.bgm_choice ? (tracks.find((t) => `file:${t.name}` === style.bgm_choice)?.note || init?.bgm_moods[style.bgm_choice.replace(/^mood:/, '')] || style.bgm_choice.replace(/^(file|mood):/, '')) : ''

  return (
    <div className="pane timeline">
      <label className="zoom" title="타임라인 확대"><Icon name="zoom" size={15} /><input type="range" aria-label="타임라인 확대" min={8} max={80} value={pps} onChange={(e) => setPps(Number(e.target.value))} /></label>
      <div className="tl" onClick={seek}>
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
          <div className="track"><div className="lbl">카드{cards.length ? <em>{cards.length}</em> : null}</div>
            {cards.map((c) => (
              <div key={c.id} className={`blk card ${c.kind}`} style={{ left: X(c.at), width: Math.max(8, c.dur * pps) }}
                title={`${c.kind === 'chapter' ? `${c.sub} · ${c.title}` : `${c.title}${c.sub ? ` (${c.sub})` : ''}`} · ${c.at.toFixed(1)}초`}
                onClick={(e) => { e.stopPropagation(); setTime(c.at + 0.1) }}>
                {c.kind === 'chapter' ? `${c.sub} ${c.title}` : c.title}
              </div>
            ))}
            {!cards.length && <div className="blk none" style={{ left: X(0) }}>{style.cards_numbers || style.cards_chapters ? '카드 자리 없음 (숫자를 말하거나 60초 넘는 영상이면 자동)' : '카드 꺼짐'}</div>}
          </div>
          <div className="track"><div className="lbl">효과음{sound ? <em>{sound.count}</em> : null}</div>
            {(bleep?.hits || []).map((h) => (
              <div key={h.id} className="blk bleep" style={{ left: X(h.start), width: Math.max(10, (h.end - h.start) * pps) }} title={`비속어 삐 · ${h.word} → ${h.masked} · ${h.start.toFixed(1)}초`}
                onClick={(e) => { e.stopPropagation(); setTime(Math.max(0, h.start - 0.3)) }}>삐 {h.masked}</div>
            ))}
            {(sound?.cues || []).map((c, i) => (
              <div key={i} className={`blk sfx ${c.source}`} style={{ left: X(c.at) }} title={`${c.label} · ${c.why} · ${c.at.toFixed(1)}초`}
                onClick={(e) => { e.stopPropagation(); setTime(Math.max(0, c.at - 0.3)); void new Audio(api.sfxUrl(c.name)).play().catch(() => {}) }}>
                {c.label}<span className="why">{c.why}</span>
              </div>
            ))}
            {sound && !sound.cues.length && <div className="blk none" style={{ left: X(0) }}>{style.auto_sfx ? '효과음 자리 없음 (숫자·반전·결론이 나오면 자동)' : '자동 효과음 꺼짐'}</div>}
          </div>
          <div className="track"><div className="lbl">배경음악</div>
            {style.bgm_choice ? (
              <div className="blk bgm" style={{ left: X(0), width: Math.max(2, total * pps), padding: 0 }} title={`말할 때 ${sound?.levels.speech ?? -18}dB · 쉴 때 ${sound?.levels.gap ?? -8}dB · 페이드 ${sound?.levels.fade_ms ?? 300}ms`}>
                {curve && (
                  <svg width={Math.max(2, total * pps)} height={trackH} style={{ position: 'absolute', inset: 0 }} preserveAspectRatio="none">
                    <polyline points={`0,${trackH} ${curve} ${(total * pps).toFixed(1)},${trackH}`} fill="rgba(98,84,190,0.16)" stroke="none" />
                    <polyline points={curve} fill="none" stroke="#6254be" strokeWidth={1.5} />
                  </svg>
                )}
                <span className="name">{bgmName}</span>
              </div>
            ) : (
              <div className="blk none" style={{ left: X(0) }}>배경음악 없음 — 오른쪽 '소리' 탭에서 고르면 말소리에 맞춰 자동으로 작아져요</div>
            )}
          </div>
          <div className="playhead" style={{ left: X(time) }} />
        </div>
      </div>
    </div>
  )
}

