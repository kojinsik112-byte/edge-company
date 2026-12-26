import { useEffect, useState } from 'react'
import { api, isTauri, openUrl, pickDirectory, pickVideosNative } from '../api'
import { cancelBatch, clearBatch, clearQueue, dequeue, go, queueBatch, refreshBatch, resendBatch, startBatch, toast, useStore } from '../store'
import { fmtDur } from '../timemap'
import Icon from '../ui/Icon'
import type { BatchItem, KakaoStatus } from '../types'

const STATE: Record<BatchItem['state'], string> = {
  wait: '기다리는 중', analyzing: '영상을 보는 중', rendering: '완성본 만드는 중', done: '완성', error: '실패', skipped: '안 함',
}
const CUT: Record<string, string> = { none: '안 자르기', gentle: '가볍게', normal: '보통', strong: '세게' }

export default function Batch() {
  const batch = useStore((s) => s.batch)
  const queue = useStore((s) => s.queue)
  const style = useStore((s) => s.style)
  const analyze = useStore((s) => s.analyze)
  const init = useStore((s) => s.init)
  const [notify, setNotify] = useState(true)
  const [kakao, setKakao] = useState<KakaoStatus | null>(null)
  useEffect(() => { void refreshBatch(); void api.kakao().then(setKakao).catch(() => setKakao(null)) }, [])

  const pickMany = async () => { const ps = await pickVideosNative(); if (ps.length) void queueBatch(ps) }
  const pickFolder = async () => { const d = await pickDirectory('영상이 들어 있는 폴더 고르기'); if (d) void queueBatch([d]) }

  const running = !!batch && (batch.state === 'running' || batch.state === 'cancelling')
  const showQueue = !running && queue.length > 0
  const showResult = !showQueue && !!batch && batch.total > 0
  const total = queue.reduce((a, q) => a + q.duration, 0)
  const styleLabel = init?.styles.find((s) => s.key === style.style)?.label || style.style

  return (
    <main className="batchscreen fade-in">
      <div className="head">
        <h1>{running ? '일괄 편집 중' : showResult ? '일괄 편집 결과' : '일괄 편집'}</h1>
        <p className="sub">
          {running
            ? '영상을 순서대로 끝내고 있어요. 자리를 비우셔도 돼요. 앱 창을 닫으면 멈추니 최소화만 해 두세요.'
            : showResult ? '완성본은 바탕화면의 캡컷_완성본 폴더에 영상별로 들어 있어요.'
            : '영상을 순서대로 분석하고 완성본·숏츠·썸네일까지 만들어요. 다 끝나면 보고가 와요.'}
        </p>
      </div>

      {showQueue && (
        <>
          <div className="summary">
            <span className="chip accent">영상 {queue.length}개 · {fmtDur(total)}</span>
            <span className="chip">{style.channel === 'acro' ? '아크로' : '엣지컴퍼니'} 채널</span>
            <span className="chip">자막 {styleLabel}</span>
            <span className="chip">잘라내기 {CUT[analyze.cut]}</span>
            <span className="chip">숏츠 {style.shorts ? `${style.shorts}개` : '없음'}</span>
            {style.broll_on && style.broll_dir && <span className="chip">B롤 켬</span>}
            {style.bgm_choice && <span className="chip">배경음악</span>}
            <span className="muted small">· 지금 스타일 설정 그대로 적용돼요. 바꾸려면 영상 하나를 먼저 열어 편집실에서 고치세요.</span>
          </div>
          <ul className="items">
            {queue.map((q, i) => (
              <li key={q.src}>
                <span className="n">{i + 1}</span>
                <span className="name" title={q.src}>{q.name}</span>
                <span className="muted small">{fmtDur(q.duration)}</span>
                <button className="btn sm ghost" onClick={() => dequeue(q.src)}>빼기</button>
              </li>
            ))}
          </ul>
          <KakaoBox kakao={kakao} setKakao={setKakao} notify={notify} setNotify={setNotify} />
          <div className="actions">
            <button className="btn big primary" onClick={() => void startBatch(notify && !!kakao?.connected)}>
              {queue.length > 2 ? '밤새 돌려놓기' : '순서대로 시작'} · {queue.length}개
            </button>
            <button className="btn ghost" onClick={() => { clearQueue(); go('home') }}>취소</button>
          </div>
        </>
      )}

      {(running || showResult) && batch && (
        <>
          <div className="summary">
            <span className="chip accent">{batch.done + batch.failed}/{batch.total}</span>
            <span className="chip ok">완성 {batch.done}</span>
            {batch.failed > 0 && <span className="chip warn">실패 {batch.failed}</span>}
            <span className="chip">{fmtDur(batch.elapsed)} 지남</span>
            {batch.state === 'cancelling' && <span className="chip warn">지금 영상이 끝나면 멈춰요</span>}
            {batch.state === 'done' && batch.notify && (
              <span className={`chip ${batch.report_sent ? 'ok' : ''}`}>{batch.report_sent ? '카톡 보고 보냄' : batch.report_sent === false ? '카톡 보고 못 보냄' : ''}</span>
            )}
          </div>
          <ul className="items">
            {batch.items.map((it, i) => (
              <li key={it.src} className={it.state}>
                <span className="n">{i + 1}</span>
                {it.thumb ? <img className="th" src={api.media(it.thumb)} alt="" /> : <span className="th" />}
                <span className="name" title={it.src}>
                  {it.name}
                  <small>
                    {it.state === 'done' && it.summary && [it.summary.length, it.summary.captions ? `자막 ${it.summary.captions}` : '', it.summary.cuts ? `컷 ${it.summary.cuts}곳` : '', it.summary.shorts ? `숏츠 ${it.summary.shorts}` : '', it.summary.broll ? `B롤 ${it.summary.broll}` : ''].filter(Boolean).join(' · ')}
                    {it.state === 'error' && it.error}
                  </small>
                </span>
                <span className={`st ${it.state}`}>{STATE[it.state]}</span>
                {(it.state === 'analyzing' || it.state === 'rendering') && batch.current && (
                  <span className="prog">
                    <i style={{ width: `${Math.max(2, batch.current.progress)}%` }} />
                    <em>{batch.current.steps.find((s) => s.state === 'run')?.label || ''}{batch.current.detail ? ` · ${batch.current.detail}` : ''}</em>
                  </span>
                )}
                {it.state === 'done' && it.out_dir && <button className="btn sm ghost" onClick={() => void api.open(it.out_dir).catch(() => toast('폴더를 열지 못했어요'))}>폴더 열기</button>}
              </li>
            ))}
          </ul>
          {batch.state === 'done' && batch.report && <pre className="report">{batch.report}</pre>}
          <div className="actions">
            {running && batch.state === 'running' && <button className="btn ghost" onClick={() => void cancelBatch()}>지금 영상까지만 하고 멈추기</button>}
            {batch.state === 'done' && <button className="btn primary" onClick={() => { void clearBatch(); go('home') }}>확인</button>}
            {batch.state === 'done' && kakao?.connected && <button className="btn ghost" onClick={() => void resendBatch()}>{batch.report_sent ? '카톡 보고 다시 보내기' : '카톡으로 보고 보내기'}</button>}
            {running && <button className="btn ghost" onClick={() => go('home')}>홈으로 (계속 돌아요)</button>}
          </div>
        </>
      )}

      {!showQueue && !showResult && !running && (
        <div className="empty">
          <Icon name="films" size={40} />
          <b>아직 넣은 영상이 없어요</b>
          <p>영상 여러 개나 폴더를 넣으면 순서대로 분석하고 완성본까지 만들어요.</p>
          <div className="row">
            <button className="btn primary" onClick={() => void pickFolder()}><Icon name="folder" size={17} />폴더 고르기</button>
            {isTauri() && <button className="btn" onClick={() => void pickMany()}>영상 여러 개 고르기</button>}
          </div>
        </div>
      )}
    </main>
  )
}

