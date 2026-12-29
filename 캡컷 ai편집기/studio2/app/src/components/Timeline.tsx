import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { currentKeep, editItems, moveItem, pickItem, refreshBroll, refreshCards, refreshBleep, refreshTrans, refreshSound, select, setTime, updateItem, useStore } from '../store'
import { editDuration, toEdit } from '../timemap'
import Icon from '../ui/Icon'
import type { FxItem } from '../types'

/** 6트랙 타임라인: 영상 · 자막 · 꾸미기 · 카드 · 효과음 · 배경음악. 효과음 자리와 더킹 곡선은 서버(sound.py)가 완성본과 같은 규칙으로 계산한다. */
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
  // 꾸미기 트랙: 겹치는 것은 아랫줄로
  const items = useStore((s) => s.extras.items)
  const sel = useStore((s) => s.sel)
  const [drag, setDrag] = useState<{ id: string; at: number; dur: number } | null>(null)
  const ends: number[] = []
  const placed = editItems(items, keep).sort((a, b) => a.at - b.at).map((i) => {
    const p = drag?.id === i.id ? { ...i, at: drag.at, dur: drag.dur } : i
    const end = i.at + Math.max(i.kind === 'sfx' ? 0 : i.dur, 56 / pps)
    let lane = ends.findIndex((e) => e <= i.at)
    if (lane < 0) lane = ends.length
    ends[lane] = end
    return { i: p, lane }
  })
  const lanes = Math.max(1, ends.length)
  const label = (i: FxItem) => i.kind === 'zoom' ? init?.fx.zooms.find((z) => z.key === i.type)?.label : i.kind === 'text' ? i.text : i.kind === 'image' ? '사진' : init?.sfx[i.name || '']
  const grab = (e: React.PointerEvent<HTMLElement>, i: FxItem, edge: boolean) => {
    e.stopPropagation()
    const x0 = e.clientX
    let now = { id: i.id, at: i.at, dur: i.dur }, moved = false
    const move = (ev: PointerEvent) => {
      const d = (ev.clientX - x0) / pps
      if (Math.abs(ev.clientX - x0) > 3) moved = true
      if (!moved) return
      now = edge ? { ...now, dur: Math.max(0.2, i.dur + d) } : { ...now, at: Math.min(Math.max(0, i.at + d), Math.max(0, total - 0.1)) }
      setDrag(now)
    }
    const up = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); setDrag(null)
      if (!moved) { pickItem(i.id); setTime(i.at + Math.min(0.4, i.dur / 2)) } else if (edge) updateItem(i.id, { dur: Math.round(now.dur * 100) / 100 }); else moveItem(i.id, now.at)
    }
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up)
  }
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
          <div className="track fx" style={{ height: lanes * 32 + 8 }}><div className="lbl">꾸미기{placed.length ? <em>{placed.length}</em> : null}</div>
            {placed.map(({ i, lane }) => (
              <div key={i.id} className={`blk item ${i.kind} ${sel === i.id ? 'cur' : ''}`} style={{ left: X(i.at), top: 6 + lane * 32, width: i.kind === 'sfx' ? undefined : Math.max(14, i.dur * pps) }}
                title={`${label(i)} · ${i.at.toFixed(1)}초 · 끌어서 옮기기`} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => grab(e, i, false)}>
                {label(i)}{i.kind !== 'sfx' && <i className="edge" onPointerDown={(e) => grab(e, i, true)} />}
              </div>
            ))}
            {!placed.length && <div className="blk none" style={{ left: X(0) }}>오른쪽 '꾸미기'에서 줌·글자·사진·효과음을 넣으면 여기서 끌어 옮길 수 있어요</div>}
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
          <div className="track"><div className="lbl">효과음{sound ? <em>{sound.cues.filter((c) => c.source !== 'item').length}</em> : null}</div>
            {(bleep?.hits || []).map((h) => (
              <div key={h.id} className="blk bleep" style={{ left: X(h.start), width: Math.max(10, (h.end - h.start) * pps) }} title={`비속어 삐 · ${h.word} → ${h.masked} · ${h.start.toFixed(1)}초`}
                onClick={(e) => { e.stopPropagation(); setTime(Math.max(0, h.start - 0.3)) }}>삐 {h.masked}</div>
            ))}
            {(sound?.cues || []).filter((c) => c.source !== 'item').map((c, i) => (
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

