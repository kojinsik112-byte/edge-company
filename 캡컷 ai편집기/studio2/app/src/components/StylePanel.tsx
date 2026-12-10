import { api } from '../api'
import { useEffect } from 'react'
import { loadBgmTracks, setStyle, updateSentence, useStore } from '../store'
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
  const sound = useStore((x) => x.sound)
  const tracks = useStore((x) => x.bgmTracks)
  useEffect(() => { void loadBgmTracks() }, [])
  const q = { pos: style.pos, align: style.align, scale: style.scale, offset: style.offset }
  const playBgm = (choice: string) => { const u = api.bgmUrl(choice); if (u) { const a = new Audio(u); a.volume = 0.5; void a.play().catch(() => {}); setTimeout(() => a.pause(), 6000) } }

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
        <div className="section sound">
          <h4>사운드</h4>
          <div className="opt">
            <span>자동 효과음 <span className="hint">· 숫자→딩 · 반전→두둥 · 항목→뽁 · 전환→휙 · 결론→반짝 (10초에 2개까지)</span></span>
            <div className="row">
              <div className="seg"><button className={style.auto_sfx ? 'on' : ''} onClick={() => setStyle({ auto_sfx: true })}>켜기</button><button className={!style.auto_sfx ? 'on' : ''} onClick={() => setStyle({ auto_sfx: false })}>끄기</button></div>
              {sound && <span className="chip ok" style={{ height: 22 }}>{sound.count}개 · 10초 최대 {sound.max_per_10s}</span>}
            </div>
          </div>
          <div className="opt">
            <span>효과음 세기 <span className="hint">· 기준 -14dB, 목소리보다 항상 아래</span></span>
            <div className="seg">{([[-6, '작게'], [0, '보통'], [4, '크게']] as const).map(([v, l]) => <button key={v} className={style.sfx_level === v ? 'on' : ''} onClick={() => setStyle({ sfx_level: v })}>{l}</button>)}</div>
          </div>
          <div className="opt">
            <span>배경음악 <span className="hint">· 말할 때 -18dB로 내려가고 쉴 때 -8dB로 올라와요 (300ms)</span></span>
            <div className="row">
              <select value={style.bgm_choice} onChange={(e) => setStyle({ bgm_choice: e.target.value })}>
                <option value="">없음</option>
                {tracks.map((t) => <option key={t.name} value={`file:${t.name}`}>{t.note || t.title}</option>)}
                {Object.entries(init?.bgm_moods || {}).map(([k, l]) => <option key={k} value={`mood:${k}`}>{l} (엔진 합성)</option>)}
              </select>
              {style.bgm_choice && <button className="btn sm ghost" onClick={() => playBgm(style.bgm_choice)}>듣기</button>}
            </div>
            {style.bgm_choice && (
              <div className="seg">{([[-4, '조용히'], [0, '보통'], [3, '크게']] as const).map(([v, l]) => <button key={v} className={style.bgm_level === v ? 'on' : ''} onClick={() => setStyle({ bgm_level: v })}>{l}</button>)}</div>
            )}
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
