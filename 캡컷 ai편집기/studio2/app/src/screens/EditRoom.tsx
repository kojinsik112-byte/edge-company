import ScriptPanel from '../components/ScriptPanel'
import Preview from '../components/Preview'
import StylePanel from '../components/StylePanel'
import Timeline from '../components/Timeline'

export default function EditRoom() {
  return (
    <div className="room fade-in">
      <ScriptPanel />
      <Preview />
      <StylePanel />
      <Timeline />
    </div>
  )
}
