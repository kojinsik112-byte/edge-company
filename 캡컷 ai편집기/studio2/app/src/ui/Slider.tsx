import { useEffect, useState } from 'react'

/** 막대 + 한 칸 버튼 + 숫자 입력 — 대충은 끌고, 세밀하게는 눌러서. 이름을 두 번 누르면 기본값. */
export default function Slider({ label, value, min, max, step = 1, unit = '', base, onChange, hint }: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string; base?: number; hint?: string; onChange: (v: number) => void
}) {
  const [txt, setTxt] = useState<string | null>(null)
  useEffect(() => { setTxt(null) }, [value])
  const dec = step < 1 ? (step < 0.1 ? 2 : 1) : 0
  const put = (v: number) => { if (isFinite(v)) onChange(Number(Math.min(max, Math.max(min, v)).toFixed(2))) }
  const commit = () => { if (txt !== null && txt.trim() !== '') put(Number(txt)); setTxt(null) }
  return (
    <div className="slider">
      <span className="nm" title={base !== undefined ? '두 번 누르면 기본값' : undefined} onDoubleClick={() => base !== undefined && put(base)}>{label}{hint && <em>{hint}</em>}</span>
      <span className="num">
        <button aria-label={`${label} 줄이기`} onClick={() => put(value - step)}>−</button>
        <input aria-label={label} value={txt ?? value.toFixed(dec)} inputMode="decimal" onChange={(e) => setTxt(e.target.value)} onFocus={(e) => e.target.select()}
          onBlur={commit} onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); if (e.key === 'ArrowUp') { e.preventDefault(); put(value + step) } if (e.key === 'ArrowDown') { e.preventDefault(); put(value - step) } }} />
        <i>{unit}</i>
        <button aria-label={`${label} 늘리기`} onClick={() => put(value + step)}>+</button>
      </span>
      <input type="range" aria-label={`${label} 막대`} min={min} max={max} step={step} value={value} onChange={(e) => put(Number(e.target.value))} />
    </div>
  )
}
