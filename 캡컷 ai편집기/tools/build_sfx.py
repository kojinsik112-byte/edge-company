"""효과음 묶음 만들기 — CC0 실제 녹음을 겹치고 음을 맞춰 assets/sfx/*.ogg 로 굽는다.

사용: python tools/build_sfx.py <재료 폴더>
재료(모두 CC0, OpenGameArt): a/Audio = kenney_interfaceSounds.zip · b = 100-CC0-SFX_0.zip · c/pleasing-bell.wav
"""
import json, math, subprocess, sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from autoedit.ffmpeg import ensure_ffmpeg          # noqa: E402
from autoedit.sfx import SFX_LIST, SR, _glock, _synth       # noqa: E402

SRC = Path(sys.argv[1])
OUT = ROOT / "assets" / "sfx"
rng = np.random.default_rng(5)
_mem = {}


def raw(name):
    if name not in _mem:
        p = next(q for q in (SRC / "a/Audio" / f"{name}.ogg", SRC / "b" / f"{name}.ogg", SRC / "c" / f"{name}.wav") if q.exists())
        x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                                         capture_output=True, check=True).stdout, np.float32).astype(float)
        x = x / abs(x).max()
        a = np.nonzero(abs(x) > 0.02)[0][0]
        x = x[max(0, a - 48):]
        n = min(len(x), int(SR * 0.012))
        x[-n:] *= np.linspace(1, 0, n)
        _mem[name] = x
    return _mem[name]


def s(name, ratio=1.0, gain=1.0, decay=None, cut=None):
    """재료 하나: ratio=음높이 배수(낮추면 길고 무거워진다), decay=초 단위 감쇠, cut=길이 제한."""
    x = raw(name)
    if ratio != 1.0:
        x = np.interp(np.arange(0, len(x) - 1, ratio), np.arange(len(x)), x)
    if cut:
        x = x[: int(SR * cut)].copy()
        n = min(len(x), int(SR * 0.03)); x[-n:] = x[-n:] * np.linspace(1, 0, n)
    if decay:
        x = x * np.exp(-np.arange(len(x)) / SR / decay)
    return x * gain


def mix(*parts):
    """(시각, 소리) 들을 겹친다."""
    n = max(int(t * SR) + len(x) for t, x in parts)
    out = np.zeros(n)
    for t, x in parts:
        a = int(t * SR); out[a:a + len(x)] += x
    return out


def filt(x, lo=0.0, hi=1e9):
    F = np.fft.rfft(x, len(x) + SR // 10); f = np.fft.rfftfreq(len(x) + SR // 10, 1 / SR)
    g = 1 / np.sqrt(1 + (f / hi) ** 6) * (1 / np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** 6) if lo else 1)
    return np.fft.irfft(F * g)[: len(x)]


def room(x, wet=0.25, length=1.0, hi=7000):
    """울림 — 고음이 먼저 사라지는 자연스러운 잔향."""
    n = int(SR * length); t = np.arange(n) / SR
    w = np.random.default_rng(11).standard_normal(n)
    ir = filt(w, 180, hi) * np.exp(-t * 6.9 / length) * 0.6 + filt(w, 180, 1800) * np.exp(-t * 4.6 / length) * 0.6
    ir[: int(SR * 0.012)] = 0; ir /= np.sqrt((ir ** 2).sum())
    m = len(x) + n; z = 1 << (m - 1).bit_length()
    return np.concatenate([x, np.zeros(n)]) + wet * np.fft.irfft(np.fft.rfft(x, z) * np.fft.rfft(ir, z), z)[:m]


def sub(f0, f1, dur, drop=0.05, gain=1.0):
    """가슴을 치는 저음 — f0 에서 f1 로 떨어진다."""
    t = np.arange(int(SR * dur)) / SR
    f = f1 + (f0 - f1) * np.exp(-t / drop)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR)
    x = np.tanh(1.8 * x) / np.tanh(1.8)          # 휴대폰 스피커에서도 들리게 배음을 더한다
    return gain * x * np.exp(-t / (dur * 0.3)) * np.clip(t / 0.002, 0, 1)


