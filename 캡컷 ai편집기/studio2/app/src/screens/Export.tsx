import { useState } from 'react'
import { api } from '../api'
import { go, reset, setStyle, startRender, toast, useStore } from '../store'
import { fmtDur } from '../timemap'
import Progress from '../components/Progress'
import Icon from '../ui/Icon'
import type { AudioReport, ShortInfo, UploadInfo } from '../types'

const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`
async function copy(text: string, what: string) {
  try { await navigator.clipboard.writeText(text); toast(`${what} 복사했어요`) } catch { toast('복사하지 못했어요') }
}

export default function Export() {
  const job = useStore((s) => s.job)
  const style = useStore((s) => s.style)
  const sents = useStore((s) => s.sentences)
  const syncing = useStore((s) => s.syncing)
  const [remake, setRemake] = useState(false)
  const channels = useStore((s) => s.channels)
  if (!job) return null
  const off = sents.filter((s) => s.off).length
  const busy = job.stage === 'rendering'
  const r = job.result || {}
  // 완성된 프로젝트를 다시 열어도 지난 결과(본편·숏츠·썸네일·업로드 정보)가 바로 보인다. '다시 만들기'를 누르면 옵션으로.
  const done = !remake && (job.stage === 'done' || (job.stage === 'review' && !!r.final))
  const poster = job.poster || r.thumbnails?.[0] || r.thumbnail
  const ch = channels.find((c) => c.key === style.channel)

  return (
    <main className={`export fade-in ${done ? 'is-done' : ''}`}>
      <div className="col">
        <h1>{done ? '완성됐어요' : busy ? '완성본을 만들고 있어요' : '내보내기'}</h1>
        <p className="sub">{job.name} · {fmtDur(job.duration)}{off ? ` · 잘라낸 문장 ${off}개` : ''}</p>
        {!busy && !done && (
          <div className="opts">
            <div className="opt"><span>채널</span>
              <div className="seg">{(channels.length ? channels : [{ key: 'edge', name: '엣지컴퍼니' }, { key: 'acro', name: '아크로 ARCO' }]).map((c) => <button key={c.key} className={style.channel === c.key ? 'on' : ''} onClick={() => setStyle({ channel: c.key as 'edge' | 'acro' })}>{c.name}</button>)}</div>
            </div>
            {ch && <p className="muted small" style={{ margin: 0 }}>{ch.note} · 썸네일 라벨 {ch.chip} · 기본 태그 {ch.tags.map((t) => `#${t}`).join(' ')}</p>}
            <div className="opt"><span>숏츠 개수</span>
              <div className="seg">{[0, 1, 2, 3, 5].map((n) => <button key={n} className={style.shorts === n ? 'on' : ''} onClick={() => setStyle({ shorts: n })}>{n ? n : '없음'}</button>)}</div>
            </div>
            <div className="opt"><span>숏츠에도 자막</span>
              <div className="seg"><button className={style.shorts_subs ? 'on' : ''} onClick={() => setStyle({ shorts_subs: true })}>넣기</button><button className={!style.shorts_subs ? 'on' : ''} onClick={() => setStyle({ shorts_subs: false })}>빼기</button></div>
            </div>
            <div className="opt"><span>강조 순간 살짝 확대</span>
              <div className="seg"><button className={style.punch_zoom ? 'on' : ''} onClick={() => setStyle({ punch_zoom: true })}>켜기</button><button className={!style.punch_zoom ? 'on' : ''} onClick={() => setStyle({ punch_zoom: false })}>끄기</button></div>
            </div>
            <div className="row go">
              <button className="btn big primary" onClick={() => { setRemake(false); void startRender() }} disabled={syncing}>{syncing ? '영상을 맞추는 중' : '완성본 만들기'}</button>
              <button className="btn ghost" onClick={() => go('room')}>편집실로</button>
            </div>
          </div>
        )}
        {busy && <Progress job={job} lines={4} />}
        {done && (
          <div className="col">
            <div className="row">
              <button className="btn primary" onClick={() => api.open(r.final || r.deliver_dir || job.out_dir)}><Icon name="folder" size={17} />완성본 폴더 열기</button>
              <button className="btn" onClick={() => go('room')}>다시 손보기</button>
              <button className="btn" onClick={() => setRemake(true)}>다시 만들기</button>
              <button className="btn ghost" onClick={() => reset()}>새 영상</button>
            </div>
            {r.final && (
              <p className="muted small" style={{ margin: 0 }}>
                바탕화면 › 캡컷_완성본 › <b>{r.final.split(/[\\/]/).pop()}</b>
                {r.extras_dir ? <> · 숏츠·썸네일·업로드 정보는 옆의 <b>{r.extras_dir.split(/[\\/]/).pop()}</b> 폴더</> : null}
              </p>
            )}
            {r.upload ? <Upload u={r.upload} /> : r.meta ? <textarea className="input" readOnly rows={12} value={r.meta} /> : null}
            {r.audio && <SoundReport a={r.audio} />}
          </div>
        )}
      </div>
      <div>
        {done && (
          <div className="results">
            {r.final && <div className="r final"><video src={api.media(r.final)} controls preload="metadata" /><div className="meta"><b>본편</b><button className="btn sm ghost" onClick={() => api.open(r.final!)}>열기</button></div></div>}
            {(r.shorts || []).map((p, i) => { const info: ShortInfo | undefined = (r.shorts_info || [])[i]; return (
              <div key={p} className="r short"><video src={api.media(p)} controls preload="metadata" />
                <div className="meta"><div><b>숏츠 {i + 1}</b>{info && <small className="muted"> · {mmss(info.start)}~{mmss(info.end)} · {Math.round(info.duration)}초{info.why.length ? ` · ${info.why.join('·')}` : ''}</small>}{info?.hook && <div className="hook">“{info.hook}”</div>}</div><button className="btn sm ghost" onClick={() => api.open(p)}>열기</button></div>
              </div>) })}
            {(r.thumbnails && r.thumbnails.length ? r.thumbnails : r.thumbnail ? [r.thumbnail] : []).map((t, i) => (
              <div key={t} className="card r"><img src={api.media(t)} alt="" /><div className="meta"><b>썸네일 {'ABC'[i] || i + 1}안</b><button className="btn sm ghost" onClick={() => api.open(t)}>열기</button></div></div>
            ))}
          </div>
        )}
        {!done && poster && <div className="poster"><img src={api.media(poster)} alt="" /><span className="len">{fmtDur(job.duration)}</span></div>}
      </div>
    </main>
  )
}

