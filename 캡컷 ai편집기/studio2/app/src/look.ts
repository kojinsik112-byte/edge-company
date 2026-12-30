/** 실시간 보정 — 재생 중인 영상에 피부·조명·색감을 GPU 로 바로 입힌다. 계산은 엔진 beauty.py 와 같은 식(피부결만 표본 수를 줄인 근사). */
import type { Look } from './types'

export interface FaceTrack { t: number[]; v: number[][]; skin: number[] }
type Live = { v: number[]; a: number; skin: number[] }

/** beauty.Track.at 과 같은 식 */
function at(k: FaceTrack, t: number): Live | null {
  const n = k.t.length
  if (!n || t < k.t[0] - 0.3 || t > k.t[n - 1] + 0.3) return null
  const a = Math.max(0, Math.min(1, (t - k.t[0] + 0.3) / 0.3, (k.t[n - 1] + 0.3 - t) / 0.3))
  if (a <= 0.01) return null
  let lo = 0, hi = n
  while (lo < hi) { const m = (lo + hi) >> 1; if (k.t[m] < t) lo = m + 1; else hi = m }
  if (lo <= 0) return { v: k.v[0], a, skin: k.skin }
  if (lo >= n) return { v: k.v[n - 1], a, skin: k.skin }
  const u = (t - k.t[lo - 1]) / Math.max(1e-6, k.t[lo] - k.t[lo - 1])
  return { v: k.v[lo].map((x, i) => k.v[lo - 1][i] * (1 - u) + x * u), a, skin: k.skin }
}
export const liveFaces = (tracks: FaceTrack[], t: number) =>
  tracks.map((k) => at(k, t)).filter((x): x is Live => !!x).sort((p, q) => q.v[2] - p.v[2]).slice(0, 4)

const VS = `#version 300 es
void main(){ vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2. - 1., 0., 1.); }`
const HEAD = `#version 300 es
precision highp float; precision highp int;
out vec4 o; uniform vec2 uOut, uSrc;      // 그리는 크기 · 영상 크기(px)
uniform int uN; uniform vec4 uBox[4]; uniform vec4 uEye[4]; uniform vec4 uMouth[4]; uniform vec4 uSkin[4]; // uSkin.w = 세기
const vec3 L = vec3(.299, .587, .114);
float ell(vec2 p, vec2 c, vec2 r, float e){ float u = clamp((1. + e / 2. - length((p - c) / r)) / e, 0., 1.); return u * u * (3. - 2. * u); }
vec3 ycc(vec3 c){ float y = dot(c, L); return vec3(y, (c.r - y) * .713 + .5, (c.b - y) * .564 + .5); }
vec3 rgb(vec3 y){ float r = y.y - .5, b = y.z - .5; return vec3(y.x + 1.403 * r, y.x - .714 * r - .344 * b, y.x + 1.773 * b); }
`
const COPY = HEAD + `uniform sampler2D A; void main(){ vec2 u = gl_FragCoord.xy / uOut, d = .25 / uOut;
 o = (texture(A, u + d) + texture(A, u - d) + texture(A, u + vec2(d.x, -d.y)) + texture(A, u + vec2(-d.x, d.y))) / 4.; }`
const MASK = HEAD + `uniform sampler2D A; void main(){ vec2 u = gl_FragCoord.xy / uOut, p = u * uSrc; vec3 m = vec3(0.);
 vec3 s = vec3(0.); float w = 0.; for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){ float k = exp(-float(x * x + y * y) * .5); s += ycc(texture(A, u + vec2(x, y) * .8 / uOut).rgb) * k; w += k; } s = s / w * 255.;
 for (int i = 0; i < uN; i++){ vec4 b = uBox[i]; vec3 c = uSkin[i].rgb; float f = b.z, g = b.w, a = uSkin[i].w;
  if (p.x < b.x - f * .45 || p.x > b.x + f * 1.45 || p.y < b.y - g * .35 || p.y > b.y + g * 1.75) continue;
  vec2 q = vec2(b.x + f / 2., b.y + g * .47);
  float geo = max(ell(p, q, vec2(f * .62, g * .66), .35), .9 * ell(p, q + vec2(0., g * .72), vec2(f * .62, g * .58), .6));
  vec2 dc = s.yz - c.yz; float col = exp(-dot(dc, dc) / 242.), lum = clamp((s.x - c.x * .38) / (c.x * .22 + 1.), 0., 1.);
  vec2 e1 = uEye[i].xy, e2 = uEye[i].zw; vec2 er = vec2(f * .145, g * .07);
  float hole = max(max(ell(p, e1, er, .6), ell(p, e2, er, .6)), ell(p, uMouth[i].xy, vec2(f * .23, g * .09), .6));
  float em = max(ell(p, e1, vec2(f * .13, g * .055), .7), ell(p, e2, vec2(f * .13, g * .055), .7));
  float ub = max(ell(p, e1 + vec2(0., g * .1), vec2(f * .15, g * .055), .9), ell(p, e2 + vec2(0., g * .1), vec2(f * .15, g * .055), .9));
  m = max(m, vec3(geo * col * lum * (1. - hole), em, ub) * a); }
 o = vec4(m, 1.); }`
