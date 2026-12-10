import { useEffect, useRef, useState } from 'react'
import { api, isTauri, listenFileDrop, pickVideoNative } from '../api'
import { openProject, setAnalyze, startWithFile, startWithPath, useStore } from '../store'
import type { CutLevel } from '../types'

const CUTS: { k: CutLevel; l: string; d: string }[] = [
  { k: 'none', l: '안 자르기', d: '자막·효과음만 넣어요' },
  { k: 'gentle', l: '가볍게', d: '무음·추임새만 정리해요' },
  { k: 'normal', l: '보통', d: '무음·추임새·더듬·같은 말 반복까지 정리해요' },
  { k: 'strong', l: '세게', d: '잡담(네·그렇죠·음 그니까)까지 잘라 밀도를 높여요' },
]

export default function Home() {
  const init = useStore((s) => s.init)
  const analyze = useStore((s) => s.analyze)
  const [over, setOver] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let un: (() => void) | undefined
    void listenFileDrop((paths) => { const p = paths.find(isVideo); if (p) void startWithPath(p) }, setOver).then((u) => (un = u))
    return () => un?.()
  }, [])

  const pick = async () => {
    if (isTauri()) { const p = await pickVideoNative(); if (p) void startWithPath(p); return }
    // 브라우저 개발 모드: 파이썬 쪽 파일 고르기 창
    try {
      const r = await api.pick()
      if ('cancelled' in r) return
      void startWithPath((r as { path?: string }).path || '')
    } catch { fileRef.current?.click() }
  }

  return (
    <div className="home fade-in">
      <div
        className={`dropzone ${over ? 'over' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f && !isTauri()) void startWithFile(f) }}
      >
        <div className="orb">▶</div>
        <h1>영상을 여기에 놓으세요</h1>
        <p>컷 · 자막 · 효과음 · 숏츠 · 썸네일까지 한 번에 만들어 드려요</p>
        <div className="opts">
          <button className="btn" onClick={pick}>영상 고르기</button>
          <span className="muted">잘라내기</span>
          <div className="seg">
            {CUTS.map((c) => (
              <button key={c.k} className={analyze.cut === c.k ? 'on' : ''} title={c.d} onClick={() => setAnalyze({ cut: c.k })}>{c.l}</button>
            ))}
          </div>
        </div>
        <input ref={fileRef} type="file" accept="video/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void startWithFile(f) }} />
      </div>

      {init && init.projects.length > 0 && (
        <div className="recent">
          <h3>최근 작업</h3>
          <div className="grid">
            {init.projects.slice(0, 8).map((p) => (
              <button key={p.dir} className="pcard" onClick={() => openProject(p.dir)}>
                <div className="thumb">{p.thumb ? <img src={api.media(p.thumb)} alt="" /> : '영상'}</div>
                <div className="meta">
                  <b>{p.name}</b>
                  <span className="muted small">{p.saved} {p.done ? '· 완성' : '· 편집 중'}</span>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

const isVideo = (p: string) => /\.(mp4|mov|mkv|avi|webm|m4v)$/i.test(p)