/** 업로드 정보 — 제목 5안·설명·태그. 클릭 한 번에 복사 (유튜브 업로드 화면에 그대로 붙여넣기) */
function Upload({ u }: { u: UploadInfo }) {
  return (
    <div className="upload">
      <div className="sec"><b>제목 후보</b><small className="muted">클릭하면 복사</small></div>
      <div className="titles">{u.titles.map((t, i) => <button key={i} className="title" onClick={() => copy(t, '제목')}><span className="n">{i + 1}</span><span className="tx">{t}</span><Icon name="copy" size={15} /></button>)}</div>
      <div className="sec"><b>설명란</b><button className="btn sm ghost" onClick={() => copy(u.description, '설명')}><Icon name="copy" size={15} />복사</button></div>
      <pre className="desc">{u.description}</pre>
      <div className="sec"><b>태그</b><button className="btn sm ghost" onClick={() => copy(u.tags.join(', '), '태그')}><Icon name="copy" size={15} />복사</button></div>
      <div className="tags">{u.tags.map((t) => <span key={t} className="tag">{t}</span>)}</div>
    </div>
  )
}

/** 사운드 리포트 — 측정값 그대로 (부풀리지 않음). 기준: 효과음 10초 2개 이하 · -16 LUFS ±1 · 볼륨 튐 0건 */
function SoundReport({ a }: { a: AudioReport }) {
  const m = a.master; const j = a.jumps; const s = a.sfx; const b = a.bgm
  const lufsOk = m ? Math.abs(m.lufs - m.target) <= 1 : false
  return (
    <div className="report">
      {m && <div className={`kpi ${lufsOk ? 'ok' : 'warn'}`}><small>음량 (목표 {m.target} LUFS)</small><b>{m.lufs} LUFS</b><small>트루피크 {m.tp} dBTP · 범위 {m.lra} LU</small></div>}
      {j && <div className={`kpi ${j.jumps === 0 ? 'ok' : 'warn'}`}><small>볼륨 튐 (1초에 {j.threshold_db}dB 넘게)</small><b>{j.jumps}건</b></div>}
      {s && <div className={`kpi ${s.max_per_10s <= 2 ? 'ok' : 'warn'}`}><small>효과음 {s.real}/{s.count}개 실음원</small><b>{s.count}개</b><small>10초 최대 {s.max_per_10s}개 · 피크 {s.target_peak_db}dB</small></div>}
      {s && !s.count && <div className="kpi"><small>효과음</small><b>0개</b><small>넣을 자리가 없었어요</small></div>}
      {b ? <div className="kpi ok"><small>배경음악 더킹</small><b>{b.track.replace(/\.[^.]+$/, '')}</b><small>말할 때 {b.speech_db}dB · 쉴 때 {b.gap_db}dB · {b.fade_ms}ms</small></div>
         : <div className="kpi"><small>배경음악</small><b>없음</b><small>편집실 '소리'에서 고를 수 있어요</small></div>}
    </div>
  )
}
