/** 줌·사진의 화면 상태 — 엔진 autoedit/fx.py · compose.py 와 **같은 수식** (tests/test_fx.py 가 값을 맞대어 본다). */

interface Z { type?: string; at: number; dur: number; x: number; y: number; strength?: number }
interface I { at: number; dur: number; fx?: string; opacity?: number }
interface C { ratio?: string; w?: number; h?: number; res?: number; fit?: string; cx?: number; cy?: number; zoom?: number }

const clip = (v: number, a = 0, b = 1) => (v < a ? a : v > b ? b : v)
const smooth = (u: number) => { u = clip(u); return u * u * (3 - 2 * u) }
const out3 = (u: number) => { u = clip(u); return 1 - (1 - u) ** 3 }

export interface ZoomState { z: number; fx: number; fy: number; dx: number; dy: number; flash: number; mono: number; lines: number }

export function zoomState(zooms: Z[], t: number): ZoomState | null {
  let any = false
  const s: ZoomState = { z: 1, fx: 0.5, fy: 0.5, dx: 0, dy: 0, flash: 0, mono: 0, lines: 0 }
  for (const it of zooms) {
    const u = t - it.at, d = it.dur
    if (u < 0 || u >= d) continue
    any = true
    const st = it.strength ?? 130
    const k = st / 100 - 1
    let zi = 1
    switch (it.type) {
      case 'punch': zi = 1 + k * Math.min(out3(u / 0.16), smooth((d - u) / 0.26)); break
      case 'push': { const tail = Math.min(0.35, d * 0.25); zi = 1 + k * Math.min(smooth(u / Math.max(0.1, d - tail)), smooth((d - u) / tail)); break }
      case 'pull': zi = 1 + k * (1 - smooth(u / d)); break
      case 'surprise': {
        const step = 0.34 * out3(u / 0.09) + 0.33 * out3((u - 0.2) / 0.09) + 0.33 * out3((u - 0.4) / 0.09)
        zi = 1 + k * Math.min(step, smooth((d - u) / 0.2))
        const a = 0.012 * Math.max(0, 1 - u / 0.9)
        s.dx += a * Math.sin(u * 71); s.dy += a * Math.cos(u * 59); break
      }
      case 'shake': {
        zi = 1.05
        const a = 0.018 * (st / 130) * (1 - u / d)
        s.dx += a * Math.sin(u * 67); s.dy += a * Math.cos(u * 53); break
      }
      case 'pulse': zi = 1 + k * 0.5 * (1 - out3((u * 2) % 1)) * smooth((d - u) / 0.15); break
      case 'flash': s.flash = Math.max(s.flash, (1 - u / d) ** 2); break
      case 'mono': s.mono = Math.max(s.mono, Math.min(smooth(u / 0.12), smooth((d - u) / 0.12))); break
      case 'lines':
        zi = 1 + k * 0.5 * Math.min(out3(u / 0.12), smooth((d - u) / 0.15))
        s.lines = Math.max(s.lines, Math.min(out3(u / 0.08), smooth((d - u) / 0.12))); break
    }
    if (zi > s.z) { s.z = zi; s.fx = it.x / 100; s.fy = 1 - it.y / 100 }
  }
  return any ? s : null
}

export function zoomMatrix(st: ZoomState, w: number, h: number): [number, number, number] {
  const z = Math.max(1, st.z)
  return [z, clip(st.fx * w * (1 - z) + st.dx * w, w * (1 - z), 0), clip(st.fy * h * (1 - z) + st.dy * w, h * (1 - z), 0)]
}

export interface ImageState { s: number; a: number; ox: number; oy: number }
export function imageState(it: I, t: number): ImageState | null {
  const u = t - it.at, d = it.dur
  if (u < 0 || u >= d) return null
  let s = 1, a = 1, ox = 0, oy = 0
  const end = smooth((d - u) / Math.min(0.22, d * 0.3))
  switch (it.fx) {
    case 'fade': a = Math.min(smooth(u / 0.35), end); break
    case 'slide': ox = -0.35 * (1 - out3(u / 0.35)); a = Math.min(smooth(u / 0.2), end); break
    case 'up': oy = 0.25 * (1 - out3(u / 0.35)); a = Math.min(smooth(u / 0.2), end); break
    case 'zoom': s = 1 + 0.1 * (u / d); a = Math.min(smooth(u / 0.25), end); break
    case 'none': break
    default: {
      const p = clip(u / 0.3), c = 1.70158
      s = p < 1 ? Math.max(0, 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2) : 1
      a = Math.min(1, u / 0.1) * end
    }
  }
  return { s, a: clip(a) * (it.opacity ?? 100) / 100, ox, oy }
}

const RATIOS: Record<string, number> = { '9:16': 9 / 16, '16:9': 16 / 9, '1:1': 1, '4:5': 4 / 5, '3:4': 3 / 4 }
export function canvasSize(cv: C, W: number, H: number): [number, number] {
  let w: number, h: number
  if (cv.ratio === 'custom') { w = cv.w || 1080; h = cv.h || 1920 } else {
    const r = RATIOS[cv.ratio || 'src'] || W / H
    const short = cv.res || Math.min(W, H)
    ;[w, h] = r >= 1 ? [short * r, short] : [short, short / r]
    const k = Math.min(1, 4096 / Math.max(w, h))
    w *= k; h *= k
  }
  return [Math.max(2, Math.round(w / 2) * 2), Math.max(2, Math.round(h / 2) * 2)]
}
/** 원본을 화면에 놓는 (배율, 왼쪽, 위) */
export function baseRect(cv: C, sw: number, sh: number, w: number, h: number): [number, number, number] {
  const k = ((cv.fit || 'cover') === 'cover' ? Math.max(w / sw, h / sh) : Math.min(w / sw, h / sh)) * (cv.zoom || 100) / 100
  return [k, (w - sw * k) * (cv.cx ?? 50) / 100, (h - sh * k) * (cv.cy ?? 50) / 100]
}
