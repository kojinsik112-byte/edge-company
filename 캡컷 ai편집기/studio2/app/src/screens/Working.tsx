import { api } from '../api'
import Progress from '../components/Progress'
import { useStore } from '../store'
import { fmtDur } from '../timemap'
import Icon from '../ui/Icon'

export default function Working() {
  const job = useStore((s) => s.job)
  if (!job) return null
  return (
    <main className="working fade-in">
      <div className="poster">
        {job.poster ? <img src={api.media(job.poster)} alt="" /> : <Icon name="film" size={40} />}
        <span className="len">{fmtDur(job.duration)}</span>
      </div>
      <div>
        <h1>{job.stage === 'rendering' ? '완성본을 만들고 있어요' : '영상을 보고 있어요'}</h1>
        <p className="sub">끝나면 편집실로 바로 넘어가요. 자리를 비우셔도 돼요.</p>
        <Progress job={job} lines={5} />
      </div>
    </main>
  )
}