def wind(dur, curve, peak=0.5, width=0.5, sharp=2.0):
    """바람 소리 — 시간에 따라 움직이는 대역만 남긴 잡음. curve = [(위치 0~1, 중심 Hz), …]"""
    n = int(SR * dur); N, H = 2048, 512
    x = rng.standard_normal(n + N); out = np.zeros(n + N); win = np.hanning(N)
    f = np.maximum(np.fft.rfftfreq(N, 1 / SR), 20)
    px, py = zip(*curve)
    for i in range(0, n, H):
        c = math.exp(np.interp(i / n, px, np.log(py)))
        out[i:i + N] += np.fft.irfft(np.fft.rfft(x[i:i + N] * win) * np.exp(-0.5 * (np.log(f / c) / width) ** 2) * (1000 / c) ** 0.25)
    u = np.arange(n) / n
    env = np.where(u < peak, (u / peak) ** sharp, ((1 - u) / (1 - peak)) ** sharp)
    out = out[:n] * env
    return out / abs(out).max()


def note(hz, gain=1.0, dur=1.1):
    """음을 맞춘 벨 = 실제 벨 녹음 + 글로켄슈필 몸통."""
    return gain * mix((0, s("bell_01", hz / 1855, 0.45, 0.35)), (0, _glock(np, hz, dur, 0.38, 0.5) * 0.75))


def seq(notes, step):
    return mix(*((k * step, note(h, g)) for k, (h, g) in enumerate(notes)))


def thump(power=1.0, low=46, long=0.9):
    """큰북 한 방."""
    return power * mix((0, s("slam_04", 0.62, 0.7)), (0, s("metal_08", 0.6, 0.45, 0.35)), (0, s("hit_04", 0.7, 0.35)), (0, sub(118, low, long, 0.045, 1.0)))


LOW = {"boom", "dung", "dudungtak", "dungdungdung", "impact", "explosion", "gunshot", "drumroll", "suspense", "surprise", "doorslam", "wrong", "gong"}