// 가로/세로 흐림: R·G·B 마다 다른 폭
const BLUR = HEAD + `uniform sampler2D A; uniform vec2 uDir; uniform vec3 uSig; uniform int uLum; void main(){ vec2 u = gl_FragCoord.xy / uOut; vec3 s = vec3(0.), w = vec3(0.);
 vec3 q = 1. / (2. * max(uSig * uSig, vec3(1e-4))); int R = int(ceil(max(uSig.x, max(uSig.y, uSig.z)) * 2.6));
 for (int i = -R; i <= R; i++){ vec3 c = texture(A, u + uDir * float(i) / uOut).rgb; if (uLum == 1) c = vec3(dot(c, L)); vec3 k = exp(-float(i * i) * q); s += c * k; w += k; }
 o = vec4(s / w, 1.); }`
const BILAT = HEAD + `uniform sampler2D A; uniform float uSs, uSc; void main(){ vec2 u = gl_FragCoord.xy / uOut; vec3 c = texture(A, u).rgb, s = c; float w = 1., st = uSs * 1.5 / 4.;
 for (int y = -4; y <= 4; y++) for (int x = -4; x <= 4; x++){ if (x * x + y * y > 17 || (x == 0 && y == 0)) continue; vec2 d = vec2(x, y) * st; vec3 q = texture(A, u + d / uOut).rgb, e = abs(q - c); float l = (e.r + e.g + e.b) * 255.;
  float k = exp(-dot(d, d) / (2. * uSs * uSs) - l * l / (2. * uSc * uSc)); s += q * k; w += k; } o = vec4(s / w, 1.); }`
const DELTA = HEAD + `uniform sampler2D A, B, C, D, E; uniform vec4 uK; void main(){ vec2 u = gl_FragCoord.xy / uOut, p = u * uSrc; vec3 s = texture(A, u).rgb, v = s; vec3 m = texture(C, u).rgb;
 float sm = uK.x, wh = uK.y, tn = uK.z, ey = uK.w; if (max(m.r, max(m.g, m.b)) < .002){ o = vec4(vec3(128. / 255.), 1.); return; }
 int n = 0; float bd = 1e9; for (int i = 0; i < uN; i++){ float d = length((p - uBox[i].xy - uBox[i].zw / 2.) / uBox[i].zw); if (d < bd){ bd = d; n = i; } }
 if (sm > 0.) v += (texture(B, u).rgb - s) * min(1., .35 + .65 * sm);
 if (tn > 0.){ vec3 y = ycc(clamp(v, 0., 1.)); y.yz += (uSkin[n].yz / 255. - y.yz) * .5 * tn; vec2 g = texture(D, u).rg; y.x += clamp(g.x - g.y, -.06, .06) * .7 * tn; v = rgb(y); }
 if (wh > 0.){ vec3 q = clamp(v, 0., 1.); q += .42 * wh * q * (1. - q) * (1.25 - .5 * q); float g = dot(q, vec3(.2126, .7152, .0722)); v = g + (q - g) * (1. - .2 * wh); }
 vec3 d = (v - s) * m.r;
 if (ey > 0.){ vec3 cr = (s - texture(E, u).rgb) * .55 + .24 * s * (1. - s); d += cr * m.g * ey + .16 * s * (1. - s) * m.b * m.r * ey; }
 o = vec4(d + 128. / 255., 1.); }`
