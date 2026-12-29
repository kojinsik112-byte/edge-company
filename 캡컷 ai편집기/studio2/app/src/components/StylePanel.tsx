import { api, pickDirectory } from '../api'
import { useEffect, useRef, useState } from 'react'
import { captionsFromSentences } from '../timemap'
import { currentKeep, go, loadBgmTracks, restoreBleep, mergeSentence, restoreCards, scanBroll, setSentenceTime, setTab, splitSentence, type Tab, setBleepWords, setChapterTitle, setStyle, setTime, setTransEdit, startPrivacyScan, startTranslate, toggleBleepHit, toggleBrollCue, toggleCard, togglePrivacyTrack, updateSentence, useStore } from '../store'
import { canvasSize } from '../fx'
import type { AnimKind, EmphKind } from '../types'
import Icon from '../ui/Icon'
import Slider from '../ui/Slider'
import AddPanel, { SfxSelect } from './AddPanel'
import FacePanel from './FacePanel'
import FramePanel from './FramePanel'

const TABS: { k: Tab; l: string; i: string }[] = [{ k: 'look', l: '자막', i: 'text' }, { k: 'line', l: '이 문장', i: 'spark' }, { k: 'add', l: '꾸미기', i: 'zoom' }, { k: 'face', l: '보정', i: 'face' }, { k: 'frame', l: '화면', i: 'frame' }, { k: 'sound', l: '소리', i: 'sound' }, { k: 'broll', l: 'B롤', i: 'image' }, { k: 'cards', l: '카드', i: 'card' }, { k: 'privacy', l: '가리기', i: 'shield' }]
const CYCLE: (EmphKind | null)[] = [null, 'color', 'big', 'red', 'marker']

