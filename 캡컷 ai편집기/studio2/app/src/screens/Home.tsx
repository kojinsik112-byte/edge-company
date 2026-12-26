import { useEffect, useRef, useState } from 'react'
import { api, isTauri, listenFileDrop, pickDirectory, pickVideoNative, pickVideosNative } from '../api'
import CutStrip from '../components/CutStrip'
import { go, loadBrands, openProject, queueBatch, setAnalyze, setStyle, startWithFile, startWithPath, useStore } from '../store'
import Icon from '../ui/Icon'
import type { CutLevel } from '../types'

const CUTS: { k: CutLevel; l: string; d: string }[] = [
  { k: 'none', l: '안 자르기', d: '원본 길이 그대로, 자막과 효과음만 넣어요' },
  { k: 'gentle', l: '가볍게', d: '무음과 추임새만 빼요' },
  { k: 'normal', l: '보통', d: '더듬은 말과 같은 말 반복까지 빼요' },
  { k: 'strong', l: '세게', d: '잡담까지 빼서 밀도를 높여요' },
]

export default function Home() {
  const init = useStore((s) => s.init)
  const analyze = useStore((s) => s.analyze)
  const style = useStore((s) => s.style)
  const channels = useStore((s) => s.channels)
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

  useEffect(() => { if (init) void loadBrands() }, [init === null])  // eslint-disable-line react-hooks/exhaustive-deps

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

  const cut = CUTS.find((c) => c.k === analyze.cut) || CUTS[2]
  const projects = init?.projects || []
  const batchOn = batch && (batch.state === 'running' || batch.state === 'cancelling')

  return (
    <main className="home fade-in">
      <div className="maker">
        <section
          className={`dropzone ${over ? 'over' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true) }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f && !isTauri()) void startWithFile(f) }}
        >
          <div className="lead">
            <h1>{over ? '여기에 놓으세요' : <>찍은 그대로<br />넣어 주세요</>}</h1>
            <p>컷, 자막, 효과음, 숏츠, 썸네일까지 한 번에 만들어 드려요.</p>
            <div className="row">
              <button className="btn big primary" onClick={pick} disabled={!init}><Icon name="film" size={20} />영상 고르기</button>
              <span className="muted">또는 이 화면에 끌어다 놓기</span>
            </div>
          </div>
          <CutStrip cut={analyze.cut} />
          <p className="cutnote"><b>{cut.l}</b>{cut.d}<span>예시 그림</span></p>
          <input ref={fileRef} type="file" accept="video/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void startWithFile(f) }} />
        </section>

        <aside className="prefs">
          <div className="pref">
            <h2>잘라내기</h2>
            <div className="seg full" role="group" aria-label="잘라내기 세기">
              {CUTS.map((c) => <button key={c.k} className={analyze.cut === c.k ? 'on' : ''} aria-pressed={analyze.cut === c.k} title={c.d} onClick={() => setAnalyze({ cut: c.k })}>{c.l}</button>)}
            </div>
          </div>
          <div className="pref grow">
            <h2>자막 모양</h2>
            <div className="looks">
              {init ? init.styles.map((st) => (
                <button key={st.key} className={style.style === st.key ? 'on' : ''} aria-pressed={style.style === st.key} title={st.desc} onClick={() => setStyle({ style: st.key })}>
                  <span className="shot"><img src={api.preview(st.key, undefined, { pos: 'middle', align: 'center', scale: 100, offset: 0 })} alt="" loading="lazy" /></span>
                  {st.label}
                </button>
              )) : Array.from({ length: 6 }, (_, i) => <span key={i} className="skel" />)}
            </div>
          </div>
          <div className="pref">
            <h2>채널</h2>
            <div className="chans">
              {channels.map((c) => <button key={c.key} className={style.channel === c.key ? 'on' : ''} aria-pressed={style.channel === c.key} onClick={() => setStyle({ channel: c.key, style: c.style })}><i style={{ background: c.accent }} />{c.name}</button>)}
              {!channels.length && <span className="skel line" />}
            </div>
          </div>
        </aside>
      </div>

      <section className="many">
        <Icon name="films" size={22} />
        <div><b>영상이 여러 개인가요?</b><span>한꺼번에 넣으면 순서대로 끝내고 보고해 드려요.</span></div>
        {batch && batch.total > 0 && <button className="btn sm ghost" onClick={() => go('batch')}>{batchOn ? `일괄 편집 중 ${batch.done + batch.failed}/${batch.total}` : `지난 결과 ${batch.done}/${batch.total}`}</button>}
        {isTauri() && <button className="btn sm" disabled={!init} onClick={() => void pickMany()}>여러 개 고르기</button>}
        <button className="btn sm" disabled={!init} onClick={() => void pickFolder()}><Icon name="folder" size={16} />폴더째 넣기</button>
      </section>

      {projects.length > 0 && (
        <section className="recent">
          <h2>최근 작업</h2>
          <div className="grid">
            {projects.slice(0, 8).map((p) => (
              <button key={p.dir} className="pcard" onClick={() => openProject(p.dir)}>
                <div className="thumb">{p.thumb ? <img src={api.media(p.thumb)} alt="" loading="lazy" /> : <Icon name="film" size={26} />}</div>
                <b title={p.name}>{p.name.replace(/_/g, ' ')}</b>
                <span><i className={`lamp ${p.done ? 'ok' : 'mid'}`} />{p.done ? '완성' : '편집 중'}<time>{p.saved}</time></span>
              </button>
            ))}
          </div>
        </section>
      )}
    </main>
  )
}

const isVideo = (p: string) => /\.(mp4|mov|mkv|avi|webm|m4v)$/i.test(p)
