import type { CutLevel } from '../types'

/**
 * '잘라내기' 세기를 눈으로 보여주는 예시 띠. 실제 영상 데이터가 아니라 규칙 설명용 그림이다.
 * k: 0 = 말(남음) · 1 = 무음·추임새(가볍게부터) · 2 = 더듬·반복(보통부터) · 3 = 잡담(세게)
 */
const SEG: { k: 0 | 1 | 2 | 3; n: number; t?: string }[] = [
  { k: 1, n: 5 }, { k: 0, n: 19, t: '안녕하세요' }, { k: 1, n: 6 }, { k: 0, n: 25, t: '오늘은 현장에' }, { k: 2, n: 9 },
  { k: 0, n: 22, t: '직접 나왔습니다' }, { k: 3, n: 10 }, { k: 1, n: 5 }, { k: 0, n: 27, t: '같이 보시죠' }, { k: 1, n: 6 },
]
const POWER: Record<CutLevel, number> = { none: 0, gentle: 1, normal: 2, strong: 3 }
const h = (i: number, talk: boolean) => talk ? 26 + Math.abs(Math.sin(i * 1.7) * 46 + Math.sin(i * 0.61) * 26) : 7 + Math.abs(Math.sin(i * 2.3)) * 9

export default function CutStrip({ cut }: { cut: CutLevel }) {
  let i = 0
  return (
    <div className="cutstrip" aria-hidden="true">
      {SEG.map((s, j) => {
        const gone = s.k > 0 && s.k <= POWER[cut]
        const start = i; i += s.n
        return (
          <div key={j} className={`cs ${s.k === 0 ? 'talk' : 'rest'} ${gone ? 'gone' : ''}`} style={{ flexGrow: gone ? 0.001 : s.n }}>
            <div className="wave">{Array.from({ length: s.n }, (_, x) => <i key={x} style={{ height: `${h(start + x, s.k === 0 || s.k >= 2)}%` }} />)}</div>
            <div className="cap">{s.t}</div>
          </div>
        )
      })}
    </div>
  )
}
