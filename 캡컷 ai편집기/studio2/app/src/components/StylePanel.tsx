import { api } from '../api'
import { setStyle, updateSentence, useStore } from '../store'
import type { AnimKind, EmphKind } from '../types'

const CYCLE: (EmphKind | null)[] = [null, 'color', 'big', 'red', 'marker']
const CHANNELS = [
  { k: 'edge' as const, l: '엣지컴퍼니', d: '남색 상자 · 주황 포인트' },
  { k: 'acro' as const, l: '아크로', d: '깔끔한 흰 글씨 · 민트 포인트' },
]

export default function StylePanel() {
  const init = useStore((s) => s.init)
  const style = useStore((s) => s.style)
  const job = useStore((s) => s.job)
  const cur = useStore((s) => s.cur)
  const sents = useStore((s) => s.sentences)
  const s = sents.find((x) => x.id === cur)
  const q = { pos: style.pos, align: style.align, scale: style.scale, offset: style.offset }

  return (
    <div className="pane style">
      <div className="head">스타일</div>
      <div className="body">
        <div className="section">
          <h4>채널</h4>
          <div className="channels">
            {CHANNELS.map((c) => (
              <button key={c.k} className={style.channel === c.k ? 'on' : ''} title={c.d}
                onClick={() => setStyle({ channel: c.k, style: c.k === 'edge' ? 'edge' : 'clean' })}>{c.l}</button>
            ))}
          </div>
        </div>
        <div className="section">
          <h4>자막 모양</h4>
          <div className="presets">
            {(init?.styles || []).map((st) => (
              <button key={st.key} className={`preset ${style.style === st.key ? 'on' : ''}`} onClick={() => setStyle({ style: st.key })} title={st.desc}>
                <img src={api.preview(st.key, job?.id, q)} alt="" loading="lazy" />
                <span>{st.label}</span>
              </button>
            ))}
          </div>
          <div className="row">
            <div className="seg">{(['bottom', 'middle', 'top'] as const).map((p) => <button key={p} className={style.pos === p ? 'on' : ''} onClick={() => setStyle({ pos: p })}>{{ bottom: '아래', middle: '가운데', top: '위' }[p]}</button>)}</div>
            <div className="seg">{(['left', 'center', 'right'] as const).map((a) => <button key={a} className={style.align === a ? 'on' : ''} onClick={() => setStyle({ align: a })}>{{ left: '왼쪽', center: '중앙', right: '오른쪽' }[a]}</button>)}</div>
          </div>
          <label className="row small muted">크기 <input type="range" min={70} max={140} value={style.scale} onChange={(e) => setStyle({ scale: Number(e.target.value) })} /> {style.scale}%</label>
          <div className="row small muted" style={{ alignItems: 'flex-start', flexDirection: 'column', gap: 6 }}>
            <span>단어 움직임</span>
            <div className="seg wrap">
              {(Object.entries(init?.anims || {}) as [AnimKind, string][]).map(([k, d]) => (
                <button key={k} className={style.anim === k ? 'on' : ''} title={d} onClick={() => setStyle({ anim: k })}>{d.split(' — ')[0]}</button>
              ))}
            </div>
          </div>
        </div>
        <div className="section">
          <h4>이 문장</h4>
          {!s ? <div className="muted small">왼쪽 대본에서 문장을 고르세요</div> : (
            <>
              <div className="muted small">단어를 누르면 강조가 바뀌어요 (포인트색 → 크게 → 빨강 → 형광)</div>
              <div className="emph">
                {s.text.split(/\s+/).filter(Boolean).map((tk, i) => {
                  const k = s.emph[i] || null
                  return <button key={i} className={k ? 'on' : ''} onClick={() => {
                    const next = CYCLE[(CYCLE.indexOf(k) + 1) % CYCLE.length]
                    const emph = { ...s.emph }
                    if (next) emph[i] = next; else delete emph[i]
                    updateSentence(s.id, { emph })
                  }}>{tk}{k ? ` · ${{ color: '색', big: '크게', red: '빨강', marker: '형광' }[k]}` : ''}</button>
                })}
              </div>
              <label className="row small muted">효과음
                <select value={s.sfx || ''} onChange={(e) => updateSentence(s.id, { sfx: e.target.value || null })}>
                  <option value="">없음</option>
                  {Object.entries(init?.sfx || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
                {s.sfx && <button className="btn sm ghost" onClick={() => new Audio(api.sfxUrl(s.sfx!)).play()}>듣기</button>}
              </label>
              <label className="row small muted">강조 순간 확대
                <div className="seg"><button className={s.zoom ? 'on' : ''} onClick={() => updateSentence(s.id, { zoom: true })}>켜기</button><button className={!s.zoom ? 'on' : ''} onClick={() => updateSentence(s.id, { zoom: null })}>끄기</button></div>
              </label>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
