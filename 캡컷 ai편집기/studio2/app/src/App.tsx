import { useEffect } from 'react'
import { boot, go, reset, useStore } from './store'
import Home from './screens/Home'
import Working from './screens/Working'
import EditRoom from './screens/EditRoom'
import Export from './screens/Export'

const CRUMB: Record<string, string> = { home: '홈', working: '분석', room: '편집실', export: '내보내기' }

export default function App() {
  const screen = useStore((s) => s.screen)
  const job = useStore((s) => s.job)
  const offline = useStore((s) => s.offline)
  const toastMsg = useStore((s) => s.toast)
  const syncing = useStore((s) => s.syncing)
  useEffect(() => { void boot() }, [])

  return (
    <div className="app">
      <div className="titlebar">
        <button className="brand" onClick={() => (screen === 'home' ? undefined : reset())} title="홈으로">
          <img src="/logo_mark_white.png" alt="" /> 엣지 스튜디오
        </button>
        <div className="crumbs">
          {job && <><span>›</span><b>{job.name}</b></>}
          {screen !== 'home' && <><span>›</span><span>{CRUMB[screen]}</span></>}
        </div>
        <div className="spacer" />
        {screen === 'room' && (
          <button className="btn primary sm" onClick={() => go('export')} disabled={syncing}>내보내기</button>
        )}
        <span className="status">{offline ? '편집 엔진을 깨우는 중' : syncing ? '영상을 다시 자르는 중' : ''}</span>
      </div>
      {screen === 'home' && <Home />}
      {screen === 'working' && <Working />}
      {screen === 'room' && <EditRoom />}
      {screen === 'export' && <Export />}
      {toastMsg && <div className="toast">{toastMsg}</div>}
    </div>
  )
}
