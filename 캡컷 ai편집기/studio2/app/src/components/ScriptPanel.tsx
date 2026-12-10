import { useEffect, useRef, useState } from 'react'
import { currentKeep, select, setTime, toggleSentence, updateSentence, useStore } from '../store'
import { fmt, snap, toEdit } from '../timemap'
import type { Sentence } from '../types'

export default function ScriptPanel() {
  const sents = useStore((s) => s.sentences)
  const cur = useStore((s) => s.cur)
  const job = useStore((s) => s.job)
  const time = useStore((s) => s.time)
  const keep = currentKeep(job)
  const off = sents.filter((s) => s.off).length
  const listRef = useRef<HTMLDivElement>(null)

  // 재생 중 지금 문장을 따라간다
  useEffect(() => {
    const el = listRef.current?.querySelector('.sent.cur') as HTMLElement | null
    el?.scrollIntoView({ block: 'nearest' })
  }, [cur])

  return (
    <div className="pane script">
      <div className="head">
        대본 <span className="chip">{sents.length}문장</span>
        {off > 0 && <span className="chip warn">잘라낸 {off}</span>}
        <span className="spacer" style={{ flex: 1 }} />
        <span className="muted small">체크를 끄면 영상에서 빠져요</span>
      </div>
      <div className="body" ref={listRef}>
        {sents.map((s) => (
          <Row key={s.id} s={s} isCur={s.id === cur} keep={keep} time={time} />
        ))}
        {sents.length === 0 && <div className="muted" style={{ padding: 16 }}>말소리를 찾지 못했어요. 영상은 그대로 내보낼 수 있어요.</div>}
      </div>
    </div>
  )
}

function Row({ s, isCur, keep, time }: { s: Sentence; isCur: boolean; keep: [number, number][]; time: number }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(s.text)
  const editStart = toEdit(s.srcStart + 0.01, keep)
  const inClean = editStart !== null
  const toks = s.text.split(/\s+/).filter(Boolean)
  const srcT = isCur ? timeToSrc(time, keep) : null

  const commit = () => {
    const text = draft.replace(/\s+\n/g, '\n').trim()
    if (text && text !== s.text) {
      const same = text.split(/\s+/).length === s.words.length
      updateSentence(s.id, { text, words: same ? s.words.map((w, i) => ({ ...w, text: text.split(/\s+/)[i] })) : [] , emph: same ? s.emph : {} })
    }
    setEditing(false)
  }

  return (
    <div
      className={`sent ${isCur ? 'cur' : ''} ${s.off ? 'off' : ''}`}
      onClick={() => { select(s.id); if (inClean) setTime(snap(s.srcStart + 0.01, keep)) }}
      onDoubleClick={() => { setDraft(s.text); setEditing(true) }}
    >
      <button
        className={`check ${s.off ? '' : 'on'}`}
        title={s.off ? '이 문장 다시 넣기' : '이 문장 빼기'}
        onClick={(e) => { e.stopPropagation(); void toggleSentence(s.id) }}
      >
        {!s.off && <svg viewBox="0 0 12 12"><path d="M2 6.5l2.6 2.5L10 3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>}
      </button>
      <div>
        <div className="t">
          {fmt(s.srcStart)}
          {s.off && <span className="chip warn" style={{ height: 18 }}>{inClean ? '빠질 예정' : '잘림'}</span>}
          {s.sfx && <span className="chip ok" style={{ height: 18 }}>효과음</span>}
          {s.zoom && <span className="chip" style={{ height: 18 }}>확대</span>}
        </div>
        {editing ? (
          <textarea
            autoFocus rows={2} value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onClick={(e) => e.stopPropagation()}
            onBlur={commit}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); commit() } if (e.key === 'Escape') setEditing(false) }}
          />
        ) : (
          <div className="txt">
            {toks.map((tk, i) => {
              const w = s.words[i]
              const active = srcT !== null && w && srcT >= w.start && srcT < w.end
              const low = w && w.prob !== undefined && w.prob < 0.45
              const k = s.emph[i]
              return <span key={i} className={`w ${k || ''} ${active ? 'active' : ''} ${low ? 'low' : ''}`}>{tk}{i < toks.length - 1 ? ' ' : ''}</span>
            })}
          </div>
        )}
      </div>
    </div>
  )
}

function timeToSrc(t: number, keep: [number, number][]) {
  let acc = 0
  for (const [a, b] of keep) { if (t <= acc + (b - a)) return a + (t - acc); acc += b - a }
  return null
}
