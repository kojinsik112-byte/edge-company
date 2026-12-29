import { useEffect, useState } from 'react'
import { installUpdate, restartEngine } from './api'
import { boot, go, redo, reset, undo, setUpdatePct, toast, useStore, type Screen } from './store'
import Setup from './screens/Setup'
import Home from './screens/Home'
import Working from './screens/Working'
import EditRoom from './screens/EditRoom'
import Export from './screens/Export'
import Batch from './screens/Batch'
import BrandKit from './screens/BrandKit'
import Sidebar from './components/Sidebar'
import DialogHost from './ui/dialog'
import Icon from './ui/Icon'
import WindowControls from './ui/WindowControls'

const FLOW: { k: Screen; l: string }[] = [{ k: 'working', l: '분석' }, { k: 'room', l: '편집' }, { k: 'export', l: '내보내기' }]

export default function App() {
  const screen = useStore((s) => s.screen)
  const job = useStore((s) => s.job)
  const offline = useStore((s) => s.offline)
  const toastMsg = useStore((s) => s.toast)
  const syncing = useStore((s) => s.syncing)
  const offlineSince = useStore((s) => s.offlineSince)
  const update = useStore((s) => s.update)
  const updatePct = useStore((s) => s.updatePct)
  const canUndo = useStore((s) => s.canUndo)
  const canRedo = useStore((s) => s.canRedo)
  const savedAt = useStore((s) => s.savedAt)
  const [now, setNow] = useState(Date.now())
  useEffect(() => { void boot() }, [])
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t) }, [])
  // 엔진이 15초 넘게 답이 없으면 — 다시 시작 버튼 (설치본에서만 의미 있음)
  const stuck = offline && offlineSince > 0 && now - offlineSince > 15000 && screen !== 'setup'
  const step = FLOW.findIndex((f) => f.k === screen)
  const inFlow = step >= 0 && !!job
  const busy = job?.stage === 'analyzing' || job?.stage === 'rendering'
  const status = stuck ? '' : offline && inFlow ? '편집 엔진을 다시 연결하는 중' : syncing ? '영상을 다시 맞추는 중' : ''

  return (
    <div className="app">
      <header className="topbar" data-tauri-drag-region>
        <button className="brand" onClick={() => (screen === 'home' || screen === 'setup' ? undefined : reset())} title="홈으로">
          <img src="/logo_mark.svg" alt="" /><b>엣지 스튜디오</b>
        </button>
        {inFlow && (
          <>
            <span className="jobname" title={job.name}>{job.name}</span>
            <ol className="flow">
              {FLOW.map((f, i) => (
                <li key={f.k} className={i === step ? 'on' : i < step ? 'past' : ''}>
                  <button disabled={i === step || busy || f.k === 'working' || (f.k === 'export' && syncing)} onClick={() => go(f.k)}>{f.l}</button>
                  {i < 2 && <Icon name="right" size={14} />}
                </li>
              ))}
            </ol>
          </>
        )}
        <div className="fill" data-tauri-drag-region />
        {status && <span className="status"><i className="spin" />{status}</span>}
        {stuck && <button className="btn sm warnbtn" onClick={() => { void restartEngine(); toast('편집 엔진을 다시 시작했어요') }}><Icon name="alert" size={15} />편집 엔진이 응답하지 않아요 · 다시 시작</button>}
        {update && updatePct < 0 && (
          <button className="btn sm" onClick={() => { setUpdatePct(0); installUpdate(setUpdatePct).catch(() => { setUpdatePct(-1); toast('업데이트를 받지 못했어요. 나중에 다시 시도해 주세요') }) }}>새 버전 {update.version} 설치</button>
        )}
        {updatePct >= 0 && <span className="status">업데이트 받는 중 {updatePct}%</span>}
        {screen === 'room' && <div className="hist">
          {savedAt && <span className="muted small">{savedAt} 자동 저장됨</span>}
          <button aria-label="되돌리기" title="되돌리기 (Ctrl+Z)" disabled={!canUndo} onClick={undo}><Icon name="undo" size={18} /></button>
          <button aria-label="다시 하기" title="다시 하기 (Ctrl+Y)" disabled={!canRedo} onClick={redo}><Icon name="redo" size={18} /></button>
        </div>}
        {screen === 'room' && <button className="btn sm primary" onClick={() => go('export')} disabled={syncing}><Icon name="export" size={16} />내보내기</button>}
        <WindowControls />
      </header>
      <div className="shell">
        {(screen === 'home' || screen === 'batch' || screen === 'brand') && <Sidebar />}
        {screen === 'setup' && <Setup />}
        {screen === 'home' && <Home />}
        {screen === 'working' && <Working />}
        {screen === 'room' && <EditRoom />}
        {screen === 'export' && <Export />}
        {screen === 'batch' && <Batch />}
        {screen === 'brand' && <BrandKit />}
      </div>
      {toastMsg && <div className="toast" role="status">{toastMsg}</div>}
      <DialogHost />
    </div>
  )
}
