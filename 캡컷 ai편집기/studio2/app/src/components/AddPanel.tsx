import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { addImageFile, addItem, applyHighlights, highlightCount, loadMySfx, setStyle, copyItem, currentKeep, editItems, moveItem, pickItem, removeItem, setTime, updateItem, useStore } from '../store'
import { canvasSize } from '../fx'
import { editDuration, fmt } from '../timemap'
import type { FxItem } from '../types'
import Icon from '../ui/Icon'
import Slider from '../ui/Slider'

const KIND = { zoom: '줌', image: '사진', text: '글자', sfx: '효과음' } as const
/** 줌마다 어울리는 길이·소리 — 넣자마자 바로 쓸 만하게 */
const ZDEF: Record<string, Partial<FxItem>> = {
  punch: { dur: 1.2, strength: 125, sfx: 'whoosh' }, push: { dur: 3, strength: 125 }, pull: { dur: 2.5, strength: 135 },
  surprise: { dur: 1.3, strength: 150, sfx: 'surprise' }, shake: { dur: 0.7, strength: 130, sfx: 'impact' }, pulse: { dur: 2, strength: 120 },
  lines: { dur: 1.2, strength: 125, sfx: 'impact' }, flash: { dur: 0.45, strength: 100, sfx: 'shutter' }, mono: { dur: 2, strength: 100 },
}
let playing: HTMLAudioElement | null = null
export const play = (name: string) => { playing?.pause(); playing = new Audio(api.sfxUrl(name)); void playing.play().catch(() => {}) }

