import { useEffect, useState } from 'react'
import { canvasSize } from '../fx'
import { setCanvas, useStore } from '../store'
import type { CanvasSet } from '../types'
import Slider from '../ui/Slider'

const RATIO: [NonNullable<CanvasSet['ratio']>, string, string][] = [['src', '원본 그대로', ''], ['9:16', '세로 9:16', '릴스·쇼츠'], ['16:9', '가로 16:9', '유튜브'], ['1:1', '정사각 1:1', '피드'], ['4:5', '세로 4:5', '인스타 피드'], ['3:4', '세로 3:4', ''], ['custom', '직접 입력', '']]

export default function FramePanel() {
  const cv = useStore((s) => s.extras.canvas)
  const src = useStore((s) => s.srcDims)
  const [w, h] = canvasSize(cv, src.w || 1920, src.h || 1080)
  const [box, setBox] = useState({ w: String(cv.w || w), h: String(cv.h || h) })
  useEffect(() => { setBox({ w: String(cv.w || w), h: String(cv.h || h) }) }, [cv.w, cv.h])  // eslint-disable-line react-hooks/exhaustive-deps
  const put = () => { const c = (s: string) => Math.min(4096, Math.max(128, Math.round((Number(s) || 1080) / 2) * 2)); setCanvas({ w: c(box.w), h: c(box.h) }) }
  const changed = Math.abs(w / h - (src.w || 1) / (src.h || 1)) > 0.01
  const up = src.w > 0 && Math.min(w, h) > Math.min(src.w, src.h) * 1.05
  return (
    <>
      <div className="section">
        <h4>화면 크기 <span className="muted">{w} × {h}</span></h4>
        <div className="cards2">{RATIO.map(([k, l, d]) => <button key={k} className={`pickcard ${(cv.ratio || 'src') === k ? 'on' : ''}`} onClick={() => setCanvas(k === 'custom' ? { ratio: k, w, h } : { ratio: k })}><b>{l}</b>{d && <span>{d}</span>}</button>)}</div>
        {cv.ratio === 'custom' && <div className="wh"><label>가로<input value={box.w} inputMode="numeric" onChange={(e) => setBox({ ...box, w: e.target.value })} onBlur={put} onKeyDown={(e) => e.key === 'Enter' && put()} /></label><label>세로<input value={box.h} inputMode="numeric" onChange={(e) => setBox({ ...box, h: e.target.value })} onBlur={put} onKeyDown={(e) => e.key === 'Enter' && put()} /></label></div>}
        {(changed || (cv.zoom || 100) !== 100) && <>
          <div className="field"><span>빈 곳 채우기</span><div className="seg full">{([['cover', '꽉 차게'], ['blur', '흐린 배경'], ['white', '흰색'], ['black', '검정']] as const).map(([k, l]) => <button key={k} className={(cv.fit || 'cover') === k ? 'on' : ''} onClick={() => setCanvas({ fit: k })}>{l}</button>)}</div></div>
          <Slider label="좌우 위치" value={cv.cx ?? 50} min={0} max={100} unit="%" base={50} onChange={(v) => setCanvas({ cx: v })} />
          <Slider label="위아래 위치" value={cv.cy ?? 50} min={0} max={100} unit="%" base={50} onChange={(v) => setCanvas({ cy: v })} />
        </>}
        <Slider label="영상 확대" value={cv.zoom ?? 100} min={100} max={300} unit="%" base={100} onChange={(v) => setCanvas({ zoom: v })} />
      </div>
      <div className="section">
        <h4>화질</h4>
        {cv.ratio !== 'custom' && <div className="field"><span>해상도</span><div className="seg full">{([[0, '원본'], [1080, 'FHD'], [1440, 'QHD'], [2160, '4K']] as const).map(([k, l]) => <button key={k} className={(cv.res || 0) === k ? 'on' : ''} onClick={() => setCanvas({ res: k })}>{l}</button>)}</div></div>}
        <div className="field"><span>저장 화질</span><div className="seg full"><button className={cv.quality !== 'ultra' ? 'on' : ''} onClick={() => setCanvas({ quality: 'high' })}>고화질</button><button className={cv.quality === 'ultra' ? 'on' : ''} onClick={() => setCanvas({ quality: 'ultra' })}>초고화질</button></div></div>
        <div className="muted small">{up ? '원본보다 크게 저장하면 유튜브에서 덜 뭉개지지만, 없던 디테일이 새로 생기지는 않아요.' : '초고화질은 파일이 커지고 만드는 시간이 더 걸려요.'}</div>
      </div>
      <div className="section">
        <h4>말 속도</h4>
        <Slider label="속도" value={cv.speed ?? 1} min={0.5} max={2} step={0.05} unit="배" base={1} onChange={(v) => setCanvas({ speed: v })} />
        <div className="chips">{[0.85, 0.9, 1, 1.1, 1.2].map((v) => <button key={v} className={(cv.speed ?? 1) === v ? 'on' : ''} onClick={() => setCanvas({ speed: v })}>{v === 1 ? '원래대로' : `${v}배`}</button>)}</div>
        <div className="muted small">목소리 높이는 그대로 두고 빠르기만 바뀌어요.</div>
      </div>
    </>
  )
}