def build():
    r = {}
    C = dict(C6=1046.5, E6=1318.5, G6=1568.0, A6=1760.0, C7=2093.0, D6=1174.7, E7=2637.0, G7=3136.0, C8=4186.0, G5=784.0, C5=523.3, E5=659.3)
    # 벨
    r["tiring"] = room(mix((0, note(C["G6"], 0.7)), (0.085, note(C["C7"], 1.0)), (0.085, s("glass_005", 1.0, 0.12))), 0.24, 1.0)
    r["ding"] = room(note(C["A6"]), 0.24, 1.1)
    r["chime"] = room(seq([(C["C6"], .7), (C["E6"], .75), (C["G6"], .85), (C["C7"], 1)], 0.075), 0.28, 1.2)
    r["correct"] = room(mix((0, note(C["E6"], 0.9)), (0.15, note(C["A6"]))), 0.22, 0.9)
    r["notify"] = room(mix((0, note(C["G6"], 0.9)), (0.17, note(C["D6"]))), 0.22, 0.9)
    r["bell"] = room(mix((0, s("bell_01", 0.42, 0.8)), (0, _glock(np, 392, 2.4, 0.95, 0.6) * 0.8)), 0.3, 1.8)
    r["sparkle"] = room(mix(*((k * 0.05 + rng.uniform(0, .02), note(h, 0.35 + .05 * (k % 3), .6)) for k, h in enumerate([2637, 3136, 4186, 3520, 5274, 4186, 6272]))), 0.42, 1.4)
    r["magic"] = room(mix((0, wind(1.1, [(0, 2500), (1, 9000)], .6, .4) * .22), *((k * 0.052, note(1046.5 * 2 ** (n / 12), 0.3 + .02 * k, .6)) for k, n in enumerate([0, 4, 7, 12, 16, 19, 24, 28, 31]))), 0.42, 1.6)
    r["slide_up"] = room(mix(*((k * 0.045, note(784 * 2 ** (n / 12), 0.6, .4)) for k, n in enumerate([0, 2, 4, 5, 7, 9, 11, 12]))), 0.22, 0.8)
    r["tada"] = room(mix((0, seq([(C["G5"], .7)], 0)), (0.02, thump(0.35)), (0.16, mix(*((0, note(h, .55, 1.6)) for h in (C["C5"] * 2, C["E6"], C["G6"], C["C7"])))), (0.16, thump(0.6)), (0.16, s("gong_02", 1.6, 0.35)), (0.16, _synth("tada")[int(SR * .1):] * 0.5)), 0.32, 1.5)
    # 돈
    r["coin"] = room(mix((0, s("metal_11", 1.1, 0.5)), (0, note(1975.5, .7, .5)), (0.075, note(C["E7"], 1, .9)), (0.075, s("glass_05", 1.0, 0.3))), 0.18, 0.7)
    r["cash"] = room(mix((0, s("tools_05", 1.0, 0.8)), (0.02, s("switch_02", .8, .7)), (0.17, note(2349, .9)), (0.17, s("bell_02", .8, .5)), (0.24, s("key_open_01", 1.0, 0.55)), (0.36, s("metal_11", 1.2, 0.25))), 0.18, 0.8)
    # 큰 소리
    r["boom"] = room(mix((0, thump(0.72, 52, .5)), (0.27, thump(1.0, 42, 1.5)), (0.27, s("gong_02", 0.5, 0.25))), 0.34, 2.0, 3500)
    r["dung"] = room(mix((0, thump(1, 42, 1.5)), (0, s("gong_02", .5, .2))), 0.34, 2.0, 3500)
    r["dudungtak"] = room(mix((0, thump(.7, 52, .4)), (0.2, thump(.85, 48, .4)), (0.55, thump(1, 44, 1.0)), (0.55, s("shot_02", .8, .7)), (0.55, s("slam_01", 1, .7))), 0.32, 1.6, 5000)
    r["dungdungdung"] = room(mix(*((k * .42, thump(.7 + .15 * k, 48 - 3 * k, .6 + .5 * (k == 2))) for k in range(3))), 0.34, 1.9, 3500)
    r["impact"] = room(mix((0, s("slam_02", .75, .9)), (0, s("explosion", .5, .8)), (0, s("metal_07", .7, .6)), (0, s("hit_01", .7, .4)), (0, sub(130, 38, 1.1, .05))), 0.36, 1.8, 6000)
    r["explosion"] = room(mix((0, s("explosion", .32, 1)), (0.01, s("slam_01", .5, .8)), (0.05, filt(rng.standard_normal(int(SR * 1.6)), 30, 700) * np.exp(-np.arange(int(SR * 1.6)) / SR / .4) * .8), (0, sub(110, 32, 1.5, .08)), (.12, s("explosion", .25, .5))), 0.4, 2.2, 3500)
    r["gunshot"] = room(mix((0, s("shot_02", 1, 1)), (0, s("shot_01", .8, .4)), (0, s("slam_05", 1, .7)), (0, sub(160, 60, .25, .02, .6))), 0.4, 1.5, 6000)
    r["gong"] = room(mix((0, s("gong_01", .28, 1)), (0, s("gong_02", .55, .7)), (0, sub(90, 70, 1.6, .05, .35))), 0.35, 2.4, 5000)
    r["drumroll"] = room(mix(*((k * .052, mix((0, s("hit_04", 1.1 + .04 * (k % 2), 1, .07)), (0, s("hit_03", 1.2, .5, .05))) * (.22 + .6 * k / 27) * (1 if k % 2 else .85)) for k in range(28)), (1.5, thump(1, 48, .8)), (1.5, s("gong_02", 2.0, .5)), (1.5, filt(rng.standard_normal(SR), 3000) * np.exp(-np.arange(SR) / SR / .25) * .3)), 0.25, 1.2)
    r["suspense"] = filt(room(mix(*((t, g * mix((0, sub(78, 48, .32, .04)), (0, s("metal_06", .4, .5, .08)))) for t, g in ((0, 1), (.24, .7), (.9, 1), (1.14, .7)))), 0.15, .6, 1500), 0, 1600)
    r["surprise"] = room(mix((0, wind(.24, [(0, 700), (1, 6000)], .95, .5) * .5), (.2, thump(.8, 55, .6)), (.2, note(1568, .5)), (.2, note(1661, .5)), (.2, s("hit_01", 1, .6))), 0.3, 1.1)
    r["fail"] = room(_synth("fail"), 0.18, 0.7)
    r["wrong"] = room(mix((0, _synth("wrong")), (0, s("error_008", 1, .4))), 0.12, .5)
    # 바람
    r["whoosh"] = room(mix((0, wind(.42, [(0, 500), (.5, 2600), (1, 900)], .5, .6)), (.05, wind(.34, [(0, 3000), (.5, 7000), (1, 3500)], .45, .4) * .3)), 0.16, .6)
    r["swipe"] = room(wind(.18, [(0, 1500), (.5, 5200), (1, 2600)], .4, .5, 1.6), 0.12, .4)
    r["swoosh_big"] = room(mix((0, wind(1.1, [(0, 180), (.55, 1500), (1, 300)], .55, .7)), (.15, wind(.9, [(0, 1500), (.5, 5000), (1, 1500)], .5, .4) * .25), (.3, sub(60, 45, .7, .3, .3))), 0.25, 1.1)
    r["rise"] = room(mix((0, wind(.5, [(0, 500), (1, 5500)], .85, .45)), (0, s("maximize_007", .55, .25))), 0.18, .7)
    t = np.arange(int(SR * 1.9)) / SR
    r["riser"] = room(mix((0, wind(1.9, [(0, 300), (1, 8000)], .97, .5, 1.6)), (0, np.sin(2 * np.pi * np.cumsum(110 * 2 ** (t / 1.9 * 2)) / SR) * (t / 1.9) ** 2 * .35)), 0.2, .8)
    # 귀여운 소리
    r["pop"] = room(mix((0, s("plop_01", 1.15)), (0, s("drop_002", 1.1, .4))), 0.08, .3)
    r["bubble"] = room(mix((0, s("plop_02", 1.0, .8)), (.09, s("plop_01", 1.2, .9)), (.17, s("plop_01", 1.6, .6))), 0.14, .5)
    r["boing"] = room(s("spring_02", 1.0), 0.1, .4)
    r["spring"] = room(s("spring_01", .9), 0.1, .4)
    r["question"] = room(mix((0, s("question_003", .35, .8)), (.02, _synth("question") * .7)), 0.14, .5)
    r["laser"] = room(_synth("laser"), 0.15, .5)
    r["drop"] = room(mix((0, _synth("drop") * .8), (.42, s("wooden_01", .7, .8))), 0.16, .6)
    def one(g):          # 손뼉 한 번 = 1~3kHz 대역 잡음이 짧게 터졌다 사라짐
        n = int(SR * .05); return g * filt(rng.standard_normal(n), rng.uniform(700, 1000), rng.uniform(2400, 3400)) * np.exp(-np.arange(n) / SR / .009)
    r["clap"] = room(mix(*((max(0, b + rng.normal(0, .02)), one(rng.uniform(.4, 1))) for b in np.arange(0, 1.5, .17) for _ in range(9))), 0.3, .9, 5000)
    # 생활 소리
    r["click"] = s("switch_01")
    r["typing"] = room(mix(*((t0, s(n, q, g)) for t0, n, q, g in ((0, "switch_01", 1.3, .8), (.09, "switch_02", 1.4, .7), (.2, "switch_01", 1.15, .9), (.28, "switch_01", 1.4, .7), (.41, "switch_02", 1.25, .85), (.5, "switch_01", 1.3, .75), (.63, "switch_02", 1.0, 1)))), 0.08, .3)
    r["shutter"] = room(mix((0, s("switch_02", 1.5, .8)), (.02, s("weird_01", 1.2, .35)), (.085, s("switch_01", 1.8, 1)), (.09, s("metal_02", 1.5, .25, .03))), 0.1, .3)
    r["tick"] = room(mix(*((k * .5, s("wooden_02", 1.9 if k % 2 == 0 else 1.5, .9, .03)) for k in range(4))), 0.14, .5)
    r["scratch"] = room(mix((0, s("scratch_004", .8)), (.0, _synth("scratch") * .5)), 0.1, .4)
    r["glass"] = room(mix((0, s("glass_04", 1)), (.03, s("glass_03", .9, .8)), (.1, s("dishes_03", 1.3, .5)), (.16, s("glass_05", 1.1, .5)), (.27, s("glass_02", 1.4, .3)), (.4, s("glass_05", 1.4, .2))), 0.22, .9)
    r["crash"] = room(mix((0, s("dishes_01", .9)), (.05, s("pot_02", .9, .7)), (.18, s("dishes_02", .8, .9)), (.33, s("metal_04", 1, .6)), (.42, s("dishes_04", 1, .7)), (.62, s("dishes_03", 1.1, .5)), (.85, s("pot_01", 1.2, .35))), 0.2, .8)
    r["clang"] = room(s("metal_05", 1.0), 0.25, 1.1)
    r["knock"] = room(mix((0, s("wooden_01", 1, .9)), (.2, s("wooden_01", 1.02, 1))), 0.18, .6)
    r["doorslam"] = room(mix((0, s("door_close_02", .9)), (0, s("slam_03", .8, .7)), (0, sub(100, 50, .35, .03, .5))), 0.28, 1.0)
    r["creak"] = room(s("door_01", 1.0, cut=1.9), 0.2, .8)
    r["splash"] = room(mix((0, s("splash_01", .85)), (0, s("plop_02", .6, .6)), (.12, s("splash_02", 1, .5))), 0.16, .7)
    r["paper"] = room(s("paper_01", 1), 0.06, .3)
    r["glitch"] = mix(*((t0, s(n, 1, g, cut=c)) for t0, n, g, c in ((0, "error_003", .8, .2), (.1, "glitch_003", .8, .1), (.16, "scroll_004", .5, .14), (.3, "error_008", .9, .14), (.42, "glitch_004", .7, .1), (.46, "scratch_003", .5, .12))))
    return r