const LIGHT = `uniform sampler2D A, B; uniform float uFace, uSpot; uniform int uSkinOn;
vec3 base(vec2 u){ vec3 c = texture(A, u).rgb; if (uSkinOn == 1) c = clamp(c + texture(B, u).rgb - 128. / 255., 0., 1.); if (uFace <= 0. && uSpot <= 0.) return c;
 vec2 p = u * uSrc; float near = 0., wide = 0., am = 0.;
 for (int i = 0; i < uN; i++){ vec4 b = uBox[i]; float a = uSkin[i].w, f = max(b.z, b.w * .75); vec2 d = p - vec2(b.x + b.z / 2., b.y + b.w * .48);
  near = max(near, a * exp(-(d.x * d.x + d.y * d.y * .7225) / (2. * f * f))); d.y = (d.y - b.w * .35) * .8; wide = max(wide, a * exp(-dot(d, d) / (2. * 1.8225 * f * f))); am = max(am, a); }
 if (uSpot > 0.){ vec2 q = (u - .5) / vec2(.36, .40); float k = clamp((am - wide + (1. - am) * (1. - exp(-dot(q, q) / 2.))) * uSpot, 0., 1.); c = mix(c, pow(c, vec3(1.25)) * .42, k); }
 if (uFace > 0.) c = mix(c, 1. - pow(1. - c, vec3(1.75)), clamp(near * uFace * .55, 0., 1.));
 return c; }
`
const EYE = HEAD + LIGHT + `uniform vec4 uRoi[4]; void main(){ int i = int(gl_FragCoord.x / 48.); vec2 q = vec2(mod(gl_FragCoord.x, 48.) / 48., gl_FragCoord.y / 32.); vec4 r = uRoi[i]; float s = 0., w = 0.;
 for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){ float k = exp(-float(x * x + y * y) * .4); s += dot(base((r.xy + (q * 2. - 1.) * r.zw) / uSrc + vec2(x, y) * r.z / 24. / uSrc), L) * k; w += k; } o = vec4(vec3(s / w), 1.); }`
const FINAL = HEAD + LIGHT + `uniform vec4 uGrade; uniform float uSpark; uniform vec4 uIris[4]; uniform vec4 uIrisB[4]; uniform vec4 uRoi[4]; uniform float uFlip;
 void main(){ vec2 u = gl_FragCoord.xy / uOut; if (uFlip > 0.) u.y = 1. - u.y; vec2 p = u * uSrc; vec3 c = base(u);
 for (int i = 0; i < 4; i++){ float op = uIris[i].w, r = uIris[i].z; if (op <= 0.) continue; vec2 d = p - uIris[i].xy; if (length(d) > r * 3.) continue;
  float lo = uIrisB[i].x, hi = uIrisB[i].y, k = uSpark * uIrisB[i].z; vec3 fine = vec3(0.); for (int j = 0; j < 8; j++){ float t = float(j) * .7854; fine += base((p + vec2(cos(t), sin(t)) * r * .6) / uSrc); } fine = (fine + c) / 9.;
  vec2 e = (p - uRoi[i].xy) / (uRoi[i].zw * .62); float dark = clamp((lo + (hi - lo) * .42 - dot(c, L)) / ((hi - lo) * .42), 0., 1.) * exp(-dot(e, e));
  float glow = ell(p, uIris[i].xy, vec2(r), .5) * clamp(dark * 1.6, 0., 1.) * clamp(d.y / r * .7 + .45, 0., 1.);
  vec3 high = clamp(c - fine, 0., 60. / 255.) * ell(p, uIris[i].xy, vec2(r * 1.15), .5);
  vec2 a = d + r * vec2(.34, .38), b = d - r * vec2(.36, .34); float w = clamp(exp(-dot(a, a) / (2. * r * r * .0361)) + .45 * exp(-dot(b, b) / (2. * r * r * .0121)), 0., 1.) * min(1., .9 * k) * op;
  vec3 n = c + (c * glow * .55 + high * .9) * k * op; c = clamp(n + (245. / 255. - n) * w, 0., 1.); }
 float b = uGrade.x, ct = uGrade.y, wm = uGrade.z, st = uGrade.w;
 if (b != 0. || ct != 0. || wm != 0.){ vec3 x = c, y = pow(x, vec3(exp2(-.75 * b))); y = clamp(y + 2.2 * ct * (y - .5) * y * (1. - y), 0., 1.); vec3 t = y * vec3(1. + .08 * wm, 1. + .01 * wm, 1. - .10 * wm);
  if (wm != 0.){ vec3 k = clamp((x - .85) / .15, 0., 1.); k *= k * .7; t = t * (1. - k) + y * k; } c = clamp(t, 0., 1.); }
 if (st != 0.){ float k = 1. + st * (st > 0. ? .6 : 1.); c = clamp(c * k + dot(c, vec3(.2126, .7152, .0722)) * (1. - k), 0., 1.); }
 o = vec4(c, 1.); }`
