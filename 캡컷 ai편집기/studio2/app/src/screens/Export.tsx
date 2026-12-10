import { api } from '../api'
import { go, reset, setStyle, startRender, useStore } from '../store'
import { fmtDur } from '../timemap'
import type { AudioReport } from '../types'

export default function Export() {
  const job = useStore((s) => s.job)
  const style = useStore((s) => s.style)
  const sents = useStore((s) => s.sentences)
  const syncing = useStore((s) => s.syncing)
  if (!job) return null
  const off = sents.filter((s) => s.off).length
  const busy = job.stage === 'rendering'
  const done = job.stage === 'done'
  const r = job.result || {}

  return (
    <div className="export fade-in">
      <div className="col">
        <h2>{done ? '완성됐어요' : busy ? '완성본을 만들고 있어요' : '내보내기'}</h2>
        <p className="muted">{job.name} · {fmtDur(job.duration)}{off ? ` · 잘라낸 문장 ${off}개` : ''}</p>
        {!busy && !done && (
          <div className="opts">
            <label className="card opt"><span>숏츠 개수</span>
              <div className="seg">{[0, 1, 2, 3, 5].map((n) => <button key={n} className={style.shorts === n ? 'on' : ''} onClick={() => setStyle({ shorts: n })}>{n ? n : '없음'}</button>)}</div>
            </label>
            <label className="card opt"><span>숏츠에도 자막</span>
              <div className="seg"><button className={style.shorts_subs ? 'on' : ''} onClick={() => setStyle({ shorts_subs: true })}>넣기</button><button className={!style.shorts_subs ? 'on' : ''} onClick={() => setStyle({ shorts_subs: false })}>빼기</button></div>
            </label>
            <label className="card opt"><span>강조 순간 살짝 확대</span>
              <div className="seg"><button className={style.punch_zoom ? 'on' : ''} onClick={() => setStyle({ punch_zoom: true })}>켜기</button><button className={!style.punch_zoom ? 'on' : ''} onClick={() => setStyle({ punch_zoom: false })}>끄기</button></div>
            </label>
            <div className="row">
              <button className="btn big primary" onClick={() => startRender()} disabled={syncing}>{syncing ? '영상을 맞추는 중' : '완성본 만들기'}</button>
              <button className="btn ghost" onClick={() => go('room')}>편집실로</button>
            </div>
          </div>
        )}
        {busy && (
          <div>
            <div className="bar"><i style={{ width: `${Math.max(2, job.progress)}%` }} /></div>
            <div className="steps">
              {job.steps.map((st) => <div key={st.key} className={`step ${st.state}`}><span className="dot" />{st.label}{st.state === 'run' && job.detail ? <span className="muted small">· {job.detail}</span> : null}</div>)}
            </div>
            <div className="feed">{(job.narration || []).slice(-4).map((l, i, a) => <div key={i} className={`line ${i === a.length - 1 ? 'last' : ''}`}>{l}</div>)}</div>
          </div>
        )}
        {done && (
          <div className="col">
            <div className="row">
              <button className="btn primary" onClick={() => api.open(job.out_dir)}>폴더 열기</button>
              <button className="btn" onClick={() => go('room')}>다시 손보기</button>
              <button className="btn ghost" onClick={() => reset()}>새 영상</button>
            </div>
            {r.audio && <SoundReport a={r.audio} />}
            {r.meta && <textarea className="input" readOnly rows={12} value={r.meta} />}
          </div>
        )}
      </div>
      <div>
        {done && (
          <div className="results">
            {r.final && <div className="card r"><video src={api.media(r.final)} controls preload="metadata" /><div className="meta"><b>본편</b><button className="btn sm ghost" onClick={() => api.open(r.final!)}>열기</button></div></div>}
            {(r.shorts || []).map((p, i) => <div key={p} className="card r"><video src={api.media(p)} controls preload="metadata" /><div className="meta"><b>숏츠 {i + 1}</b><button className="btn sm ghost" onClick={() => api.open(p)}>열기</button></div></div>)}
            {r.thumbnail && <div className="card r"><img src={api.media(r.thumbnail)} alt="" /><div className="meta"><b>썸네일</b><button className="btn sm ghost" onClick={() => api.open(r.thumbnail!)}>열기</button></div></div>}
          </div>
        )}
        {!done && job.poster && <img src={api.media(job.poster)} alt="" style={{ width: '100%', borderRadius: 16, opacity: busy ? 0.6 : 1 }} />}
      </div>
    </div>
  )
}

/** 사운드 리포트 — 측정값 그대로 (부풀리지 않음). 기준: 효과음 10초 2개 이하 · -16 LUFS ±1 · 볼륨 튐 0건 */
function SoundReport({ a }: { a: AudioReport }) {
  const m = a.master; const j = a.jumps; const s = a.sfx; const b = a.bgm
  const lufsOk = m ? Math.abs(m.lufs - m.target) <= 1 : false
  return (
    <div className="report">
      {m && <div className={`kpi ${lufsOk ? 'ok' : 'warn'}`}><small>음량 (목표 {m.target} LUFS)</small><b>{m.lufs} LUFS</b><small>트루피크 {m.tp} dBTP · 범위 {m.lra} LU</small></div>}
      {j && <div className={`kpi ${j.jumps === 0 ? 'ok' : 'warn'}`}><small>볼륨 튐 (1초에 {j.threshold_db}dB 넘게)</small><b>{j.jumps}건</b></div>}
      {s && <div className={`kpi ${s.max_per_10s <= 2 ? 'ok' : 'warn'}`}><small>효과음 {s.real}/{s.count}개 실음원</small><b>{s.count}개</b><small>10초 최대 {s.max_per_10s}개 · 피크 {s.target_peak_db}dB</small></div>}
      {s && !s.count && <div className="kpi"><small>효과음</small><b>0개</b><small>넣을 자리가 없었어요</small></div>}
      {b ? <div className="kpi ok"><small>배경음악 더킹</small><b>{b.track.replace(/\.[^.]+$/, '')}</b><small>말할 때 {b.speech_db}dB · 쉴 때 {b.gap_db}dB · {b.fade_ms}ms</small></div>
         : <div className="kpi"><small>배경음악</small><b>없음</b><small>스타일 패널에서 고를 수 있어요</small></div>}
    </div>
  )
}
