import { go, reset, useStore, type Screen } from '../store'
import Icon from '../ui/Icon'

const NAV: { k: Screen; l: string; i: string }[] = [
  { k: 'home', l: '홈', i: 'home' }, { k: 'batch', l: '일괄 편집', i: 'stack' }, { k: 'brand', l: '브랜드 키트', i: 'brand' },
]

export default function Sidebar() {
  const screen = useStore((s) => s.screen)
  const offline = useStore((s) => s.offline)
  const init = useStore((s) => s.init)
  const setup = useStore((s) => s.setup)
  const batch = useStore((s) => s.batch)
  const running = !!batch && (batch.state === 'running' || batch.state === 'cancelling')
  const ready = !!init && !offline
  const gpu = setup?.gpu?.replace(/^NVIDIA\s+(GeForce\s+)?/i, '')
  return (
    <nav className="side" aria-label="메뉴">
      {NAV.map((n) => (
        <button key={n.k} className={screen === n.k ? 'on' : ''} aria-current={screen === n.k ? 'page' : undefined} onClick={() => { if (screen !== n.k) { if (n.k === 'home') reset(); else go(n.k) } }}>
          <Icon name={n.i} />{n.l}
          {n.k === 'batch' && running && <em>{batch.done + batch.failed}/{batch.total}</em>}
        </button>
      ))}
      <div className="engine">
        <span className={`lamp ${ready ? 'ok' : ''}`} />
        <div><b>{ready ? '편집 엔진 준비됨' : '편집 엔진 켜는 중'}</b><small>{ready ? (gpu ? `${gpu} 가속` : '이 PC에서 처리') : '잠시만 기다려 주세요'}</small></div>
      </div>
      <small className="ver">엣지 스튜디오 {__APP_VERSION__}</small>
    </nav>
  )
}
