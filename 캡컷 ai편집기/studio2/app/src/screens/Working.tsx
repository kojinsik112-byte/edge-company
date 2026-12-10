import { api } from '../api'
import { useStore } from '../store'
import { fmtDur } from '../timemap'

export default function Working() {
  const job = useStore((s) => s.job)
  if (!job) return null
  const lines = job.narration?.length ? job.narration : []
  return (
    <div className="working fade-in">
      <div className="col">
        <div className="poster">{job.poster ? <img src={api.media(job.poster)} alt="" /> : null}</div>
        <div className="row"><span className="chip">{fmtDur(job.duration)}</span><span className="muted small">{job.name}</span></div>
      </div>
      <div>
        <h2>{job.stage === 'rendering' ? '완성본을 만들고 있어요' : '영상을 보고 있어요'}</h2>
        <p className="muted">끝나면 편집실로 바로 넘어가요. 자리를 비우셔도 돼요.</p>
        <div className="bar"><i style={{ width: `${Math.max(2, job.progress)}%` }} /></div>
        <div className="steps">
          {job.steps.map((st) => (
            <div key={st.key} className={`step ${st.state}`}>
              <span className="dot" /> {st.label}
              {st.state === 'run' && job.detail && <span className="muted small">· {job.detail}</span>}
            </div>
          ))}
        </div>
        <div className="feed">
          {lines.slice(-6).map((l, i, a) => <div key={i} className={`line ${i === a.length - 1 ? 'last' : ''}`}>{l}</div>)}
        </div>
      </div>
    </div>
  )
}