const SHARP = HEAD + `uniform sampler2D A; uniform float uA, uSs; void main(){ vec2 u = gl_FragCoord.xy / uOut; u.y = 1. - u.y; vec3 c = texture(A, u).rgb, s = vec3(0.); float w = 0.;
 for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++){ vec2 d = vec2(x, y) * uSs; float k = exp(-float(x * x + y * y) * .5); s += texture(A, u + d / uOut).rgb * k; w += k; } o = vec4(clamp(c + uA * (c - s / w), 0., 1.), 1.); }`

interface Prog { p: WebGLProgram; u: Map<string, WebGLUniformLocation | null> }
interface Tex { t: WebGLTexture; f: WebGLFramebuffer; w: number; h: number }

export class LookGL {
  private gl: WebGL2RenderingContext
  private progs = new Map<string, Prog>()
  private tex = new Map<string, Tex>()
  private vid: WebGLTexture
  private size = [0, 0]
  lost = false

  canvas: HTMLCanvasElement

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas
    const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false, preserveDrawingBuffer: true, powerPreference: 'high-performance' })
    if (!gl) throw new Error('webgl2')
    this.gl = gl
    canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); this.lost = true })
    this.vid = this.newTex()
    gl.bindVertexArray(gl.createVertexArray())
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL)
  }

  dispose() { this.gl.getExtension('WEBGL_lose_context')?.loseContext(); this.lost = true }

  private newTex() {
    const gl = this.gl, t = gl.createTexture()!
    gl.bindTexture(gl.TEXTURE_2D, t)
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v)
    return t
  }
  private target(name: string, w: number, h: number): Tex {
    const gl = this.gl
    let x = this.tex.get(name)
    if (!x) { x = { t: this.newTex(), f: gl.createFramebuffer()!, w: 0, h: 0 }; this.tex.set(name, x) }
    if (x.w !== w || x.h !== h) {
      gl.bindTexture(gl.TEXTURE_2D, x.t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null)
      gl.bindFramebuffer(gl.FRAMEBUFFER, x.f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, x.t, 0)
      x.w = w; x.h = h
    }
    return x
  }
  private prog(src: string): Prog {
    let q = this.progs.get(src)
    if (q) return q
    const gl = this.gl, p = gl.createProgram()!
    for (const [type, code] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, src]] as const) {
      const s = gl.createShader(type)!
      gl.shaderSource(s, code); gl.compileShader(s)
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s) || 'shader')
      gl.attachShader(p, s)
    }
    gl.linkProgram(p)
    q = { p, u: new Map() }
    this.progs.set(src, q)
    return q
  }
  /** 한 번 그리기. u: 숫자=float, 배열 2·3·4=vec, {i}=int, {v4}=vec4[] */
  private pass(src: string, out: Tex | null, texs: WebGLTexture[], u: Record<string, number | number[] | { i: number } | { v4: number[] }>, scissor?: number[]) {
    const gl = this.gl, q = this.prog(src)
    gl.useProgram(q.p)
    const w = out ? out.w : this.canvas.width, h = out ? out.h : this.canvas.height
    gl.bindFramebuffer(gl.FRAMEBUFFER, out ? out.f : null)
    gl.viewport(0, 0, w, h)
    if (scissor) { gl.enable(gl.SCISSOR_TEST); const [a, b, c, d] = scissor, x = Math.floor(a * w), y = Math.floor(b * h); gl.scissor(x, y, Math.ceil(c * w) - x, Math.ceil(d * h) - y) } else gl.disable(gl.SCISSOR_TEST)
    const loc = (n: string) => { if (!q.u.has(n)) q.u.set(n, gl.getUniformLocation(q.p, n)); return q.u.get(n)! }
    texs.forEach((t, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t); gl.uniform1i(loc('ABCDE'[i]), i) })
    gl.uniform2f(loc('uOut'), w, h)
    for (const [k, v] of Object.entries(u)) {
      const l = loc(k)
      if (!l) continue
      if (typeof v === 'number') gl.uniform1f(l, v)
      else if (Array.isArray(v)) { if (v.length === 2) gl.uniform2fv(l, v); else if (v.length === 3) gl.uniform3fv(l, v); else gl.uniform4fv(l, v) }
      else if ('i' in v) gl.uniform1i(l, v.i)
      else gl.uniform4fv(l, v.v4)
    }
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  /** 영상의 지금 장면에 보정을 입혀 캔버스에 그린다 */
  draw(src: TexImageSource, W: number, H: number, look: Look, faces: Live[], cw: number, ch: number) {
    const gl = this.gl
    if (this.lost || !W || !H) return
    const c = this.canvas
    if (c.width !== cw || c.height !== ch) { c.width = cw; c.height = ch }
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.vid)
    if (this.size[0] !== W || this.size[1] !== H) { this.size = [W, H]; gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src) }
    else gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, src)

    const K = (n: keyof Look) => (look[n] || 0) / 100
    const v4 = (f: (l: Live) => number[]) => ({ v4: [...faces.flatMap(f), ...Array<number>(16).fill(0)].slice(0, 16) })
    const S = [W, H]
    const F = {
      uSrc: S, uN: { i: faces.length }, uBox: v4(({ v }) => [v[0] * W, v[1] * H, v[2] * W, v[3] * H]), uEye: v4(({ v }) => [v[4] * W, v[5] * H, v[6] * W, v[7] * H]),
      uMouth: v4(({ v }) => [(v[10] + v[12]) / 2 * W, (v[11] + v[13]) / 2 * H, 0, 0]), uSkin: v4(({ a, skin }) => [skin[0], skin[1], skin[2], a]),
    }
    const skinOn = faces.length > 0 && (K('smooth') > 0 || K('white') > 0 || K('tone') > 0 || K('eyes') > 0)
    let delta: Tex | null = null
    if (skinOn) {
      const fw = faces[0].v[2] * W, r = Math.min(1, 300 / fw), sw = Math.max(8, Math.round(W * r)), sh = Math.max(8, Math.round(H * r)), f = fw * r
      const box = [1, 1, 0, 0]
      for (const { v } of faces) { box[0] = Math.min(box[0], v[0] - v[2] * 0.5); box[1] = Math.min(box[1], v[1] - v[3] * 0.4); box[2] = Math.max(box[2], v[0] + v[2] * 1.5); box[3] = Math.max(box[3], v[1] + v[3] * 1.8) }
      const sc = box.map((x) => Math.min(1, Math.max(0, x)))
      const small = this.target('small', sw, sh)
      this.pass(COPY, small, [this.vid], F)
      const mw = Math.ceil(sw / 2), mh = Math.ceil(sh / 2), m1 = this.target('m1', mw, mh), m2 = this.target('m2', mw, mh), ms = Math.max(1, f * 0.012) / 2
      this.pass(MASK, m1, [small.t], F)
      this.pass(BLUR, m2, [m1.t], { uDir: [1, 0], uSig: [ms, 0, 0], uLum: { i: 0 } })
      this.pass(BLUR, m1, [m2.t], { uDir: [0, 1], uSig: [ms, 0, 0], uLum: { i: 0 } })
      let soft = small
      if (K('smooth') > 0) {
        const b1 = this.target('b1', sw, sh), b2 = this.target('b2', sw, sh), u = { uSs: f * 0.016 + 1.2, uSc: 14 + 22 * K('smooth') }
        this.pass(BILAT, b1, [small.t], u, sc); this.pass(BILAT, b2, [b1.t], u, sc); soft = b2
      }
      const qw = Math.ceil(sw / 4), qh = Math.ceil(sh / 4), q0 = this.target('q0', qw, qh), q1 = this.target('q1', qw, qh), q2 = this.target('q2', qw, qh), e1 = this.target('e1', qw, qh)
      if (K('tone') > 0) {
        const sg = [f * 0.05 / 4, f * 0.018 / 4, 0.1]
        this.pass(COPY, q0, [soft.t], F, sc); this.pass(BLUR, q1, [q0.t], { uDir: [1, 0], uSig: sg, uLum: { i: 1 } }, sc); this.pass(BLUR, q2, [q1.t], { uDir: [0, 1], uSig: sg, uLum: { i: 0 } }, sc)
      }
      if (K('eyes') > 0) {
        const s = (f * 0.02 + 0.8) / 4, sg = [s, s, s]
        this.pass(COPY, q0, [small.t], F, sc); this.pass(BLUR, q1, [q0.t], { uDir: [1, 0], uSig: sg, uLum: { i: 0 } }, sc); this.pass(BLUR, e1, [q1.t], { uDir: [0, 1], uSig: sg, uLum: { i: 0 } }, sc)
      }
      delta = this.target('delta', sw, sh)
      this.pass(DELTA, delta, [small.t, soft.t, m1.t, q2.t, e1.t], { ...F, uK: [K('smooth'), K('white'), K('tone'), K('eyes')] })
    }
    const lit = { ...F, uFace: K('face'), uSpot: K('spot'), uSkinOn: { i: delta ? 1 : 0 } }
    const two = [this.vid, delta ? delta.t : this.vid]

    // 눈동자 자리: 눈 둘레만 작게 그려 읽어 온다 (눈을 감으면 자연히 꺼진다)
    const iris = Array<number>(16).fill(0), irisB = Array<number>(16).fill(0), roi = Array<number>(16).fill(0)
    if (K('sparkle') > 0) {
      const eyes = faces.slice(0, 2).filter((x) => x.v[2] * W >= 30).flatMap(({ v, a }) => [[v[4] * W, v[5] * H, v[2] * W, a], [v[6] * W, v[7] * H, v[2] * W, a]])
      eyes.forEach(([x, y, f], i) => roi.splice(i * 4, 4, x, y, f * 0.12, f * 0.085))
      if (eyes.length) {
        const e = this.target('eye', 192, 32), px = new Uint8Array(192 * 32 * 4)
        this.pass(EYE, e, two, { ...lit, uRoi: { v4: roi } })
        gl.readPixels(0, 0, 192, 32, gl.RGBA, gl.UNSIGNED_BYTE, px)
        eyes.forEach(([ex, ey, f, a], i) => {
          const Y = new Float32Array(48 * 32)
          for (let y = 0; y < 32; y++) for (let x = 0; x < 48; x++) Y[y * 48 + x] = px[(y * 192 + i * 48 + x) * 4]
          const so = Y.slice().sort(), lo = so[Math.floor(so.length * 0.04)], hi = so[Math.floor(so.length * 0.8)]
          const open = Math.min(1, Math.max(0, (hi - lo - 38) / 40))
          if (open <= 0) return
          let m = 0, mx = 0, my = 0
          for (let y = 0; y < 32; y++) for (let x = 0; x < 48; x++) {
            const nx = (x + 0.5) / 24 - 1, ny = (y + 0.5) / 16 - 1
            const d = Math.min(1, Math.max(0, (lo + (hi - lo) * 0.42 - Y[y * 48 + x]) / ((hi - lo) * 0.42))) * Math.exp(-(nx * nx + ny * ny) / 0.3844)
            m += d; mx += d * nx; my += d * ny
          }
          if (m < 4) return
          iris.splice(i * 4, 4, ex + mx / m * f * 0.12, ey + my / m * f * 0.085, f * 0.036, open)
          irisB.splice(i * 4, 4, lo / 255, hi / 255, a, 0)
        })
      }
    }
    const sharp = K('sharp')
    const fin = { ...lit, uGrade: [K('bright'), K('contrast'), K('warm'), K('sat')], uSpark: K('sparkle'), uIris: { v4: iris }, uIrisB: { v4: irisB }, uRoi: { v4: roi }, uFlip: sharp > 0 ? 0 : 1 }
    if (sharp > 0) {
      const g = this.target('grade', cw, ch)
      this.pass(FINAL, g, two, fin)
      this.pass(SHARP, null, [g.t], { uA: 0.9 * sharp, uSs: Math.max(0.8, 1.1 * Math.min(cw, ch) / 1080) })
    } else this.pass(FINAL, null, two, fin)
  }
}
