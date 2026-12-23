import { useEffect, useRef, useState } from 'react'
import { api, isTauri, listenFileDrop, pickDirectory, pickVideoNative, pickVideosNative } from '../api'
import { go, openProject, queueBatch, setAnalyze, startWithFile, startWithPath, useStore } from '../store'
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
    // 영상 하나 → 바로 분석. 여러 개(또는 폴더) → 일괄 편집
    void listenFileDrop((paths) => {
      const vids = paths.filter(isVideo)
      const dirs = paths.filter((p) => !/\.[a-z0-9]{2,5}$/i.test(p))
      if (vids.length + dirs.length > 1 || dirs.length === 1) void queueBatch(paths)
      else if (vids[0]) void startWithPath(vids[0])
    }, setOver).then((u) => (un = u))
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

  const batch = useStore((s) => s.batch)
  const pickMany = async () => {
    const ps = await pickVideosNative()
    if (ps.length) void queueBatch(ps)
  }
  const pickFolder = async () => {
    const d = await pickDirectory('영상이 들어 있는 폴더 고르기 — 안의 영상을 전부 순서대로 편집해요')
    if (d) void queueBatch([d])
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
        <div className="opts batchopts">
          <span className="muted">여러 개를 한꺼번에</span>
          {isTauri() && <button className="btn sm ghost" onClick={() => void pickMany()}>영상 여러 개 고르기</button>}
          <button className="btn sm ghost" onClick={() => void pickFolder()}>폴더째 넣기</button>
          <span className="muted">·</span>
          <button className="btn sm ghost" onClick={() => go('brand')}>브랜드 키트</button>
          {batch && batch.total > 0 && (
            <button className="btn sm ghost" onClick={() => go('batch')}>
              {batch.state === 'running' || batch.state === 'cancelling' ? `일괄 편집 중 ${batch.done + batch.failed}/${batch.total}` : `지난 일괄 편집 결과 (${batch.done}/${batch.total})`}
            </button>
          )}
        </div>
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