export default function StylePanel() {
  const init = useStore((s) => s.init)
  const tab = useStore((s) => s.tab)
  const src = useStore((s) => s.srcDims)
  const style = useStore((s) => s.style)
  const job = useStore((s) => s.job)
  const cur = useStore((s) => s.cur)
  const sents = useStore((s) => s.sentences)
  const s = sents.find((x) => x.id === cur)
  const sound = useStore((x) => x.sound)
  const channels = useStore((x) => x.channels)
  const brollLib = useStore((x) => x.brollLib)
  const broll = useStore((x) => x.broll)
  const cards = useStore((x) => x.cards)
  const extras = useStore((x) => x.extras)
  const privacy = useStore((x) => x.privacy)
  const bleep = useStore((x) => x.bleep)
  const trans = useStore((x) => x.trans)
  const [newWord, setNewWord] = useState('')
  const [draft, setDraft] = useState<Record<string, string>>({})
  const addWord = () => { const w = newWord.trim(); if (!w) return; if (!extras.bleep_words.includes(w)) setBleepWords([...extras.bleep_words, w]); setNewWord('') }
  const langName = (c: string) => init?.langs?.find((l) => l.code === c)?.name || c
  const activeLang = style.translate_bilingual || style.translate_langs[0] || ''
  const caps = job ? captionsFromSentences(sents, currentKeep(job)) : []
  const toggleLang = (c: string) => {
    const langs = style.translate_langs.includes(c) ? style.translate_langs.filter((x) => x !== c) : [...style.translate_langs, c]
    setStyle({ translate_langs: langs, translate_bilingual: langs.includes(style.translate_bilingual) ? style.translate_bilingual : '' })
  }
  const commitEdit = (i: number, src: string) => {
    const k = `${activeLang}:${i}`
    if (!(k in draft)) return
    const v = draft[k]
    setDraft((d) => { const n = { ...d }; delete n[k]; return n })
    if (v !== (trans?.lines[activeLang]?.[i] || '')) void setTransEdit(activeLang, src, v)
  }
  useEffect(() => { void loadBgmTracks() }, [])
  useEffect(() => { void scanBroll(style.broll_dir) }, [style.broll_dir])
  const pickBroll = async () => {
    const d = await pickDirectory('B롤 사진·영상 폴더 고르기 (하위 폴더 이름 = 키워드)')
    if (d) setStyle({ broll_dir: d, broll_on: true, broll_skip: [] })
  }
  const fmt = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`
  const q = { pos: style.pos, align: style.align, scale: style.scale, offset: style.offset }
  // 자막 높이: 스타일 기본 높이 + 사람이 옮긴 만큼 = 바닥에서 몇 % 인지 그대로 보여 준다
  const [cw, ch] = canvasSize(extras.canvas, src.w || 1920, src.h || 1080)
  const info = init?.styles.find((x) => x.key === style.style)
  const vertical = ch > cw
  const baseH = style.pos === 'bottom' ? Math.round((vertical ? info?.pos_v ?? 0.13 : info?.pos ?? 0.08) * 1000) / 10 : style.pos === 'middle' ? 50 : vertical ? 84 : 92

  return (
    <div className="pane style">
      <div className="tabs" role="tablist">
        {TABS.map((t) => <button key={t.k} role="tab" aria-selected={tab === t.k} className={tab === t.k ? 'on' : ''} onClick={() => setTab(t.k)}><Icon name={t.i} size={17} />{t.l}</button>)}
      </div>
      <div className="body">
        {tab === 'look' && <>
        <div className="section">
          <h4>자막 모양</h4>
          <div className="presets">
            {(init?.styles || []).map((st) => (
              <button key={st.key} className={`preset ${style.style === st.key ? 'on' : ''}`} onClick={() => setStyle({ style: st.key })} title={st.desc}>
                <i className={`shot ${style.pos}`}><img src={api.preview(st.key, job?.id, q)} alt="" loading="lazy" onLoad={(e) => { const im = e.currentTarget; im.classList.toggle('tall', im.naturalHeight > im.naturalWidth) }} /></i>
                <span>{st.label}</span>
              </button>
            ))}
          </div>
          <div className="field"><span>위치</span>
            <div className="seg full">{(['bottom', 'middle', 'top'] as const).map((p) => <button key={p} className={style.pos === p ? 'on' : ''} onClick={() => setStyle({ pos: p, offset: 0 })}>{{ bottom: '아래', middle: '가운데', top: '위' }[p]}</button>)}</div>
            <div className="seg full">{(['left', 'center', 'right'] as const).map((a) => <button key={a} className={style.align === a ? 'on' : ''} onClick={() => setStyle({ align: a })}>{{ left: '왼쪽', center: '중앙', right: '오른쪽' }[a]}</button>)}</div>
          </div>
          <Slider label="높이" hint="바닥에서" value={Math.round((baseH + style.offset) * 10) / 10} min={1} max={97} step={0.5} unit="%" base={baseH} onChange={(v) => setStyle({ offset: Math.round((v - baseH) * 10) / 10 })} />
          <Slider label="글자 크기" value={style.scale} min={50} max={220} unit="%" base={100} onChange={(v) => setStyle({ scale: v })} />
          <div className="field">
            <span>단어 움직임</span>
            <div className="seg wrap">
              {(Object.entries(init?.anims || {}) as [AnimKind, string][]).map(([k, d]) => (
                <button key={k} className={style.anim === k ? 'on' : ''} title={d} onClick={() => setStyle({ anim: k })}>{d.split(' — ')[0]}</button>
              ))}
            </div>
          </div>
        </div>
        <div className="section">
          <h4>채널<button className="link" onClick={() => go('brand')}>브랜드 키트 열기</button></h4>
          <div className="channels">
            {channels.map((c) => (
              <button key={c.key} className={style.channel === c.key ? 'on' : ''} title={c.note || `${c.company} · 포인트색 ${c.accent}`}
                onClick={() => setStyle({ channel: c.key, style: c.style })}>
                <i style={{ background: c.accent }} />{c.name}
              </button>
            ))}
          </div>
          <div className="muted small">로고와 포인트색, 오프닝·엔딩은 브랜드 키트에서 한 번만 정하면 돼요</div>
        </div>
        <div className="section sound trans">
          <h4>번역 자막</h4>
          <div className="opt">
            <span>언어 <span className="hint">고른 언어마다 자막 파일(SRT)이 추가자료 폴더에 들어가요 — 유튜브 자막 업로드용</span></span>
            <div className="langs">
              {(init?.langs || []).map((l) => <button key={l.code} className={style.translate_langs.includes(l.code) ? 'on' : ''} onClick={() => toggleLang(l.code)}>{l.name}</button>)}
            </div>
          </div>
          {style.translate_langs.length > 0 && <>
          <div className="opt">
            <span>화면에 같이 표시 <span className="hint">한글 자막 아래 한 줄 더 (글자 55% 크기) · 숏츠에는 안 들어가요</span></span>
            <div className="seg wrap">
              <button className={!style.translate_bilingual ? 'on' : ''} onClick={() => setStyle({ translate_bilingual: '' })}>안 함</button>
              {style.translate_langs.map((c) => <button key={c} className={style.translate_bilingual === c ? 'on' : ''} onClick={() => setStyle({ translate_bilingual: c })}>{langName(c)}</button>)}
            </div>
          </div>
          {job && (
            <div className="opt">
              <div className="row">
                {trans?.state === 'running' && <span className="chip accent">{trans.download.state === 'running' ? `번역 모델 받는 중 ${Math.round(trans.download.pct)}% (처음 한 번, 467MB)` : `번역 중 ${trans.pct}%`}</span>}
                {trans && trans.state !== 'running' && <span className={`chip ${trans.engine === 'claude' ? 'ok' : 'warn'}`}>{trans.engine_label}</span>}
                {trans?.state === 'error' && <span className="chip warn">번역 실패: {trans.error}</span>}
                {trans && trans.state !== 'running' && <button className="btn sm ghost" onClick={() => void startTranslate()}>다시 번역</button>}
              </div>
              {trans && activeLang && caps.length > 0 && (
                <ul className="cuelist">
                  {caps.map((c, i) => (
                    <li key={`${activeLang}:${i}`}>
                      <button className="when" onClick={() => setTime(c.start)} title="이 자리로 이동">{fmt(c.start)}</button>
                      <span className="what">
                        <span className="src">{c.text.replace('\n', ' ')}</span>
                        <input className="title" value={draft[`${activeLang}:${i}`] ?? (trans.lines[activeLang]?.[i] || '')} placeholder={trans.state === 'running' ? '번역 중…' : '번역 없음'}
                          onChange={(e) => setDraft((d) => ({ ...d, [`${activeLang}:${i}`]: e.target.value }))} onBlur={() => commitEdit(i, c.text)} onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="muted small">간이 번역은 고유명사·존댓말이 어색할 수 있어요 · 줄을 눌러 고치면 완성본에 그대로 들어가요 · AI 번역(API 키)이 있으면 자동으로 그걸 써요</div>
            </div>
          )}
          </>}
        </div>
        </>}
        {tab === 'line' && <>
        <div className="section">
          <h4>이 문장</h4>
          {!s ? <div className="muted small">왼쪽 대본에서 문장을 고르면 여기서 강조와 효과음을 바꿀 수 있어요</div> : (
            <>
              <div className="field"><span>이 자막만 크게</span>
                <div className="seg full">{([[null, '보통'], [135, '확대'], [170, '강조'], [220, '아주 크게']] as const).map(([v, l]) => <button key={l} className={(s.size ?? null) === v ? 'on' : ''} onClick={() => updateSentence(s.id, { size: v })}>{l}</button>)}</div>
              </div>
              <Slider label="크기" value={s.size ?? 100} min={40} max={300} unit="%" base={100} onChange={(v) => updateSentence(s.id, { size: v === 100 ? null : v })} />
              <Slider label="높이 옮기기" hint="+ 위로" value={s.dy ?? 0} min={-60} max={80} step={0.5} unit="%" base={0} onChange={(v) => updateSentence(s.id, { dy: v || null })} />
              <div className="field"><span>이 자막만 위치</span><div className="seg full">{([[null, '전체와 같게'], ['bottom', '아래'], ['middle', '가운데'], ['top', '위']] as const).map(([v, l]) => <button key={l} className={(s.pos ?? null) === v ? 'on' : ''} onClick={() => updateSentence(s.id, { pos: v })}>{l}</button>)}</div></div>
              <div className="muted small">단어를 누르면 강조가 바뀌어요 (포인트색 → 크게 → 빨강 → 형광)</div>
              <div className="emph">
                {s.text.split(/\s+/).filter(Boolean).map((tk, i) => {
                  const k = s.emph[i] || null
                  return <button key={i} className={k ? 'on' : ''} onClick={() => {
                    const next = CYCLE[(CYCLE.indexOf(k) + 1) % CYCLE.length]
                    const emph = { ...s.emph }
                    if (next) emph[i] = next; else delete emph[i]
                    updateSentence(s.id, { emph })
                  }}>{tk}{k ? ` · ${{ color: '색', big: '크게', red: '빨강', marker: '형광' }[k]}` : ''}</button>
                })}
              </div>
              <SfxSelect value={s.sfx} onChange={(v) => updateSentence(s.id, { sfx: v })} />
              <label className="slide">강조 순간 확대
                <div className="seg"><button className={s.zoom ? 'on' : ''} onClick={() => updateSentence(s.id, { zoom: true })}>켜기</button><button className={!s.zoom ? 'on' : ''} onClick={() => updateSentence(s.id, { zoom: null })}>끄기</button></div>
              </label>
              <div className="field"><span>시간 맞추기</span>
                <div className="row nudge">
                  <span>시작</span><button className="btn sm ghost" onClick={() => setSentenceTime(s.id, s.srcStart - 0.1, s.srcEnd)}>0.1초 빨리</button><button className="btn sm ghost" onClick={() => setSentenceTime(s.id, s.srcStart + 0.1, s.srcEnd)}>0.1초 늦게</button>
                </div>
                <div className="row nudge">
                  <span>끝</span><button className="btn sm ghost" onClick={() => setSentenceTime(s.id, s.srcStart, s.srcEnd - 0.1)}>0.1초 빨리</button><button className="btn sm ghost" onClick={() => setSentenceTime(s.id, s.srcStart, s.srcEnd + 0.1)}>0.1초 늦게</button>
                </div>
              </div>
              <div className="row"><button className="btn sm ghost" onClick={() => splitSentence(s.id)}>여기서 나누기</button><button className="btn sm ghost" onClick={() => mergeSentence(s.id)}>다음 자막과 합치기</button></div>
            </>
          )}
        </div>
        </>}
        {tab === 'add' && <AddPanel />}
        {tab === 'face' && <FacePanel />}
        {tab === 'frame' && <FramePanel />}
        {tab === 'sound' && <>
        <div className="section sound">
          <h4>효과음과 배경음악</h4>
          <div className="opt">
            <span>자동 효과음 <span className="hint">숫자→딩 · 반전→두둥 · 항목→뽁 · 전환→휙 · 결론→반짝 (10초에 2개까지)</span></span>
            <div className="row">
              <div className="seg"><button className={style.auto_sfx ? 'on' : ''} onClick={() => setStyle({ auto_sfx: true })}>켜기</button><button className={!style.auto_sfx ? 'on' : ''} onClick={() => setStyle({ auto_sfx: false })}>끄기</button></div>
              {sound && <span className="chip ok">{sound.count}개 · 10초 최대 {sound.max_per_10s}</span>}
            </div>
          </div>
          <div className="opt">
            <span>효과음 세기 <span className="hint">기준 -14dB, 목소리보다 항상 아래</span></span>
            <div className="seg">{([[-6, '작게'], [0, '보통'], [4, '크게']] as const).map(([v, l]) => <button key={v} className={style.sfx_level === v ? 'on' : ''} onClick={() => setStyle({ sfx_level: v })}>{l}</button>)}</div>
          </div>
          <div className="opt">
            <span>배경음악 <span className="hint">말할 때 -18dB로 내려가고 쉴 때 -8dB로 올라와요 (300ms)</span></span>
            <BgmPicker />
            {style.bgm_choice && (
              <div className="seg">{([[-4, '조용히'], [0, '보통'], [3, '크게']] as const).map(([v, l]) => <button key={v} className={style.bgm_level === v ? 'on' : ''} onClick={() => setStyle({ bgm_level: v })}>{l}</button>)}</div>
            )}
          </div>
        </div>
        <div className="section sound bleep">
          <h4>비속어 삐</h4>
          <div className="opt">
            <span>욕설 가리기 <span className="hint">그 단어 소리를 삐(1kHz)로 바꾸고 자막은 'ㅆ*'처럼 가려요 · 원문은 그대로, 자리마다 되돌릴 수 있어요</span></span>
            <div className="seg"><button className={style.bleep_on ? 'on' : ''} onClick={() => setStyle({ bleep_on: true })}>켜기</button><button className={!style.bleep_on ? 'on' : ''} onClick={() => setStyle({ bleep_on: false })}>끄기</button></div>
          </div>
          {style.bleep_on && <>
          <div className="opt">
            <span>범위와 소리</span>
            <div className="row">
              <div className="seg"><button className={style.bleep_level === 'strong' ? 'on' : ''} onClick={() => setStyle({ bleep_level: 'strong' })}>강한 욕만</button><button className={style.bleep_level === 'all' ? 'on' : ''} onClick={() => setStyle({ bleep_level: 'all' })}>비속어까지</button></div>
              <div className="seg"><button className={style.bleep_mode === 'beep' ? 'on' : ''} onClick={() => setStyle({ bleep_mode: 'beep' })}>삐 소리</button><button className={style.bleep_mode === 'mute' ? 'on' : ''} onClick={() => setStyle({ bleep_mode: 'mute' })}>묵음</button></div>
            </div>
          </div>
          {job && (
            <div className="opt">
              <span>{bleep?.hits.length ? `이번 영상에 ${bleep.hits.length}곳` : '이번 영상에는 가릴 말이 없어요'}{extras.bleep_skip.length > 0 ? ` · 그냥 둔 곳 ${extras.bleep_skip.length}` : ''}</span>
              {!!bleep?.hits.length && (
                <ul className="cuelist">
                  {bleep.hits.map((h) => (
                    <li key={h.id}>
                      <button className="when" onClick={() => setTime(Math.max(0, h.start - 0.3))} title="이 자리로 이동">{fmt(h.start)}</button>
                      <span className="what"><b>{h.word}</b> → <span className="masked">{h.masked}</span>{h.level === 'mild' && <em className="tag">비속어</em>}</span>
                      <button className="btn sm ghost" onClick={() => toggleBleepHit(h.id)}>그냥 두기</button>
                    </li>
                  ))}
                </ul>
              )}
              {extras.bleep_skip.length > 0 && <button className="btn sm ghost" onClick={() => restoreBleep()}>그냥 둔 곳 모두 되돌리기</button>}
              {extras.bleep_words.length > 0 && (
                <div className="words">{extras.bleep_words.map((w) => <span key={w} className="chip">{w}<button onClick={() => setBleepWords(extras.bleep_words.filter((x) => x !== w))} aria-label="빼기">×</button></span>)}</div>
              )}
              <div className="addword"><input value={newWord} placeholder="가릴 말 직접 추가 (예: 상호명·이름)" onChange={(e) => setNewWord(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') addWord() }} /><button className="btn sm" onClick={addWord}>추가</button></div>
              <div className="muted small">미리보기에서는 자막 글자만 가려져요 (삐 소리는 완성본에서) · 숏츠에도 같이 적용돼요</div>
            </div>
          )}
          </>}
        </div>
        </>}
        {tab === 'broll' && <>
        <div className="section sound broll">
          <h4>B롤 자동 삽입</h4>
          <div className="opt">
            <span>말한 제품·주제 이름에 맞춰 <b>내 사진·영상</b>을 그 순간에 깔아요 <span className="hint">폴더 안 하위 폴더 이름이 키워드 (예: 실링팬 / 전동커튼,커튼) · AI 생성 없음</span></span>
            <div className="row">
              <div className="seg"><button className={style.broll_on ? 'on' : ''} onClick={() => setStyle({ broll_on: true })} disabled={!style.broll_dir}>켜기</button><button className={!style.broll_on ? 'on' : ''} onClick={() => setStyle({ broll_on: false })}>끄기</button></div>
              <button className="btn sm ghost" onClick={() => void pickBroll()}>{style.broll_dir ? '폴더 바꾸기' : '폴더 고르기'}</button>
            </div>
            {style.broll_dir && <div className="muted small ellipsis" title={style.broll_dir}>{style.broll_dir}</div>}
          </div>
          {style.broll_dir && brollLib && (
            brollLib.ok && brollLib.total > 0 ? (
              <div className="opt">
                <span>키워드 {brollLib.keywords.length}개 · 사진·영상 {brollLib.total}개</span>
                <div className="kwlist">
                  {brollLib.keywords.slice(0, 12).map((k) => (
                    <span key={k.key} className="kw" title={`${k.key} · ${k.count}개${k.videos ? ` (영상 ${k.videos})` : ''}`}>
                      {k.sample ? <img src={api.media(k.sample)} alt="" loading="lazy" /> : <i><Icon name="film" size={12} /></i>}
                      <b>{k.key}</b><em>{k.count}</em>
                    </span>
                  ))}
                  {brollLib.keywords.length > 12 && <span className="muted small">외 {brollLib.keywords.length - 12}개</span>}
                </div>
              </div>
            ) : (
              <div className="opt"><span className="chip warn">이 폴더에 사진·영상이 없어요 · 하위 폴더(키워드)를 만들고 파일을 넣어 주세요</span></div>
            )
          )}
          {style.broll_on && style.broll_dir && (
            <div className="opt">
              <span>얼마나 자주 <span className="hint">적게 20초 간격 / 보통 10초 / 많이 5초 · 첫 2초와 마지막은 항상 얼굴</span></span>
              <div className="seg">{([['few', '적게'], ['normal', '보통'], ['many', '많이']] as const).map(([v, l]) => <button key={v} className={style.broll_density === v ? 'on' : ''} onClick={() => setStyle({ broll_density: v })}>{l}</button>)}</div>
            </div>
          )}
          {style.broll_on && style.broll_dir && job && (
            <div className="opt">
              <span>{broll.length > 0 ? `이번 영상에 ${broll.length}곳` : '이번 영상에는 키워드가 나오는 문장이 없어요'}{style.broll_skip.length > 0 ? ` · 끈 곳 ${style.broll_skip.length}` : ''}</span>
              {broll.length > 0 && (
                <ul className="cuelist">
                  {broll.map((c) => (
                    <li key={c.id}>
                      <button className="when" onClick={() => setTime(c.start)} title="이 자리로 이동">{fmt(c.start)}</button>
                      <img src={c.is_video ? '' : api.media(c.asset)} alt="" style={c.is_video ? { display: 'none' } : undefined} />
                      <span className="what"><b>{c.keyword}</b> <span className="muted">{c.text}</span></span>
                      <button className="btn sm ghost" onClick={() => toggleBrollCue(c.id)}>빼기</button>
                    </li>
                  ))}
                </ul>
              )}
              {style.broll_skip.length > 0 && <button className="btn sm ghost" onClick={() => setStyle({ broll_skip: [] })}>뺀 곳 모두 되돌리기</button>}
            </div>
          )}
        </div>
        </>}
        {tab === 'cards' && <>
        <div className="section sound cards">
          <h4>숫자 카드 · 챕터 소제목</h4>
          <div className="opt">
            <span>숫자 카드 <span className="hint">"35만원", "24dB"처럼 숫자를 말하는 순간 화면 구석에 작은 카드 · 자막과 같은 글꼴·포인트색</span></span>
            <div className="seg"><button className={style.cards_numbers ? 'on' : ''} onClick={() => setStyle({ cards_numbers: true })}>켜기</button><button className={!style.cards_numbers ? 'on' : ''} onClick={() => setStyle({ cards_numbers: false })}>끄기</button></div>
          </div>
          <div className="opt">
            <span>챕터 소제목 <span className="hint">주제가 바뀌는 지점에 '챕터 02 · 제목' 카드 (60초 넘고 챕터 2개 이상일 때) · 제목은 아래에서 바로 고쳐요</span></span>
            <div className="seg"><button className={style.cards_chapters ? 'on' : ''} onClick={() => setStyle({ cards_chapters: true })}>켜기</button><button className={!style.cards_chapters ? 'on' : ''} onClick={() => setStyle({ cards_chapters: false })}>끄기</button></div>
          </div>
          {job && (style.cards_numbers || style.cards_chapters) && (
            <div className="opt">
              <span>{cards.length > 0 ? `이번 영상에 ${cards.length}장` : '이번 영상에는 카드 자리가 없어요'}{extras.cards_skip.length > 0 ? ` · 뺀 카드 ${extras.cards_skip.length}` : ''}</span>
              {cards.length > 0 && (
                <ul className="cuelist">
                  {cards.map((c) => (
                    <li key={c.id}>
                      <button className="when" onClick={() => setTime(c.at)} title="이 자리로 이동">{fmt(c.at)}</button>
                      {c.kind === 'chapter'
                        ? <span className="what"><em className="tag">{c.sub}</em><input className="title" value={extras.cards_titles[c.id] ?? c.title} maxLength={20} placeholder="챕터 제목" onChange={(e) => setChapterTitle(c.id, e.target.value)} /></span>
                        : <span className="what"><b>{c.title}</b> <span className="muted">{c.sub || c.text}</span></span>}
                      <button className="btn sm ghost" onClick={() => toggleCard(c.id)}>빼기</button>
                    </li>
                  ))}
                </ul>
              )}
              {extras.cards_skip.length > 0 && <button className="btn sm ghost" onClick={() => restoreCards()}>뺀 카드 모두 되돌리기</button>}
              <div className="muted small">숏츠에는 카드를 얹지 않아요 (세로 화면이 좁아서)</div>
            </div>
          )}
        </div>
        </>}
        {tab === 'privacy' && <>
        <div className="section sound privacy">
          <h4>얼굴 · 번호판 가리기</h4>
          <div className="opt">
            <span>다른 사람 얼굴 <span className="hint">촬영자(가장 크고 오래 나오는 얼굴)는 그대로 두고 지나가는 사람만 · 흐림 처리만 하고 AI 로 얼굴을 바꾸지 않아요</span></span>
            <div className="seg"><button className={style.privacy_faces ? 'on' : ''} onClick={() => setStyle({ privacy_faces: true })}>켜기</button><button className={!style.privacy_faces ? 'on' : ''} onClick={() => setStyle({ privacy_faces: false })}>끄기</button></div>
          </div>
          <div className="opt">
            <span>차량 번호판 <span className="hint">현장·주차장 영상에서 번호판을 자동으로 찾아 가려요</span></span>
            <div className="seg"><button className={style.privacy_plates ? 'on' : ''} onClick={() => setStyle({ privacy_plates: true })}>켜기</button><button className={!style.privacy_plates ? 'on' : ''} onClick={() => setStyle({ privacy_plates: false })}>끄기</button></div>
          </div>
          {(style.privacy_faces || style.privacy_plates) && <>
            <div className="opt">
              <span>방식</span>
              <div className="row">
                <div className="seg"><button className={style.privacy_mode === 'blur' ? 'on' : ''} onClick={() => setStyle({ privacy_mode: 'blur' })}>흐림</button><button className={style.privacy_mode === 'pixel' ? 'on' : ''} onClick={() => setStyle({ privacy_mode: 'pixel' })}>모자이크</button></div>
                {style.privacy_faces && <div className="seg"><button className={style.privacy_keep_main ? 'on' : ''} onClick={() => setStyle({ privacy_keep_main: true })}>촬영자 제외</button><button className={!style.privacy_keep_main ? 'on' : ''} onClick={() => setStyle({ privacy_keep_main: false })}>모두 가림</button></div>}
              </div>
            </div>
            {job && (
              <div className="opt">
                <div className="row">
                  <button className="btn sm" disabled={privacy?.state === 'running'} onClick={() => void startPrivacyScan()}>{privacy?.scan ? '다시 찾기' : '이 영상에서 찾기'}</button>
                  {privacy?.state === 'running' && <span className="chip accent">{privacy.pct}% 찾는 중</span>}
                  {privacy?.state === 'error' && <span className="chip warn">{privacy.error}</span>}
                  {privacy?.summary && privacy.state !== 'running' && <span className="chip ok">가릴 것 · 얼굴 {privacy.summary.faces}명 · 번호판 {privacy.summary.plates}개</span>}
                </div>
                {!privacy?.scan && privacy?.state !== 'running' && <div className="muted small">찾기를 안 눌러도 완성본을 만들 때 자동으로 찾아서 가려요. 미리 찾아 두면 누구를 가릴지 고를 수 있어요.</div>}
                {privacy?.scan && privacy.scan.tracks.length === 0 && privacy.state !== 'running' && <div className="muted small">이 영상에서는 얼굴·번호판을 찾지 못했어요</div>}
                {privacy?.scan?.note && <span className="chip warn">{privacy.scan.note}</span>}
                {privacy?.scan && privacy.scan.tracks.length > 0 && (
                  <ul className="cuelist tracks">
                    {privacy.scan.tracks.filter((t) => (t.kind === 'face' ? style.privacy_faces : style.privacy_plates)).map((t) => {
                      const keptMain = t.main && style.privacy_keep_main
                      const skipped = extras.privacy_skip.includes(t.id)
                      return (
                        <li key={t.id} className={keptMain || skipped ? 'off' : ''}>
                          <button className="when" onClick={() => setTime(t.start)} title="이 자리로 이동">{fmt(t.start)}</button>
                          {t.thumb ? <img src={api.media(t.thumb)} alt="" /> : <i className="noimg" />}
                          <span className="what"><b>{t.kind === 'face' ? (t.main ? '촬영자' : '얼굴') : '번호판'}</b> <span className="muted">{fmt(t.start)}–{fmt(t.end)}{t.main ? ' · 가장 크고 오래 나옴' : ''}</span></span>
                          {keptMain ? <span className="chip">안 가림</span> : <button className="btn sm ghost" onClick={() => togglePrivacyTrack(t.id)}>{skipped ? '가리기' : '안 가림'}</button>}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            )}
          </>}
        </div>
        </>}
      </div>
    </div>
  )
}

const MOODS: Record<string, string> = { bright: '밝은', energetic: '신나는', calm: '잔잔한', emotional: '감성', luxury: '고급스러운', epic: '웅장한', funny: '재미있는', tense: '긴장' }
/** 배경음악 목록 — 분위기로 거르고, 누르면 고르고, 재생 단추로 들어 본다 */
function BgmPicker() {
  const tracks = useStore((x) => x.bgmTracks)
  const moods = useStore((x) => x.init?.bgm_moods) || {}
  const choice = useStore((x) => x.style.bgm_choice)
  const [mood, setMood] = useState('')
  const [now, setNow] = useState('')
  const el = useRef<HTMLAudioElement | null>(null)
  useEffect(() => () => el.current?.pause(), [])
  const listen = (c: string) => {
    el.current?.pause()
    if (now === c) { setNow(''); return }
    const a = new Audio(api.bgmUrl(c)); a.volume = 0.5; a.onended = () => setNow(''); el.current = a; setNow(c)
    void a.play().catch(() => setNow(''))
  }
  const rows = [...tracks.filter((t) => !mood || t.mood === mood).map((t) => ({ c: `file:${t.name}`, t: t.mood ? t.title : t.note || t.title, n: t.mood ? t.note : '유료 구독 음원 · 판매용 영상은 사용 조건 확인', free: !!t.mood })).sort((a, b) => Number(b.free) - Number(a.free)),
    ...(mood ? [] : Object.entries(moods).map(([k, l]) => ({ c: `mood:${k}`, t: l, n: '프로그램이 만든 간단한 음악', free: true })))]
  return (
    <>
      <div className="chips"><button className={!mood ? 'on' : ''} onClick={() => setMood('')}>전체</button>{Object.entries(MOODS).map(([k, l]) => <button key={k} className={mood === k ? 'on' : ''} onClick={() => setMood(k)}>{l}</button>)}</div>
      <ul className="bgmlist">
        <li className={!choice ? 'on' : ''}><i /><button className="nm" onClick={() => setStyle({ bgm_choice: '' })}><b>배경음악 없음</b></button></li>
        {rows.map((r) => (
          <li key={r.c} className={choice === r.c ? 'on' : ''}>
            <button className="pl" aria-label={now === r.c ? '멈춤' : `${r.t} 듣기`} onClick={() => listen(r.c)}><Icon name={now === r.c ? 'pause' : 'play'} size={13} /></button>
            <button className="nm" onClick={() => setStyle({ bgm_choice: r.c })}><b>{r.t}</b><span>{r.n}</span></button>
          </li>
        ))}
      </ul>
    </>
  )
}
