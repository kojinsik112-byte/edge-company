// 설치 파일에 넣을 엔진 꾸러미를 src-tauri/engine/ 에 모은다 (npx tauri build 직전에 자동 실행).
//   autoedit/**/*.py · assets/(fonts·sfx·bgm·models·glossary, 번역 모델 제외) · config.example.yaml
// 복사본(autoedit/ assets/ config.example.yaml)은 git 에 올리지 않는다 — src-tauri/.gitignore 참고.
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync, statSync, copyFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..', '..', '..')          // 캡컷 ai편집기/
const dest = resolve(here, '..', 'src-tauri', 'engine')
const skip = (p) => /__pycache__|\.pyc$|\.gitignore$|README\.md$/.test(p)

function copyTree(src, dst, filter) {
  mkdirSync(dst, { recursive: true })
  for (const name of readdirSync(src)) {
    const s = join(src, name), d = join(dst, name)
    if (skip(s) || (filter && !filter(s))) continue
    if (statSync(s).isDirectory()) copyTree(s, d, filter)
    else copyFileSync(s, d)
  }
}

for (const sub of ['autoedit', 'assets']) rmSync(join(dest, sub), { recursive: true, force: true })
copyTree(join(root, 'autoedit'), join(dest, 'autoedit'), (p) => statSync(p).isDirectory() || p.endsWith('.py'))
// 오프라인 번역 모델(467MB)은 설치 파일에 안 넣는다 — 첫 사용 때 엔진이 내려받는다 (translate.ensure_model)
copyTree(join(root, 'assets'), join(dest, 'assets'), (p) => !/m2m100-418M-int8|sfx_유료_보관/.test(p.normalize('NFC')))
copyFileSync(join(root, 'config.example.yaml'), join(dest, 'config.example.yaml'))
let n = 0, bytes = 0
const walk = (d) => { for (const f of readdirSync(d)) { const p = join(d, f); const st = statSync(p); if (st.isDirectory()) walk(p); else { n++; bytes += st.size } } }
walk(dest)
console.log(`엔진 꾸러미 준비: ${n}개 파일, ${(bytes / 1048576).toFixed(1)} MB → ${dest}`)
if (!existsSync(join(dest, 'autoedit', 'api', '__init__.py'))) { console.error('autoedit/api 가 빠졌어요'); process.exit(1) }
