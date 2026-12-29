"""화면(fx.ts)과 엔진(fx.py·compose.py)의 줌·사진·화면크기 수식이 같은지 값으로 맞대어 본다.  실행: PYTHONPATH=. python tests/test_fx.py"""
import json
import subprocess
import tempfile
from pathlib import Path

from autoedit import compose, fx

APP = Path(__file__).resolve().parents[1] / "studio2" / "app"
TS = [i / 37 for i in range(0, 90)]
zooms = [fx.clean_item({"id": k, "kind": "zoom", "type": k, "at": 0.2, "dur": 1.8, "x": 30, "y": 70, "strength": 160}) for k in fx.ZOOMS]
images = [fx.clean_item({"id": k, "kind": "image", "path": "a.png", "at": 0.1, "dur": 2, "x": 50, "y": 50, "w": 50, "fx": k, "opacity": 80}) for k in fx.IMAGE_FX]
canv = [compose.clean_canvas(c) for c in ({}, {"ratio": "9:16"}, {"ratio": "1:1", "fit": "blur", "res": 1080}, {"ratio": "4:5", "res": 2160, "cx": 20, "zoom": 140},
                                          {"ratio": "custom", "w": 1234, "h": 777, "fit": "white"}, {"ratio": "16:9", "res": 2160})]
sizes = [(1920, 1080), (1080, 1920), (3840, 2160), (608, 1080)]


def py():
    out = {"z": [], "i": [], "c": []}
    for z in zooms:
        for t in TS:
            s = fx.zoom_state([z], t)
            out["z"].append(None if s is None else [s[k] for k in ("z", "fx", "fy", "dx", "dy", "flash", "mono", "lines")] + list(fx.zoom_matrix(s, 1080, 1920)))
    for im in images:
        for t in TS:
            s = fx.image_state(im, t)
            out["i"].append(None if s is None else [s[k] for k in ("s", "a", "ox", "oy")])
    for c in canv:
        for W, H in sizes:
            w, h = compose.canvas_size(c, W, H)
            out["c"].append([w, h, *compose.base_rect(c, W, H, w, h)])
    return out


JS = """
import { zoomState, zoomMatrix, imageState, canvasSize, baseRect } from %s
import fs from 'node:fs'
const d = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')), o = { z: [], i: [], c: [] }
for (const z of d.zooms) for (const t of d.TS) { const s = zoomState([z], t); o.z.push(s && [s.z, s.fx, s.fy, s.dx, s.dy, s.flash, s.mono, s.lines, ...zoomMatrix(s, 1080, 1920)]) }
for (const i of d.images) for (const t of d.TS) { const s = imageState(i, t); o.i.push(s && [s.s, s.a, s.ox, s.oy]) }
for (const c of d.canv) for (const [W, H] of d.sizes) { const [w, h] = canvasSize(c, W, H); o.c.push([w, h, ...baseRect(c, W, H, w, h)]) }
console.log(JSON.stringify(o))
"""


def main():
    with tempfile.TemporaryDirectory() as td:
        ts, js, dj, run = Path(td) / "fx.ts", Path(td) / "fx.mjs", Path(td) / "d.json", Path(td) / "run.mjs"
        ts.write_text((APP / "src/fx.ts").read_text(encoding="utf-8"), encoding="utf-8")
        subprocess.run(["node", str(APP / "node_modules/typescript/bin/tsc"), str(ts), "--target", "es2020", "--module", "esnext", "--outDir", td], check=False, capture_output=True)
        (Path(td) / "fx.js").replace(js)
        dj.write_text(json.dumps(dict(zooms=zooms, images=images, canv=canv, sizes=sizes, TS=TS)), encoding="utf-8")
        run.write_text(JS % json.dumps("./fx.mjs"), encoding="utf-8")
        r = subprocess.run(["node", str(run), str(dj)], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
        a, b = py(), json.loads(r.stdout)
    n = 0
    for k in a:
        assert len(a[k]) == len(b[k])
        for i, (x, y) in enumerate(zip(a[k], b[k])):
            assert (x is None) == (y is None), (k, i, x, y)
            for p, q in zip(x or [], y or []):
                n += 1
                assert abs(p - q) < 1e-4 * max(1, abs(p)), (k, i, x, y)
    print("fx.ts = fx.py", n, "값 일치")


if __name__ == "__main__":
    main()
