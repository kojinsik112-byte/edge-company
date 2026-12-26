import { isTauri } from '../api'
import Icon from './Icon'

/** 창 조절 — 설치본은 윈도우 기본 제목줄 대신 앱 상단바를 쓴다 (tauri.conf.json decorations:false) */
export default function WindowControls() {
  if (!isTauri()) return null
  const act = async (k: 'minimize' | 'toggleMaximize' | 'close') => {
    const { getCurrentWindow } = await import('@tauri-apps/api/window')
    await getCurrentWindow()[k]()
  }
  return (
    <div className="winctl">
      <button aria-label="최소화" onClick={() => void act('minimize')}><Icon name="min" size={16} /></button>
      <button aria-label="최대화" onClick={() => void act('toggleMaximize')}><Icon name="max" size={14} /></button>
      <button aria-label="닫기" className="x" onClick={() => void act('close')}><Icon name="close" size={16} /></button>
    </div>
  )
}
