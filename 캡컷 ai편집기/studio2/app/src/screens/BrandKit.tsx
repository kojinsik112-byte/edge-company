import { useEffect, useRef, useState } from 'react'
import { api, isTauri, pickVideoNative } from '../api'
import { go, loadBrands, setStyle, toast, useStore } from '../store'
import { confirmBox, promptBox } from '../ui/dialog'
import Icon from '../ui/Icon'
import type { Brand, BrandList } from '../types'

const WM_POS: Brand['wm_pos'][] = ['top-right', 'top-left', 'bottom-right', 'bottom-left']

export default function BrandKit() {
  const init = useStore((s) => s.init)
  const style = useStore((s) => s.style)
  const job = useStore((s) => s.job)
  const [data, setData] = useState<BrandList | null>(null)
  const [cur, setCur] = useState<string>(style.channel || 'edge')
  const [draft, setDraft] = useState<Brand | null>(null)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [v, setV] = useState(1)   // 카드 미리보기 새로고침용
  const logoRef = useRef<HTMLInputElement>(null)

  const load = async (pick?: string) => {
    try {
      const d = await api.brands()
      setData(d)
      const k = pick || cur
      const b = d.brands.find((x) => x.key === k) || d.brands[0]
      setCur(b.key); setDraft({ ...b }); setDirty(false); setV((x) => x + 1)
    } catch { toast('브랜드 목록을 읽지 못했어요') }
  }
  useEffect(() => { void load() }, [])

  const edit = (patch: Partial<Brand>) => { if (draft) { setDraft({ ...draft, ...patch }); setDirty(true) } }
  const save = async () => {
    if (!draft) return
    setSaving(true)
    try {
      const b = await api.brandSave(draft.key, draft)
      setDraft({ ...b }); setDirty(false); setV((x) => x + 1)
      await loadBrands()
      if (style.channel === b.key) setStyle({ channel: b.key, style: b.style })
      toast('브랜드 키트를 저장했어요 — 다음 완성본부터 적용돼요')
    } catch (e) { toast((e as Error).message) } finally { setSaving(false) }
  }
  const create = async () => {
    const name = await promptBox('새 브랜드 만들기', '브랜드 이름 (예: 와우클린)')
    if (!name?.trim()) return
    try { const b = await api.brandCreate(name.trim()); await load(b.key); await loadBrands() } catch (e) { toast((e as Error).message) }
  }
  const remove = async () => {
    if (!draft) return
    const yes = draft.builtin
      ? await confirmBox(`${draft.name} 브랜드를 기본값으로 되돌릴까요?`, { body: '바꾼 로고와 문구가 사라져요.', ok: '되돌리기', danger: true })
      : await confirmBox(`${draft.name} 브랜드를 지울까요?`, { body: '지우면 되돌릴 수 없어요.', ok: '지우기', danger: true })
    if (!yes) return
    try { await api.brandDelete(draft.key); await load(draft.builtin ? draft.key : 'edge'); await loadBrands() } catch (e) { toast((e as Error).message) }
  }
  const uploadLogo = async (f: File) => {
    if (!draft) return
    try { const b = await api.brandLogo(draft.key, f); setDraft({ ...b, ...pickDirty(draft, b) }); setV((x) => x + 1); await loadBrands(); toast('로고를 올렸어요 (어두운 화면용 흰색 버전도 같이 만들었어요)') } catch (e) { toast((e as Error).message) }
  }
  const pickClip = async (kind: 'intro' | 'outro') => {
    if (!draft) return
    let path: string | null = null
    if (isTauri()) path = await pickVideoNative()
    else { const r = await api.pick().catch(() => null); path = r && !('cancelled' in r) ? (r as { out_dir?: string; name?: string } & { src?: string }).src || null : null }
    if (!path) return
    try { const b = await api.brandClip(draft.key, kind, path); setDraft({ ...b, ...pickDirty(draft, b) }); toast(kind === 'intro' ? '오프닝 영상을 등록했어요' : '엔딩 영상을 등록했어요') } catch (e) { toast((e as Error).message) }
  }
  const clearClip = async (kind: 'intro' | 'outro') => {
    if (!draft) return
    try { const b = await api.brandClip(draft.key, kind, ''); setDraft({ ...b, ...pickDirty(draft, b) }) } catch (e) { toast((e as Error).message) }
  }

  if (!data || !draft) return <div className="brandkit fade-in"><p className="muted">브랜드 키트를 읽는 중</p></div>
  const styles = init?.styles || []

  return (
    <div className="brandkit fade-in">
      <aside>
        <h1>브랜드 키트</h1>
        <p className="muted small">한 번 정하면 그 채널의 모든 영상에 자동으로 들어가요.</p>
        <ul>
          {data.brands.map((b) => (
            <li key={b.key}>
              <button className={b.key === cur ? 'on' : ''} onClick={() => void (async () => { if (dirty && !(await confirmBox('저장하지 않은 수정이 있어요', { body: '다른 브랜드로 옮기면 수정한 내용이 사라져요.', ok: '버리고 이동', danger: true }))) return; void load(b.key) })()}>
                <i style={{ background: b.accent }} />
                <span>{b.name}</span>
                {b.modified && <em>수정됨</em>}
              </button>
            </li>
          ))}
        </ul>
        <button className="btn sm" onClick={() => void create()}><Icon name="plus" size={16} />새 브랜드</button>
        <div className="spacer" />
        {job && <button className="btn sm" onClick={() => go('room')}><Icon name="back" size={16} />편집실로 돌아가기</button>}
      </aside>

      <div className="kit">
        <div className="top">
          <h2>{draft.name} <span className="muted small">{draft.builtin ? '기본 브랜드' : '내 브랜드'}</span></h2>
          <div className="row">
            {style.channel !== draft.key && <button className="btn sm ghost" onClick={() => { setStyle({ channel: draft.key, style: draft.style }); toast(`이제 '${draft.name}' 채널로 만들어요`) }}>이 브랜드로 편집</button>}
            {style.channel === draft.key && <span className="chip ok">지금 쓰는 채널</span>}
            <button className="btn sm ghost" onClick={() => void remove()}>{draft.builtin ? '기본값으로' : '지우기'}</button>
            <button className="btn primary" disabled={!dirty || saving} onClick={() => void save()}>{saving ? '저장 중' : dirty ? '저장' : '저장됨'}</button>
          </div>
        </div>

        <section>
          <h4>이름·로고·포인트색</h4>
          <div className="grid2">
            <label><span className="lb">브랜드 이름</span><input value={draft.name} onChange={(e) => edit({ name: e.target.value })} /></label>
            <label><span className="lb">썸네일 칩 글자<span className="hint">썸네일 왼쪽 위 작은 라벨</span></span><input value={draft.chip} maxLength={14} onChange={(e) => edit({ chip: e.target.value })} /></label>
            <label><span className="lb">포인트색<span className="hint">썸네일 강조·카드 선</span></span>
              <span className="row"><input type="color" value={draft.accent} onChange={(e) => edit({ accent: e.target.value })} /><code>{draft.accent}</code></span>
            </label>
            <label><span className="lb">기본 자막 스타일</span>
              <select value={draft.style} onChange={(e) => edit({ style: e.target.value })}>
                {styles.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
              </select>
            </label>
          </div>
          <div className="logo">
            <div className="box light">{draft.logo_path ? <img src={api.media(draft.logo_path) + `&v=${v}`} alt="" /> : <span className="muted small">로고 없음</span>}</div>
            <div className="box dark">{draft.logo_path ? <img src={api.media(draft.logo_path.replace(/\.png$/i, '_white.png')) + `&v=${v}`} alt="" onError={(e) => { (e.target as HTMLImageElement).style.display = 'none' }} /> : null}</div>
            <div className="col">
              <button className="btn sm" onClick={() => logoRef.current?.click()}>로고 올리기 (PNG)</button>
              <span className="muted small">투명 배경 PNG 를 올리면 어두운 화면용 흰색 버전도 자동으로 만들어요. 영상 구석 워터마크·오프닝/엔딩 카드에 들어가요.</span>
              <input ref={logoRef} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void uploadLogo(f); e.currentTarget.value = '' }} />
            </div>
          </div>
        </section>

        <section>
          <h4>영상 구석 로고 (워터마크)</h4>
          <div className="row wrap">
            <div className="seg"><button className={draft.wm_on ? 'on' : ''} onClick={() => edit({ wm_on: true })}>넣기</button><button className={!draft.wm_on ? 'on' : ''} onClick={() => edit({ wm_on: false })}>빼기</button></div>
            {draft.wm_on && <>
              <div className="seg">{WM_POS.map((p) => <button key={p} className={draft.wm_pos === p ? 'on' : ''} onClick={() => edit({ wm_pos: p })}>{data.wm_pos[p]}</button>)}</div>
              <label className="row small muted">크기 <input type="range" min={6} max={20} value={draft.wm_size} onChange={(e) => edit({ wm_size: Number(e.target.value) })} /> 화면 폭의 {draft.wm_size}%</label>
            </>}
          </div>
        </section>

        <section>
          <h4>오프닝 · 엔딩 카드 <span className="hint">완성본 앞뒤에 2.5초 명함 카드. 내 영상(인트로/아웃트로 mp4)이 있으면 그걸 써요</span></h4>
          <div className="grid2">
            <label><span className="lb">회사·채널 이름</span><input value={draft.company} onChange={(e) => edit({ company: e.target.value })} /></label>
            <label><span className="lb">전화</span><input value={draft.phone} onChange={(e) => edit({ phone: e.target.value })} placeholder="예: 1668-8982" /></label>
            <label><span className="lb">사이트·스토어</span><input value={draft.site} onChange={(e) => edit({ site: e.target.value })} placeholder="예: smartstore.naver.com/…" /></label>
            <label><span className="lb">엔딩 한 줄<span className="hint">사실만, 과장 표현은 쓰지 않아요</span></span><input value={draft.message} onChange={(e) => edit({ message: e.target.value })} placeholder="예: 박람회에서 뵙겠습니다" /></label>
          </div>
          <div className="row wrap">
            <span className="muted small">카드 배경</span>
            <div className="seg">{Object.entries(data.card_themes).map(([k, l]) => <button key={k} className={draft.card_theme === k ? 'on' : ''} onClick={() => edit({ card_theme: k as Brand['card_theme'] })}>{l}</button>)}</div>
            <span className="muted small">오프닝</span>
            <div className="seg"><button className={draft.card_opening ? 'on' : ''} onClick={() => edit({ card_opening: true })}>넣기</button><button className={!draft.card_opening ? 'on' : ''} onClick={() => edit({ card_opening: false })}>빼기</button></div>
            <span className="muted small">엔딩</span>
            <div className="seg"><button className={draft.card_ending ? 'on' : ''} onClick={() => edit({ card_ending: true })}>넣기</button><button className={!draft.card_ending ? 'on' : ''} onClick={() => edit({ card_ending: false })}>빼기</button></div>
          </div>
          <div className="cards">
            <figure><img src={api.brandCard(draft.key, 'opening', job?.id, v)} alt="" /><figcaption>오프닝 카드 {dirty && <span className="muted">(저장하면 새로 그려요)</span>}</figcaption></figure>
            <figure><img src={api.brandCard(draft.key, 'ending', job?.id, v)} alt="" /><figcaption>엔딩 카드</figcaption></figure>
          </div>
          <div className="clips">
            {(['intro', 'outro'] as const).map((k) => (
              <div key={k} className="row">
                <span className="muted small w">{k === 'intro' ? '오프닝 영상' : '엔딩 영상'}</span>
                {draft[`${k}_path`] ? <><span className="chip ok ellipsis" title={draft[`${k}_path`] || ''}>{(draft[`${k}_path`] || '').split(/[\\/]/).pop()}</span><button className="btn sm ghost" onClick={() => void clearClip(k)}>해제</button></> : <span className="muted small">없음, 카드만 써요</span>}
                <button className="btn sm ghost" onClick={() => void pickClip(k)}>영상 고르기</button>
              </div>
            ))}
          </div>
        </section>

        <section>
          <h4>기본 해시태그 <span className="hint">업로드 정보의 해시태그 맨 앞에 붙어요 (띄어쓰기로 구분)</span></h4>
          <input value={draft.tags.join(' ')} onChange={(e) => edit({ tags: e.target.value.split(/[\s,]+/).filter(Boolean) })} placeholder="예: 엣지컴퍼니 조명 커튼 입주" />
        </section>
      </div>
    </div>
  )
}

/** 서버가 돌려준 브랜드(b) 위에, 아직 저장 안 한 입력(draft)을 유지 */
function pickDirty(draft: Brand, b: Brand): Partial<Brand> {
  const keep: Partial<Brand> = {}
  for (const k of ['name', 'chip', 'accent', 'style', 'company', 'phone', 'site', 'message', 'tags', 'card_theme', 'wm_on', 'wm_pos', 'wm_size', 'card_opening', 'card_ending'] as const) {
    if (JSON.stringify(draft[k]) !== JSON.stringify(b[k])) (keep as Record<string, unknown>)[k] = draft[k]
  }
  return keep
}
