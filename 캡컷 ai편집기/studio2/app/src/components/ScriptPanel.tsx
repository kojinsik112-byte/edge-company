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
  const off = sents.filter((s) => s.off && !s.reason).length
  const auto = sents.filter((s) => s.off && s.reason).length
  const pro = job?.cut?.pro
  const audit = job?.cut?.audit
  const listRef = useRef<HTMLDivElement>(null)

  // 재생 중 지금 문장을 따라간다
  useEffect(() => {
    const el = listRef.current?.querySelector('.sent.cur') as HTMLElement | null
    el?.scrollIntoView({ block: 'nearest' })
  }, [cur])

  return (
    <div className="pane script">
      <div className="head">
        <h2>대본</h2><span className="count">{sents.length}문장</span>
        {off > 0 && <span className="chip warn">뺀 문장 {off}</span>}
        {auto > 0 && <span className="chip" title="반복·추임새·잡담이라 잘라낸 문장이에요. 체크하면 돌아와요">정리한 문장 {auto}</span>}
        <span className="spacer" style={{ flex: 1 }} />
        {pro ? (
          <span className="muted small" title={`크로스페이드 ${pro.xfade} · J컷 ${pro.jcuts} · 펀치인 ${pro.punch_in} · 더듬 ${pro.stutters}개 정리${audit ? ` · 숨·단어 잘림 ${audit.breath_clips + audit.word_clips}곳` : ''}`}>
            컷 {Math.max(0, (keep.length || 1) - 1)}곳 · 호흡 보정 {pro.moved_end + pro.moved_start}
          </span>
        ) : (
          <span className="muted small">체크를 끄면 영상에서 빠져요</span>
        )}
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
      onClick={() => { select(s.id); if (inClean) setTime(snap(s.srcStart + 0.01, keep) + 0.15) /* 자막 등장 애니메이션(120ms) 뒤 프레임에 멈춰 자막이 바로 보이게 */ }}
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
          {s.off && !s.reason && <span className="chip warn">{inClean ? '빠질 예정' : '잘림'}</span>}
          {s.off && s.reason && <span className="chip" title="엔진이 잘라낸 문장 — 체크하면 글자 그대로 돌아와요">{s.reason} · 잘라냄</span>}
          {s.sfx && <span className="chip ok">효과음</span>}
          {s.zoom && <span className="chip">줌</span>}
          {!!s.size && s.size !== 100 && <span className="chip accent">글자 {s.size}%</span>}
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
