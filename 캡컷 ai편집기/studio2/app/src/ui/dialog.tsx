/** 앱 안 확인·입력 창 — 브라우저 기본 창(window.confirm/prompt)을 대신한다. */
import { useEffect, useRef, useState } from 'react'

interface Req { title: string; body?: string; ok: string; danger?: boolean; input?: string; done: (v: string | null) => void }
let push: ((r: Req | null) => void) | null = null

export const confirmBox = (title: string, opt: { body?: string; ok?: string; danger?: boolean } = {}) =>
  new Promise<boolean>((res) => (push ? push({ title, ok: '확인', ...opt, done: (v) => res(v !== null) }) : res(false)))
export const promptBox = (title: string, placeholder: string, ok = '만들기') =>
  new Promise<string | null>((res) => (push ? push({ title, ok, input: placeholder, done: res }) : res(null)))

export default function DialogHost() {
  const [r, setR] = useState<Req | null>(null)
  const [v, setV] = useState('')
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { push = (x) => { setV(''); setR(x) }; return () => { push = null } }, [])
  useEffect(() => { if (r) ref.current?.showModal() }, [r])
  if (!r) return null
  const close = (out: string | null) => { ref.current?.close(); setR(null); r.done(out) }
  const ready = r.input === undefined || !!v.trim()
  return (
    <dialog ref={ref} className="dialog" onCancel={(e) => { e.preventDefault(); close(null) }} aria-label={r.title}>
      <form onSubmit={(e) => { e.preventDefault(); if (ready) close(v.trim()) }}>
        <h3>{r.title}</h3>
        {r.body && <p>{r.body}</p>}
        {r.input !== undefined && <input className="input" autoFocus value={v} placeholder={r.input} onChange={(e) => setV(e.target.value)} />}
        <div className="acts">
          <button type="button" className="btn" onClick={() => close(null)}>취소</button>
          <button type="submit" className={`btn ${r.danger ? 'danger' : 'primary'}`} disabled={!ready}>{r.ok}</button>
        </div>
      </form>
    </dialog>
  )
}
