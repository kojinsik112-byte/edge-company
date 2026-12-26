import Icon from '../ui/Icon'
import type { Job } from '../types'

/** 진행률 + 단계 목록 + 방금 한 일 (분석·내보내기 공용). 숫자는 엔진이 보낸 값 그대로. */
export default function Progress({ job, lines }: { job: Job; lines: number }) {
  return (
    <div className="progress">
      <div className="pct"><b>{Math.round(job.progress)}</b><span>%</span><em>{[job.steps.find((s) => s.state === 'run')?.label, job.detail].filter(Boolean).join(' · ')}</em></div>
      <div className="bar" role="progressbar" aria-valuenow={Math.round(job.progress)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${Math.max(1, job.progress)}%` }} /></div>
      <ol className="steps">
        {job.steps.map((st) => <li key={st.key} className={`step ${st.state}`}><span className="dot">{st.state === 'done' && <Icon name="check" size={13} />}</span>{st.label}</li>)}
      </ol>
      <div className="feed">{(job.narration || []).slice(-lines).map((l, i, a) => <p key={`${i}-${l}`} className={i === a.length - 1 ? 'last' : ''}>{l}</p>)}</div>
    </div>
  )
}