export function SfxSelect({ value, onChange }: { value: string | null; onChange: (v: string | null) => void }) {
  const sfx = useStore((s) => s.init?.sfx) || {}
  return (
    <label className="slide">효과음
      <select value={value || ''} onChange={(e) => { const v = e.target.value || null; onChange(v); if (v) play(v) }}>
        <option value="">없음</option>
        {Object.entries(sfx).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      {value && <button className="btn sm ghost" onClick={() => play(value)}>듣기</button>}
    </label>
  )
}

export default function AddPanel() {
  const init = useStore((s) => s.init)
  const job = useStore((s) => s.job)
  const items = useStore((s) => s.extras.items)
  const sel = useStore((s) => s.sel)
  const [what, setWhat] = useState<FxItem['kind']>('zoom')
  const file = useRef<HTMLInputElement>(null)
  const fx = init?.fx
  const keep = currentKeep(job)
  const list = editItems(items, keep).sort((a, b) => a.at - b.at)
  const it = list.find((i) => i.id === sel)
  // 글자 모양 견본을 실제 글꼴로 보여 준다
  useEffect(() => {
    for (const f of init?.fonts || []) {
      const key = f.file.replace(/[-_.].*$/, '').toLowerCase()
      const fam = Object.keys(init!.fx.texts.fonts).find((n) => n.replace(/ /g, '').toLowerCase() === key)
      if (!fam || [...document.fonts].some((x) => x.family.replace(/["']/g, '') === fam)) continue
      const ff = new FontFace(fam, `url("${api.fontUrl(f.file)}")`)
      document.fonts.add(ff); void ff.load().catch(() => {})
    }
  }, [init])
  const auto = useStore((s) => s.style.auto_highlight)
  const made = highlightCount(items)
  const move = useStore((s) => s.style.auto_zoom)
  if (!fx) return null
  const nameOf = (i: FxItem) => i.kind === 'zoom' ? fx.zooms.find((z) => z.key === i.type)?.label : i.kind === 'text' ? i.text : i.kind === 'image' ? '사진' : init?.sfx[i.name || '']
  if (it) return <Edit it={it} total={editDuration(keep)} title={nameOf(it) || KIND[it.kind]} />

  return (
    <>
      <div className="section">
        <h4>자동 강조 {made > 0 && <span className="muted">{made}곳</span>}</h4>
        <div className="muted small">가격·혜택·숫자·경고처럼 중요한 말을 글에서 찾아 띠링 소리와 큰 글자를 넣어요.</div>
        <div className="seg full">{([[0, '없음'], [1, '조금'], [2, '보통'], [3, '많이']] as const).map(([k, l]) => <button key={k} className={(made ? auto : 0) === k ? 'on' : ''} onClick={() => void applyHighlights(k)}>{l}</button>)}</div>
        <div className="opt"><span>화면 확대 <span className="hint">켜도 12초에 한 번까지만 천천히</span></span>
          <div className="seg">{([[false, '끄기'], [true, '켜기']] as const).map(([k, l]) => <button key={l} className={move === k ? 'on' : ''} onClick={() => { setStyle({ auto_zoom: k }); if (made) void applyHighlights(auto) }}>{l}</button>)}</div></div>
      </div>
      <div className="section">
        <h4>지금 보는 장면에 넣기</h4>
        <div className="seg full">{(['zoom', 'text', 'image', 'sfx'] as const).map((k) => <button key={k} className={what === k ? 'on' : ''} onClick={() => setWhat(k)}>{KIND[k]}</button>)}</div>
        {what === 'zoom' && <div className="cards2">
          {fx.zooms.map((z) => <button key={z.key} className="pickcard" onClick={() => addItem({ kind: 'zoom', type: z.key, x: 50, y: 60, sfx: null, sfx_db: 0, dur: 1.2, strength: 130, ...ZDEF[z.key] })}><b>{z.label}</b><span>{z.desc}</span></button>)}
        </div>}
        {what === 'text' && <div className="cards2 txts">
          {fx.texts.presets.map((p) => (
            <button key={p.key} className="pickcard txt" title={`${p.label} 넣기`} onClick={() => addItem({ kind: 'text', text: '글자를 바꿔 주세요', preset: p.key, font: '', color: '', x: 50, y: 70, size: 100, sx: 100, sy: 100, rot: 0, dur: 2.5, fx: 'pop', sfx: 'pop', sfx_db: 0 })}>
              <i style={{ fontFamily: `'${p.font}'`, color: p.color, background: p.box || undefined, WebkitTextStroke: p.box ? undefined : `4px ${p.line}`, paintOrder: 'stroke fill' }}>강조</i><span>{p.label}</span>
            </button>
          ))}
        </div>}
        {what === 'image' && <>
          <button className="btn" onClick={() => file.current?.click()}><Icon name="image" size={17} />사진 고르기</button>
          <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden multiple onChange={async (e) => { const fs = Array.from(e.target.files || []); e.target.value = ''; for (const f of fs) await addImageFile(f, f.name) }} />
          <div className="muted small">배경이 투명한 PNG도 돼요. 넣은 뒤 화면에서 끌어서 옮기고, 가로·세로 크기를 따로 맞출 수 있어요.</div>
        </>}
        {what === 'sfx' && <>
          {(init?.sfx_groups || []).map((g) => <div key={g.label} className="sfxgroup">
            <h5>{g.label}</h5>
            <div className="sfxgrid">
              {g.keys.filter((k) => init?.sfx[k]).map((k) => { const l = init!.sfx[k]; return (
                <span key={k}><button title={init?.sfx_desc[k]} onClick={() => play(k)}><Icon name="play" size={12} /><em>{l}</em></button><button aria-label={`${l} 넣기`} title="이 자리에 넣기" onClick={() => { addItem({ kind: 'sfx', name: k, dur: 0.5, x: 50, y: 50, sfx_db: 0 }); pickItem(null); play(k) }}><Icon name="plus" size={14} /></button></span>
              ) })}
            </div>
          </div>)}
          <div className="sfxgroup"><h5>내 소리 파일 쓰기</h5>
            <div className="row"><button className="btn sm" onClick={() => void loadMySfx(true)}>폴더 열기</button><button className="btn sm ghost" onClick={() => void loadMySfx()}>새로고침</button></div>
            <div className="muted small">갖고 계신 효과음 파일(mp3·wav)을 폴더에 넣으면 목록 맨 위에 나와요.</div>
          </div>
        </>}
      </div>
      <div className="section">
        <h4>넣은 것 {list.length > 0 && <span className="muted">{list.length}개</span>}</h4>
        {!list.length && <div className="muted small">아직 없어요. 재생하다가 넣고 싶은 순간에 멈추고 위에서 누르면 그 자리에 들어가요.</div>}
        <ul className="itemlist">
          {list.map((i) => (
            <li key={i.id}>
              <button className="go" onClick={() => { pickItem(i.id); setTime(i.at + Math.min(0.4, i.dur / 2)) }}><em>{fmt(i.at)}</em><b>{i.id.startsWith('hl_') ? '자동' : KIND[i.kind]}</b><span>{nameOf(i)}{i.sfx ? ` · ${init?.sfx[i.sfx] || ''}` : ''}</span></button>
              <button className="x" aria-label="지우기" onClick={() => removeItem(i.id)}><Icon name="close" size={13} /></button>
            </li>
          ))}
        </ul>
      </div>
    </>
  )
}

function Edit({ it, total, title }: { it: FxItem; total: number; title: string }) {
  const fx = useStore((s) => s.init!.fx)
  const sfxNames = useStore((s) => s.init!.sfx)
  const time = useStore((s) => s.time)
  const src = useStore((s) => s.srcDims)
  const cv = useStore((s) => s.extras.canvas)
  const [cw, ch] = canvasSize(cv, src.w || 1920, src.h || 1080)
  const autoH = Math.round(((it.w ?? 50) * cw) / (it.ar || 1) / ch)
  const up = (p: Partial<FxItem>) => updateItem(it.id, p)
  const preset = fx.texts.presets.find((p) => p.key === it.preset)
  const focus = it.kind === 'zoom' && it.type !== 'flash' && it.type !== 'mono' && it.type !== 'shake'
  return (
    <>
      <div className="section">
        <div className="edithead"><button className="btn sm ghost" onClick={() => pickItem(null)}><Icon name="left" size={14} />목록</button><b>{KIND[it.kind]} · {title}</b></div>
        {it.kind === 'text' && <>
          <textarea rows={2} value={it.text} aria-label="글자" onChange={(e) => up({ text: e.target.value })} placeholder="화면에 띄울 글자 (엔터로 줄 바꿈)" />
          <div className="chips">{fx.texts.presets.map((p) => <button key={p.key} className={it.preset === p.key ? 'on' : ''} onClick={() => up({ preset: p.key, color: '' })}>{p.label}</button>)}</div>
          <Slider label="글자 크기" value={it.size ?? 100} min={20} max={500} unit="%" base={100} onChange={(v) => up({ size: v })} />
        </>}
        {it.kind === 'image' && <>
          <label className="slide">화면 가득 채우기<div className="seg"><button className={it.full ? 'on' : ''} onClick={() => up({ full: true })}>켜기</button><button className={!it.full ? 'on' : ''} onClick={() => up({ full: false })}>끄기</button></div></label>
          {!it.full && <>
            <Slider label="가로 크기" value={it.w ?? 50} min={3} max={200} unit="%" onChange={(v) => up({ w: v })} />
            <Slider label="세로 크기" hint={it.h ? '' : '사진 비율대로'} value={it.h ?? autoH} min={2} max={200} unit="%" onChange={(v) => up({ h: v })} />
            {!!it.h && <button className="btn sm ghost start" onClick={() => up({ h: null })}>사진 비율대로 되돌리기</button>}
          </>}
        </>}
        {it.kind === 'zoom' && <>
          <div className="chips">{fx.zooms.map((z) => <button key={z.key} className={it.type === z.key ? 'on' : ''} title={z.desc} onClick={() => up({ type: z.key })}>{z.label}</button>)}</div>
          {it.type !== 'flash' && it.type !== 'mono' && <Slider label="세기" value={it.strength ?? 130} min={100} max={300} unit="%" base={130} onChange={(v) => up({ strength: v })} />}
        </>}
        {(it.kind === 'text' || (it.kind === 'image' && !it.full) || focus) && <>
          <Slider label={focus ? '다가갈 곳 높이' : '높이'} hint="바닥에서" value={it.y} min={0} max={100} step={0.5} unit="%" onChange={(v) => up({ y: v })} />
          <Slider label={focus ? '다가갈 곳 좌우' : '좌우'} hint="왼쪽에서" value={it.x} min={0} max={100} step={0.5} unit="%" base={50} onChange={(v) => up({ x: v })} />
          <div className="muted small">화면에서 직접 끌어도 돼요. 방향키로 조금씩 움직일 수 있어요.</div>
        </>}
        <Slider label="시작" value={it.at} min={0} max={Math.max(1, total)} step={0.1} unit="초" onChange={(v) => moveItem(it.id, v)} />
        {it.kind !== 'sfx' && <Slider label="길이" value={it.dur} min={0.2} max={Math.max(3, Math.min(60, total))} step={0.1} unit="초" onChange={(v) => up({ dur: v })} />}
        <div className="row"><button className="btn sm ghost" onClick={() => moveItem(it.id, time)}>지금 장면에서 시작</button>{it.kind !== 'sfx' && <button className="btn sm ghost" disabled={time <= it.at + 0.2} onClick={() => up({ dur: Math.max(0.2, time - it.at) })}>지금 장면에서 끝</button>}</div>
      </div>
      <div className="section">
        {it.kind === 'text' && <>
          <Slider label="글자 가로" value={it.sx ?? 100} min={30} max={300} unit="%" base={100} onChange={(v) => up({ sx: v })} />
          <Slider label="글자 세로" value={it.sy ?? 100} min={30} max={300} unit="%" base={100} onChange={(v) => up({ sy: v })} />
          <Slider label="기울기" value={it.rot ?? 0} min={-45} max={45} unit="°" base={0} onChange={(v) => up({ rot: v })} />
          <label className="slide">글자 색<input type="color" value={it.color || preset?.color || '#ffffff'} onChange={(e) => up({ color: e.target.value })} />{it.color && <button className="btn sm ghost" onClick={() => up({ color: '' })}>기본색</button>}</label>
          <label className="slide">글꼴<select value={it.font || ''} onChange={(e) => up({ font: e.target.value })}><option value="">모양 기본</option>{Object.entries(fx.texts.fonts).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        </>}
        {it.kind === 'image' && <>
          {!it.full && <>
            <Slider label="모서리 둥글게" value={it.round ?? 0} min={0} max={50} unit="%" base={0} onChange={(v) => up({ round: v })} />
            <label className="slide">그림자<div className="seg"><button className={it.shadow ? 'on' : ''} onClick={() => up({ shadow: true })}>켜기</button><button className={!it.shadow ? 'on' : ''} onClick={() => up({ shadow: false })}>끄기</button></div></label>
          </>}
          <Slider label="진하기" value={it.opacity ?? 100} min={5} max={100} unit="%" base={100} onChange={(v) => up({ opacity: v })} />
        </>}
        {(it.kind === 'text' || it.kind === 'image') && <label className="slide">움직임<select value={it.fx} onChange={(e) => up({ fx: e.target.value })}>{Object.entries(it.kind === 'text' ? fx.texts.fx : fx.image_fx).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>}
        {it.kind === 'sfx'
          ? <label className="slide">소리<select value={it.name} onChange={(e) => { up({ name: e.target.value }); play(e.target.value) }}>{Object.entries(sfxNames).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select><button className="btn sm ghost" onClick={() => play(it.name!)}>듣기</button></label>
          : <SfxSelect value={it.sfx || null} onChange={(v) => up({ sfx: v })} />}
        {(it.kind === 'sfx' || it.sfx) && <Slider label="소리 크기" value={it.sfx_db ?? 0} min={-20} max={12} unit="dB" base={0} onChange={(v) => up({ sfx_db: v })} />}
        <div className="row"><button className="btn sm ghost" onClick={() => copyItem(it.id)}>지금 장면에 복제</button><button className="btn sm ghost danger" onClick={() => removeItem(it.id)}>지우기</button></div>
      </div>
    </>
  )
}
