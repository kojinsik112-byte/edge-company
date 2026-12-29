import { cancelLookClip, currentKeep, lookKey, lookOn, makeLookClip, setLook, useStore } from '../store'
import type { Look, LookKey } from '../types'
import Slider from '../ui/Slider'

const FACE: [LookKey, string, string][] = [['smooth', '피부 결', '모공·잡티만 부드럽게'], ['white', '미백', ''], ['tone', '피부 톤 고르게', '붉은기·얼룩'], ['eyes', '눈 또렷하게', ''], ['sparkle', '눈동자 반짝임', '생동감']]
const LIGHT: [LookKey, string, string][] = [['face', '얼굴 조명', '얼굴에 부드러운 빛'], ['spot', '배경 어둡게', '얼굴에 시선 집중']]
const GRADE: [LookKey, string, string][] = [['bright', '밝기', ''], ['contrast', '대비', ''], ['warm', '색 온도', '차갑게 · 따뜻하게'], ['sat', '색 진하기', ''], ['sharp', '선명하게', '']]
const zero = (ks: LookKey[]): Look => Object.fromEntries(ks.map((k) => [k, 0]))

export default function FacePanel() {
  const cat = useStore((s) => s.init?.fx)
  const look = useStore((s) => s.extras.look)
  const faces = useStore((s) => s.faces)
  const job = useStore((s) => s.job)
  const clip = useStore((s) => s.lookClip)
  const fk = [...FACE, ...LIGHT].map((x) => x[0]), gk = GRADE.map((x) => x[0])
  const same = (v: Look, ks: LookKey[]) => ks.every((k) => (look[k] || 0) === (v[k] || 0))
  const on = lookOn(look)
  const ready = clip?.state === 'done' && clip.key === lookKey(look, job?.clean_video, currentKeep(job).length)
  const sliders = (list: [LookKey, string, string][], min = 0) => list.map(([k, l, h]) => <Slider key={k} label={l} hint={h} value={look[k] || 0} min={k === 'sharp' ? 0 : min} max={100} base={0} onChange={(v) => setLook({ [k]: v })} />)
  return (
    <>
      <div className="section">
        <h4>얼굴 보정</h4>
        <div className="seg full">{cat?.faces.map((p) => <button key={p.key} className={same(p.values, fk) ? 'on' : ''} onClick={() => setLook({ ...zero(fk), ...p.values })}>{p.label}</button>)}</div>
        {fk.some((k) => look[k]) && faces === 0 && <span className="chip warn">지금 장면에서는 얼굴을 못 찾았어요. 얼굴이 크게 나오는 장면에서 확인해 주세요</span>}
        {sliders(FACE)}
        <div className="muted small">얼굴 모양은 바꾸지 않고 피부와 빛만 다듬어요.</div>
      </div>
      <div className="section"><h4>조명</h4>{sliders(LIGHT)}</div>
      <div className="section">
        <h4>색감</h4>
        <div className="chips">{cat?.grades.map((p) => <button key={p.key} className={same(p.values, gk) ? 'on' : ''} onClick={() => setLook({ ...zero(gk), ...p.values })}>{p.label}</button>)}</div>
        {sliders(GRADE, -100)}
      </div>
      {on && <div className="section">
        <h4>움직이는 화면으로 확인</h4>
        <div className="muted small">멈춘 화면에는 바로 보여요. 재생하면서 보려면 미리보기 영상을 한 번 만들어야 해요.</div>
        {clip?.state === 'running'
          ? <div className="row"><span className="chip accent">{clip.pct}% 만드는 중</span><button className="btn sm ghost" onClick={() => void cancelLookClip()}>그만두기</button></div>
          : ready ? <span className="chip ok">준비됐어요. 재생하면 보정된 모습이 나와요</span>
            : <button className="btn" onClick={() => void makeLookClip()}>보정된 영상으로 보기</button>}
      </div>}
    </>
  )
}