/** 끝나면 카톡으로 보고 — 연결 안 돼 있으면 3단계로 연결 (REST 키 → 로그인 → 코드) */
function KakaoBox({ kakao, setKakao, notify, setNotify }: { kakao: KakaoStatus | null; setKakao: (k: KakaoStatus) => void; notify: boolean; setNotify: (v: boolean) => void }) {
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState('')
  const [code, setCode] = useState('')
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const connected = !!kakao?.connected

  const sendKey = async () => {
    setBusy(true)
    try { const r = await api.kakaoKey(key.trim()); setUrl(r.url); await openUrl(r.url) } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const sendCode = async () => {
    setBusy(true)
    try {
      const r = await api.kakaoCode(code.trim())
      setKakao(r)
      if (r.ok) { toast('카카오톡 연결됐어요'); setOpen(false); setCode('') } else toast(r.last_error || '코드가 맞지 않아요. 로그인 후 주소창의 code= 뒤를 붙여 넣어 주세요')
    } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const test = async () => {
    setBusy(true)
    try { const r = await api.kakaoTest(); setKakao(r); toast(r.ok ? '카카오톡으로 확인 메시지를 보냈어요' : r.last_error || '보내지 못했어요') } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="kakao">
      <div className="row">
        <label className="row">
          <input type="checkbox" checked={notify && connected} disabled={!connected} onChange={(e) => setNotify(e.target.checked)} />
          <span>끝나면 카카오톡으로 보고 받기 <span className="muted small">· 완성 수·실패·숏츠 수를 '나에게 보내기'로</span></span>
        </label>
        <span className="spacer" />
        {connected
          ? <><span className="chip ok">연결됨{kakao?.last_sent ? ` · 마지막 ${kakao.last_sent}` : ''}</span><button className="btn sm ghost" disabled={busy} onClick={() => void test()}>시험 전송</button><button className="btn sm ghost" disabled={busy} onClick={() => void api.kakaoDisconnect().then(setKakao)}>끊기</button></>
          : <button className="btn sm" onClick={() => setOpen((v) => !v)}>{open ? '닫기' : '카카오톡 연결'}</button>}
      </div>
      {open && !connected && (
        <ol className="steps3">
          <li>
            <span>developers.kakao.com 에서 내 앱의 <b>REST API 키</b>를 복사해 붙여 넣기 <span className="muted small">(카카오 로그인 · 동의항목 '카카오톡 메시지 전송' 켜기, Redirect URI 에 https://localhost 등록)</span></span>
            <div className="row"><input value={key} onChange={(e) => setKey(e.target.value)} placeholder="REST API 키" spellCheck={false} /><button className="btn sm" disabled={busy || key.trim().length < 16} onClick={() => void sendKey()}>로그인 창 열기</button></div>
          </li>
          <li className={url ? '' : 'dim'}>
            <span>열린 브라우저에서 카카오 로그인 → 동의 → 이동한 주소창의 <b>code=</b> 뒤 글자(또는 주소 전체)를 붙여 넣기</span>
            <div className="row"><input value={code} onChange={(e) => setCode(e.target.value)} placeholder="https://localhost/?code=…" spellCheck={false} disabled={!url} /><button className="btn sm" disabled={busy || !url || code.trim().length < 10} onClick={() => void sendCode()}>연결</button>{url && <button className="btn sm ghost" onClick={() => void openUrl(url)}>로그인 창 다시 열기</button>}</div>
          </li>
          <li className="dim"><span>연결되면 '시험 전송'으로 확인. 키와 토큰은 이 PC 안에만 저장돼요.</span></li>
        </ol>
      )}
    </div>
  )
}
