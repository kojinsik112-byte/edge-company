import { useEffect } from 'react'
import { loadFaces, setLook, useStore } from '../store'
import type { Look, LookKey } from '../types'
import Slider from '../ui/Slider'

const FACE: [LookKey, string, string][] = [['smooth', '피부 결', '모공·잡티만 부드럽게'], ['white', '미백', ''], ['tone', '피부 톤 고르게', '붉은기·얼룩'], ['eyes', '눈 또렷하게', ''], ['sparkle', '눈동자 반짝임', '생동감']]
const LIGHT: [LookKey, string, string][] = [['face', '얼굴 조명', '얼굴에 부드러운 빛'], ['spot', '배경 어둡게', '얼굴과 가운데에 시선 집중']]
const GRADE: [LookKey, string, string][] = [['bright', '밝기', ''], ['contrast', '대비', ''], ['warm', '색 온도', '차갑게 · 따뜻하게'], ['sat', '색 진하기', ''], ['sharp', '선명하게', '']]
const zero = (ks: LookKey[]): Look => Object.fromEntries(ks.map((k) => [k, 0]))

export default function FacePanel() {
  const cat = useStore((s) => s.init?.fx)
  const look = useStore((s) => s.extras.look)
  const faces = useStore((s) => s.faces)
  const scan = useStore((s) => s.faceScan)
  const jobId = useStore((s) => s.job?.id)
  // 보정 탭을 열면 얼굴 자리를 미리 찾아 둔다 → 슬라이더를 움직이는 순간 바로 보인다
  useEffect(() => { if (!scan) void loadFaces() }, [jobId, scan])
  const fk = [...FACE, ...LIGHT].map((x) => x[0]), gk = GRADE.map((x) => x[0])
  const same = (v: Look, ks: LookKey[]) => ks.every((k) => (look[k] || 0) === (v[k] || 0))
  const sliders = (list: [LookKey, string, string][], min = 0) => list.map(([k, l, h]) => <Slider key={k} label={l} hint={h} value={look[k] || 0} min={k === 'sharp' ? 0 : min} max={100} base={0} onChange={(v) => setLook({ [k]: v })} />)
  return (
    <>
      <div className="section">
        <h4>얼굴 보정</h4>
        <div className="seg full">{cat?.faces.map((p) => <button key={p.key} className={same(p.values, fk) ? 'on' : ''} onClick={() => setLook({ ...zero(fk), ...p.values })}>{p.label}</button>)}</div>
        {scan?.state === 'running' && <span className="chip accent">얼굴 위치 찾는 중 {scan.pct || 0}% · 색감은 바로 보여요</span>}
        {scan?.state !== 'running' && FACE.some(([k]) => look[k]) && faces === 0 && <span className="chip warn">지금 장면에는 얼굴이 없어요. 얼굴이 나오는 장면에서 보여요</span>}
        {sliders(FACE)}
        <div className="muted small">움직이는 대로 바로 보여요. 재생 중에도 그대로예요. 얼굴 모양은 바꾸지 않고 피부와 빛만 다듬어요.</div>
      </div>
      <div className="section"><h4>조명</h4>{sliders(LIGHT)}</div>
      <div className="section">
        <h4>색감</h4>
        <div className="chips">{cat?.grades.map((p) => <button key={p.key} className={same(p.values, gk) ? 'on' : ''} onClick={() => setLook({ ...zero(gk), ...p.values })}>{p.label}</button>)}</div>
        {sliders(GRADE, -100)}
      </div>
    </>
  )
}
