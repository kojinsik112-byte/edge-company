import { useEffect, useState } from 'react'
import { api, bootstrapEngine, isTauri } from '../api'
import Icon from '../ui/Icon'
import { finishSetup, refreshEngine, refreshSetup, useStore } from '../store'

/**
 * 첫 실행 안내 — 설명 없이도 10분 안에 완성본이 나오게 하는 세 단계.
 *   ① 편집 엔진 준비 (설치본: 임베디드 파이썬 + 패키지, 첫 1회)   ② 음성 인식 모델 내려받기   ③ 시작
 * 모든 진행률은 실제 상태(status.json · 모델 폴더 크기)에서 온다. 가짜 진행 막대는 없다.
 */
export default function Setup() {
  const engine = useStore((s) => s.engine)
  const setup = useStore((s) => s.setup)
  const offline = useStore((s) => s.offline)
  const [model, setModel] = useState<string>('')
  const [starting, setStarting] = useState(false)

  const mode = engine?.mode || 'dev'
  const engineReady = mode === 'dev' || mode === 'ready'
  const st = engine?.status
  const cur = model || setup?.model.model || 'large-v3'
  const m = setup?.model

  // ① 엔진: 설치본이면 준비 작업을 자동으로 시작하고 1초마다 상태를 읽는다
  useEffect(() => {
    if (mode === 'needs_bootstrap' && !starting) { setStarting(true); void bootstrapEngine().then(() => refreshEngine()) }
    if (mode === 'bootstrapping' || mode === 'needs_bootstrap' || mode === 'error') { const t = window.setInterval(() => void refreshEngine(), 1000); return () => window.clearInterval(t) }
    if (mode === 'ready' && offline) { const t = window.setInterval(() => void refreshEngine(), 2000); return () => window.clearInterval(t) }
  }, [mode, offline, starting])
  // ② 모델: 내려받는 동안 2초마다 진행률
  useEffect(() => {
    if (!engineReady || offline) return
    void refreshSetup(cur)
    if (m?.running) { const t = window.setInterval(() => void refreshSetup(cur), 2000); return () => window.clearInterval(t) }
  }, [engineReady, offline, cur, m?.running])

  const step1 = !engineReady ? (mode === 'error' ? 'error' : 'run') : 'ok'
  const step2 = step1 !== 'ok' || offline ? 'wait' : m?.ready ? 'ok' : m?.running ? 'run' : m?.error ? 'error' : 'wait'
  const canStart = step1 === 'ok' && step2 === 'ok'

  return (
    <main className="setup fade-in">
      <div className="hero">
        <img src="/logo_mark.svg" alt="" />
        <h1>처음 한 번만<br />준비할게요</h1>
        <p>준비가 끝나면 영상 하나로 컷, 자막, 효과음, 숏츠, 썸네일, 업로드 문구까지 한 번에 나와요.</p>
      </div>

      <ol className="stages">
        <li className={`stage ${step1}`}>
          <div className="n">{step1 === 'ok' ? <Icon name="check" size={16} /> : 1}</div>
          <div className="body">
            <b>편집 엔진 준비</b>
            {mode === 'dev' && <span className="muted">개발 환경의 엔진을 그대로 써요</span>}
            {mode === 'ready' && <span className="muted">{offline ? '엔진을 깨우고 있어요' : '준비됐어요'}</span>}
            {(mode === 'bootstrapping' || mode === 'needs_bootstrap') && (
              <>
                <span className="muted">{st?.msg || '준비 작업을 시작하고 있어요'}</span>
                <div className="bar"><i style={{ width: `${Math.max(2, st?.pct || 0)}%` }} /></div>
                <span className="muted small">인터넷에서 편집 엔진(약 300MB{setup?.gpu || true ? ', 그래픽카드 가속 시 약 2GB 추가' : ''})을 받아요. 다른 일을 하셔도 돼요.</span>
              </>
            )}
            {mode === 'error' && (
              <>
                <span className="warn">{st?.msg || '편집 엔진을 준비하지 못했어요'}{st?.error ? ` · ${st.error}` : ''}</span>
                <span className="muted small">인터넷 연결을 확인하고 다시 시도해 주세요. 자세한 기록: {engine?.runtime_dir}\bootstrap.log</span>
                <div className="row"><button className="btn sm" onClick={() => { setStarting(true); void bootstrapEngine().then(() => refreshEngine()) }}>다시 시도</button></div>
              </>
            )}
          </div>
        </li>

        <li className={`stage ${step2}`}>
          <div className="n">{step2 === 'ok' ? <Icon name="check" size={16} /> : 2}</div>
          <div className="body">
            <b>음성 인식 모델</b>
            <span className="muted">말을 글로 받아 적는 모델이에요. 한 번 받으면 계속 써요.</span>
            {setup && (
              <div className="seg models">
                {setup.models.filter((x) => ['large-v3', 'large-v3-turbo', 'small'].includes(x.key)).map((x) => (
                  <button key={x.key} className={cur === x.key ? 'on' : ''} disabled={m?.running} onClick={() => { setModel(x.key); void refreshSetup(x.key) }}>
                    {x.label} · {x.size_mb >= 1000 ? `${(x.size_mb / 1000).toFixed(1)}GB` : `${x.size_mb}MB`}{x.ready ? ' · 받음' : ''}
                  </button>
                ))}
              </div>
            )}
            {m && !m.ready && !m.running && !m.error && engineReady && !offline && (
              <div className="row"><button className="btn sm primary" onClick={() => void api.setupModel(cur).then(() => refreshSetup(cur))}>내려받기</button>
                <span className="muted small">{setup?.gpu ? `그래픽카드 ${setup.gpu} 가속 사용` : '그래픽카드 가속 없이 동작해요 (조금 느려요)'} · 남은 공간 {setup?.disk_free_gb}GB</span></div>
            )}
            {m?.running && (<><div className="bar"><i style={{ width: `${Math.max(2, m.pct)}%` }} /></div><span className="muted small">{m.have_mb}MB / 약 {m.size_mb}MB</span></>)}
            {m?.ready && <span className="muted">{m.label} 모델이 준비됐어요{setup?.gpu ? ` · ${setup.gpu}` : ''}</span>}
            {m?.error && (<><span className="warn">{m.error}</span><div className="row"><button className="btn sm" onClick={() => void api.setupModel(cur).then(() => refreshSetup(cur))}>다시 시도</button></div></>)}
          </div>
        </li>

        <li className={`stage ${canStart ? 'ok' : 'wait'}`}>
          <div className="n">3</div>
          <div className="body">
            <b>영상을 넣으면 끝</b>
            <span className="muted">홈 화면에 영상을 끌어다 놓으면 분석 → 편집실 → 내보내기 순서로 진행돼요. 잘린 문장은 회색으로 남고 클릭 한 번에 돌아와요.</span>
            <div className="row"><button className="btn big primary" disabled={!canStart} onClick={() => void finishSetup()}>시작하기</button>
              {!isTauri() && <span className="muted small">브라우저 개발 모드</span>}</div>
          </div>
        </li>
      </ol>
    </main>
  )
}