def phone_share(x):
    """휴대폰 스피커가 낼 수 있는 대역(250Hz 이상)의 에너지 비율."""
    F = abs(np.fft.rfft(x)) ** 2
    return F[np.fft.rfftfreq(len(x), 1 / SR) > 250].sum() / F.sum()


def audible(x, want=0.3):
    """저음뿐인 소리에 중음 배음을 더해 휴대폰에서도 '두둥'이 들리게 한다."""
    x = x / abs(x).max()
    e = np.sqrt(np.convolve(x ** 2, np.ones(1200) / 1200, "same"))
    mid = filt(np.tanh(9 * x), 260, 2200) + filt(x, 260, 9000) * 3
    mid /= abs(mid).max()
    lo = filt(x, 45)
    for k in np.linspace(0, 3, 61):
        y = lo + k * mid * (0.35 + e / e.max())
        if phone_share(y) >= want:
            break
    return y


def finish(x):
    """앞 여백 0, 꼬리는 -50dB 에서 부드럽게 끝, 피크 -1dB."""
    x = x - x.mean(); x = filt(x, 28) / abs(x).max()
    a = np.nonzero(abs(x) > 0.004)[0]; x = x[max(0, a[0] - 24): a[-1]]
    e = np.sqrt(np.convolve(x ** 2, np.ones(960) / 960, "same")); keep = np.nonzero(e > e.max() * 0.0045)[0][-1]
    x = x[: keep + 1]; n = min(len(x) // 3, int(SR * .15)); x[-n:] *= np.cos(np.linspace(0, np.pi / 2, n)) ** 2
    x[:24] *= np.linspace(0, 1, 24)
    return x / abs(x).max() * 0.89


if __name__ == "__main__":
    ensure_ffmpeg(); OUT.mkdir(parents=True, exist_ok=True)
    r = build()
    assert set(r) == set(SFX_LIST), (set(SFX_LIST) - set(r), set(r) - set(SFX_LIST))
    for k, x in r.items():
        if k in LOW:
            x = audible(x)
        x = finish(x); assert np.isfinite(x).all()
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-c:a", "libvorbis", "-q:a", "6", str(OUT / f"{k}.ogg")],
                       input=x.astype(np.float32).tobytes(), check=True)
        F = abs(np.fft.rfft(x)) ** 2; f = np.fft.rfftfreq(len(x), 1 / SR)
        print(f"{k:13s}{len(x) / SR:5.2f}s 중심 {int((f * F).sum() / F.sum()):5d}Hz 휴대폰대역 {100 * F[f > 250].sum() / F.sum():3.0f}%")
    (OUT / "sources.json").write_text(json.dumps({
        "_license_note": "전부 CC0(출처 표시 의무 없음, 재배포·판매 가능) 녹음과 자체 합성을 겹쳐 만들었다. 만드는 법: tools/build_sfx.py",
        "materials": [
            {"title": "Interface Sounds 1.0", "author": "Kenney (www.kenney.nl)", "license": "CC0", "url": "https://opengameart.org/content/interface-sounds"},
            {"title": "100 CC0 SFX", "license": "CC0", "url": "https://opengameart.org/content/100-cc0-sfx"}]}, ensure_ascii=False, indent=1), encoding="utf-8")
