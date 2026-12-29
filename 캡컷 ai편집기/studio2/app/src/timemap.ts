/** 원본 시간 ↔ 편집본 시간 변환 (서버 autoedit/timeline.py 와 같은 규칙). */
import type { Caption, Seg, Sentence, Word } from './types'

const EPS = 1e-6

export function normalizeKeep(keep: Seg[], total: number): Seg[] {
  const segs = keep
    .map(([a, b]) => [Math.max(0, a), Math.min(total, b)] as Seg)
    .filter(([a, b]) => b - a >= 0.15)
    .sort((x, y) => x[0] - y[0])
  const out: Seg[] = []
  for (const [a, b] of segs) {
    const last = out[out.length - 1]
    if (last && a <= last[1] + 0.02) last[1] = Math.max(last[1], b)
    else out.push([a, b])
  }
  return out
}

export function toSource(t: number, keep: Seg[]): number {
  let acc = 0
  for (const [a, b] of keep) {
    const d = b - a
    if (t <= acc + d + EPS) return a + Math.max(0, t - acc)
    acc += d
  }
  return keep.length ? keep[keep.length - 1][1] : t
}

export function toEdit(t: number, keep: Seg[]): number | null {
  let acc = 0
  for (const [a, b] of keep) {
    if (a - EPS <= t && t <= b + EPS) return acc + (Math.min(Math.max(t, a), b) - a)
    acc += b - a
  }
  return null
}

/** 잘린 곳에 떨어진 시각 → 가장 가까운 남은 경계의 편집본 시각 */
export function snap(t: number, keep: Seg[]): number {
  const v = toEdit(t, keep)
  if (v !== null) return v
  let best = 0
  let bestD = Infinity
  let acc = 0
  for (const [a, b] of keep) {
    for (const [src, dst] of [[a, acc], [b, acc + (b - a)]] as [number, number][]) {
      if (Math.abs(src - t) < bestD) { bestD = Math.abs(src - t); best = dst }
    }
    acc += b - a
  }
  return best
}

export function editDuration(keep: Seg[]): number {
  return keep.reduce((s, [a, b]) => s + (b - a), 0)
}

/** 남긴 구간 − 끈 문장 구간 */
export function subtract(base: Seg[], off: Seg[]): Seg[] {
  const o = [...off].sort((x, y) => x[0] - y[0])
  const out: Seg[] = []
  for (const [a, b] of base) {
    let cur = a
    for (const [x, y] of o) {
      if (y <= cur || x >= b) continue
      if (x > cur) out.push([cur, x])
      cur = Math.max(cur, y)
    }
    if (cur < b) out.push([cur, b])
  }
  return out
}

/** 분석 결과(편집본 시간 자막) → 대본 문장(원본 시간) */
export function sentencesFromCaptions(caps: Caption[], keep: Seg[]): Sentence[] {
  return caps.map((c, i) => {
    const words: Word[] = (c.words || []).map((w) => ({ ...w, start: toSource(w.start, keep), end: toSource(w.end, keep) }))
    const emph: Record<number, Sentence['emph'][number]> = {}
    for (const [k, v] of Object.entries(c.emph || {})) emph[Number(k)] = v
    return {
      id: `s${i}_${Math.round(c.start * 1000)}`,
      srcStart: toSource(c.start, keep),
      srcEnd: toSource(c.end, keep),
      text: c.text,
      words,
      emph,
      pos: c.pos,
      align: c.align,
      sfx: c.sfx,
      zoom: c.zoom,
      size: c.size ?? null,
      dy: c.dy ?? null,
      off: false,
    }
  })
}

/** 대본 문장(원본 시간) → 지금 컷 기준 편집본 자막 (끈 문장 제외) */
export function captionsFromSentences(sents: Sentence[], keep: Seg[]): Caption[] {
  const out: Caption[] = []
  for (const s of sents) {
    if (s.off) continue
    const mid = (s.srcStart + s.srcEnd) / 2
    if (toEdit(mid, keep) === null) continue
    const words = s.words
      .filter((w) => toEdit((w.start + w.end) / 2, keep) !== null)
      .map((w) => ({ ...w, start: snap(w.start, keep), end: snap(w.end, keep) }))
    const start = words.length ? words[0].start : snap(s.srcStart, keep)
    const end = Math.max(words.length ? words[words.length - 1].end : snap(s.srcEnd, keep), start + 0.3)
    const emph: Record<string, Sentence['emph'][number]> = {}
    for (const [k, v] of Object.entries(s.emph)) emph[String(k)] = v
    out.push({
      start, end, text: s.text,
      words: words.length === s.text.split(/\s+/).length ? words : [],
      emph: Object.keys(emph).length ? emph : null,
      pos: s.pos, align: s.align, sfx: s.sfx, zoom: s.zoom, size: s.size ?? null, dy: s.dy ?? null,
    })
  }
  return out
}

export function fmt(t: number): string {
  if (!isFinite(t) || t < 0) t = 0
  const m = Math.floor(t / 60)
  const s = Math.floor(t % 60)
  const d = Math.floor((t % 1) * 10)
  return `${m}:${String(s).padStart(2, '0')}.${d}`
}

export function fmtDur(t: number): string {
  const m = Math.floor(t / 60)
  const s = Math.round(t % 60)
  return m ? `${m}분 ${s}초` : `${s}초`
}
