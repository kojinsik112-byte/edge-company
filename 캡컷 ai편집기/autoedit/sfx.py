"""자막 효과음 (띠리링·뽁·딩·휙·두둥 …).

외부 음원을 쓰지 않고 프로그램이 직접 합성한다 → 저작권 걱정 없음, 설치 파일 불필요.
자막마다 고른 효과음을 '첫 강조 단어'(없으면 자막 시작) 타이밍에 깔아 준다.
효과음들을 하나의 트랙(WAV)으로 합친 뒤 ffmpeg 로 원래 음성과 한 번에 섞는다.
"""

from __future__ import annotations

import math
import tempfile
import wave
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .transcribe import Caption

SR = 48000

# 이름 → (한글 이름, 설명)
SFX_LIST: Dict[str, Tuple[str, str]] = {
    "chime": ("띠리링", "올라가는 맑은 벨 — 핵심 포인트"),
    "tiring": ("띠링!", "밝게 두 번 울리는 벨 — 중요한 말·숫자"),
    "ding": ("딩", "한 번 울리는 벨 — 정보·숫자"),
    "pop": ("뽁", "짧고 귀여운 팝 — 단어 강조"),
    "whoosh": ("휙", "바람 가르는 소리 — 장면 전환"),
    "boom": ("두둥", "묵직한 저음 — 반전·임팩트"),
    "sparkle": ("반짝", "반짝이는 소리 — 신제품·자랑"),
    "correct": ("딩동", "정답 소리 — 맞아요·추천"),
    "click": ("딸깍", "가벼운 클릭 — 목록·순서"),
    "notify": ("띵똥", "알림음 — 새 소식·꿀팁"),
    "rise": ("슝", "위로 솟는 소리 — 등장·상승"),
    "boing": ("띠용", "통통 튀는 소리 — 반전·웃음"),
    "coin": ("띠링(코인)", "동전 소리 — 가격·할인·이득"),
    "shutter": ("찰칵", "카메라 셔터 — 사진·비교 컷"),
    "drumroll": ("두구두구", "드럼롤 + 심벌 — 공개 직전"),
    "fail": ("빠밤", "아쉬운 소리 — 실패·불편 사례"),
    "tada": ("짜잔", "팡파레 화음 — 결과 공개·완성"),
    "bubble": ("뽀록", "물방울 — 귀여운 강조"),
    "laser": ("삐융", "레이저 — 빠른 전환"),
    "clap": ("박수", "짧은 박수 — 축하·마무리"),
    # ── 2.4 추가 ──
    "surprise": ("헉!", "높게 치솟는 놀람 — 깜짝 놀라는 순간"),
    "impact": ("쾅", "크게 내려치는 소리 — 큰 글자 등장"),
    "suspense": ("두근두근", "심장 박동 — 긴장·기대"),
    "question": ("으잉?", "끝이 올라가는 소리 — 물음표·의문"),
    "wrong": ("땡", "오답 버저 — 틀린 상식·나쁜 예"),
    "typing": ("타닥타닥", "키보드 — 글자가 나타날 때"),
    "swipe": ("샥", "아주 짧은 넘김 — 사진 넣을 때"),
    "swoosh_big": ("후우웅", "길고 큰 바람 — 큰 장면 전환"),
    "riser": ("고조", "점점 높아지는 소리 — 공개 직전"),
    "drop": ("뚝 떨어짐", "아래로 떨어지는 소리 — 가격 인하·허탈"),
    "tick": ("째깍째깍", "시계 — 마감·시간 재촉"),
    "bell": ("종", "길게 울리는 종 — 시작·알림"),
    "slide_up": ("뾰로롱", "빠르게 올라가는 음 — 귀여운 등장"),
    "scratch": ("끼익", "멈칫하는 소리 — 잠깐만요!"),
    "cash": ("착칭", "계산대 소리 — 가격·혜택"),
    "magic": ("마법", "반짝이며 흐르는 소리 — 전후 비교·변신"),
    # ── 2.6 추가 (실제 녹음) ──
    "dung": ("둥!", "큰북 한 방 — 제목·한마디 강조"),
    "dudungtak": ("두둥 탁!", "북 두 번 뒤 마무리 — 결론·공개"),
    "dungdungdung": ("둥 둥 둥", "점점 커지는 북 세 번 — 순위·하나씩 공개"),
    "explosion": ("콰광", "크게 터지는 폭발 — 가격 파괴·충격"),
    "gunshot": ("빵!", "짧고 날카로운 한 방 — 딱 짚어 줄 때"),
    "gong": ("징", "길게 울리는 징 — 시작·판정"),
    "glass": ("쨍그랑", "유리 깨지는 소리 — 편견 깨기·실수"),
    "crash": ("와장창", "그릇 쏟아지는 소리 — 망함·난장판"),
    "clang": ("깡", "쇠 부딪히는 소리 — 머리 맞은 듯한 순간"),
    "knock": ("똑똑", "문 두드리는 소리 — 저기요·질문"),
    "doorslam": ("쿵(문 닫힘)", "문 쾅 닫히는 소리 — 단호하게 끝낼 때"),
    "creak": ("끼이익", "낡은 문 소리 — 조심스러운 등장·불안"),
    "splash": ("첨벙", "물에 빠지는 소리 — 누수·물 이야기"),
    "paper": ("사락", "종이 넘기는 소리 — 계약서·자료"),
    "spring": ("띠요오옹", "용수철이 길게 떨리는 소리 — 황당·웃음"),
    "glitch": ("지지직", "화면 깨지는 소리 — 오류·끊김"),
}

# 편집실에서 묶어 보여 주는 순서
SFX_GROUPS: List[Tuple[str, List[str]]] = [
    ("강조·벨", ["tiring", "ding", "chime", "correct", "notify", "sparkle", "magic", "slide_up", "bell"]),
    ("두둥·큰 소리", ["boom", "dung", "dudungtak", "dungdungdung", "impact", "explosion", "gunshot", "gong", "drumroll", "tada", "surprise", "suspense"]),
    ("전환·바람", ["whoosh", "swipe", "swoosh_big", "rise", "riser", "laser", "drop"]),
    ("재미", ["pop", "bubble", "boing", "spring", "question", "fail", "wrong", "scratch", "glitch", "clang", "clap"]),
    ("돈·생활", ["cash", "coin", "click", "typing", "shutter", "tick", "knock", "paper", "glass", "crash", "doorslam", "creak", "splash"]),
]

# ── 내 효과음 ── 이 폴더에 넣은 소리 파일은 편집실 효과음 목록에 그대로 나온다
MY_DIR = Path.home() / "Music" / "엣지 스튜디오 효과음"
MY_FILES: Dict[str, Path] = {}


def refresh_my_sfx() -> Dict[str, Path]:
    """내 효과음 폴더를 다시 읽어 SFX_LIST 에 합친다 (키 = my_ + 파일 이름 해시)."""
    import hashlib

    now: Dict[str, Path] = {}
    try:
        files = sorted(MY_DIR.iterdir()) if MY_DIR.is_dir() else []
    except OSError:
        files = []
    for p in files:
        if p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a", ".flac") and p.is_file():
            now["my_" + hashlib.sha1(p.name.encode("utf-8")).hexdigest()[:10]] = p
    for k in [k for k in SFX_LIST if k.startswith("my_") and k not in now]:
        del SFX_LIST[k]
    for k, p in now.items():
        SFX_LIST[k] = (p.stem[:20], f"내 효과음 — {p.name}")
    MY_FILES.clear()
    MY_FILES.update(now)
    return now

# 사람이 효과음을 안 골랐을 때, 강조 종류별 자동 효과음
AUTO_BY_EMPH = {"big": "pop", "marker": "chime", "red": "boom"}


def _np():
    import numpy as np  # faster-whisper 설치 시 함께 설치됨

    return np


def _env(np, n: int, attack: float, decay: float):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-t / max(decay, 1e-4))


def _bell(np, freq: float, dur: float, decay: float = 0.35):
    n = int(SR * dur)
    t = np.arange(n) / SR
    tone = (
        np.sin(2 * math.pi * freq * t)
        + 0.45 * np.sin(2 * math.pi * freq * 2.01 * t)
        + 0.2 * np.sin(2 * math.pi * freq * 3.02 * t) * np.exp(-t * 6)
    )
    return tone * _env(np, n, 0.004, decay)


def _glock(np, freq: float, dur: float = 1.2, decay: float = 0.42, bright: float = 1.0):
    """글로켄슈필(실로폰 쇠판) 소리 — 실제 금속 막대의 배음 비율(1 : 2.76 : 5.4 : 8.9)과 채 부딪히는 순간음."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for ratio, amp, d in ((1.0, 1.0, 1.0), (1.003, 0.35, 0.9), (2.756, 0.38 * bright, 0.42), (5.404, 0.2 * bright, 0.2), (8.93, 0.08 * bright, 0.1)):
        if freq * ratio < 17000:
            out += amp * np.sin(2 * math.pi * freq * ratio * t) * np.exp(-t / (decay * d))
    tick = np.random.default_rng(3).standard_normal(n) * np.exp(-t / 0.0022) * 0.22 * bright
    return (out + tick) * np.clip(t / 0.0012, 0, 1)


def _room(np, x, wet: float = 0.22, length: float = 0.9, damp: float = 0.35):
    """작은 공간 울림 — 마른 합성음 티를 없앤다 (감쇠하는 잡음과 합성곱)."""
    n = int(SR * length)
    t = np.arange(n) / SR
    ir = np.random.default_rng(11).standard_normal(n) * np.exp(-t * 6.9 / length)
    ir = np.convolve(ir, np.ones(5) / 5 * (1 - damp) + np.eye(1, 5)[0] * damp, "same")
    ir[: int(SR * 0.009)] = 0
    ir /= float(np.sqrt(np.sum(ir ** 2))) or 1.0
    m = len(x) + n
    size = 1 << (m - 1).bit_length()
    tail = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:m]
    out = np.concatenate([x, np.zeros(n)]) + wet * tail
    return out * np.clip((m - np.arange(m)) / (SR * 0.12), 0, 1)


def _place(np, out, sig, at: float):
    i = int(at * SR)
    j = min(len(out), i + len(sig))
    if i < len(out):
        out[i:j] += sig[: j - i]


def _lp(np, x, a: float):
    """1차 저역통과 (a 가 작을수록 어두운 소리)."""
    out = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x.tolist()):
        acc += a * (v - acc)
        out[i] = acc
    return out


def _synth(name: str):
    np = _np()
    rng = np.random.default_rng(7)
    if name == "tiring":
        out = np.zeros(int(SR * 1.0))
        _place(np, out, _glock(np, 1568.0, 0.7, 0.2) * 0.75, 0.0)
        _place(np, out, _glock(np, 2093.0, 1.0, 0.36), 0.085)
        _place(np, out, _glock(np, 3136.0, 0.8, 0.22) * 0.28, 0.085)
        out = _room(np, out, 0.26)
    elif name == "chime":
        out = np.zeros(int(SR * 1.2))
        for k, f in enumerate([1046.5, 1318.5, 1568.0, 2093.0]):
            _place(np, out, _glock(np, f, 1.0, 0.3) * (0.7 + 0.1 * k), k * 0.07)
        out = _room(np, out, 0.3)
    elif name == "ding":
        out = _room(np, _glock(np, 1760.0, 1.1, 0.5) + 0.3 * _glock(np, 880.0, 1.1, 0.4, 0.4), 0.25)
    elif name == "pop":
        n = int(SR * 0.12)
        t = np.arange(n) / SR
        f = 900 * np.exp(-t * 28) + 220
        out = np.sin(2 * math.pi * np.cumsum(f) / SR) * _env(np, n, 0.002, 0.035)
    elif name == "whoosh":
        n = int(SR * 0.45)
        noise = rng.standard_normal(n)
        # 간단한 저역통과(이동평균 폭을 바꿔 가며 '휙' 하고 지나가는 느낌)
        out = np.zeros(n)
        acc = 0.0
        for i in range(n):
            p = i / n
            alpha = 0.03 + 0.25 * math.sin(math.pi * p)
            acc += alpha * (noise[i] - acc)
            out[i] = acc
        out *= np.sin(np.pi * np.arange(n) / n) ** 2 * 2.2
    elif name == "boom":
        out = np.zeros(int(SR * 1.0))
        for at in (0.0, 0.22):
            n = int(SR * 0.6)
            t = np.arange(n) / SR
            f = 110 * np.exp(-t * 7) + 42
            hit = np.sin(2 * math.pi * np.cumsum(f) / SR) * _env(np, n, 0.003, 0.22)
            hit += 0.15 * rng.standard_normal(n) * _env(np, n, 0.001, 0.02)
            _place(np, out, hit, at)
    elif name == "sparkle":
        out = np.zeros(int(SR * 0.9))
        for k in range(9):
            f = float(rng.uniform(2400, 4200))
            _place(np, out, _glock(np, f, 0.4, 0.1, 0.6) * 0.5, k * 0.055 + float(rng.uniform(0, 0.02)))
        out = _room(np, out, 0.35, 1.1)
    elif name == "correct":
        out = np.zeros(int(SR * 0.9))
        _place(np, out, _glock(np, 1318.5, 0.6, 0.25), 0.0)
        _place(np, out, _glock(np, 1760.0, 0.75, 0.34), 0.14)
        out = _room(np, out, 0.24)
    elif name == "click":
        n = int(SR * 0.05)
        t = np.arange(n) / SR
        out = (np.sin(2 * math.pi * 2200 * t) + 0.5 * rng.standard_normal(n)) * _env(np, n, 0.0005, 0.006)
    elif name == "notify":
        out = np.zeros(int(SR * 0.9))
        _place(np, out, _glock(np, 1567.98, 0.5, 0.2, 0.7), 0.0)
        _place(np, out, _glock(np, 1174.66, 0.7, 0.3, 0.7), 0.16)
        out = _room(np, out, 0.24)
    elif name == "rise":
        n = int(SR * 0.5)
        t = np.arange(n) / SR
        f = 300 * np.exp(t * 5.2)
        tone = np.sin(2 * math.pi * np.cumsum(f) / SR) * 0.6
        noise = rng.standard_normal(n) * 0.25
        out = (tone + noise * (t / t[-1])) * np.sin(np.pi * t / t[-1]) ** 1.5
    elif name == "boing":
        n = int(SR * 0.6)
        t = np.arange(n) / SR
        f = 220 + 160 * np.sin(2 * math.pi * 9 * t) * np.exp(-t * 4) + 120 * np.exp(-t * 8)
        out = np.sin(2 * math.pi * np.cumsum(f) / SR) * _env(np, n, 0.003, 0.22)
    elif name == "coin":
        out = np.zeros(int(SR * 0.6))
        for at, f, d in ((0.0, 987.77, 0.08), (0.08, 1318.51, 0.45)):
            n = int(SR * d)
            t = np.arange(n) / SR
            sq = np.sign(np.sin(2 * math.pi * f * t)) * 0.35 + np.sin(2 * math.pi * f * t) * 0.4
            _place(np, out, sq * _env(np, n, 0.002, d * 0.6), at)
    elif name == "shutter":
        out = np.zeros(int(SR * 0.25))
        for at, dec in ((0.0, 0.008), (0.07, 0.02)):
            n = int(SR * 0.06)
            hit = rng.standard_normal(n) * _env(np, n, 0.0005, dec)
            _place(np, out, hit, at)
    elif name == "drumroll":
        out = np.zeros(int(SR * 1.8))
        k = 0
        while k * 0.045 < 1.0:
            n = int(SR * 0.05)
            amp = 0.35 + 0.5 * (k * 0.045)
            _place(np, out, rng.standard_normal(n) * _env(np, n, 0.001, 0.012) * amp, k * 0.045)
            k += 1
        n = int(SR * 0.8)
        crash = rng.standard_normal(n)
        crash = np.diff(crash, prepend=0) * _env(np, n, 0.002, 0.25)  # 고음 위주 = 심벌 느낌
        _place(np, out, crash * 0.9, 1.0)
    elif name == "fail":
        out = np.zeros(int(SR * 1.5))
        for j, f in enumerate((392.0, 369.99, 349.23, 329.63)):
            dur = 0.6 if j == 3 else 0.28
            n = int(SR * dur)
            t = np.arange(n) / SR
            ff = f * (1 - 0.03 * t / dur) if j == 3 else np.full(n, f)
            ph = 2 * math.pi * np.cumsum(ff) / SR
            saw = sum(np.sin(ph * h) / h for h in range(1, 7))
            _place(np, out, saw * _env(np, n, 0.02, dur * 0.7) * 0.5, j * 0.3)
    elif name == "tada":
        out = np.zeros(int(SR * 1.3))
        for at, chord in ((0.0, (523.25, 659.25)), (0.12, (523.25, 659.25, 783.99, 1046.5))):
            dur = 0.12 if at == 0 else 1.1
            n = int(SR * dur)
            t = np.arange(n) / SR
            tone = sum(sum(np.sin(2 * math.pi * f * h * t) / h for h in range(1, 5)) for f in chord)
            _place(np, out, tone * _env(np, n, 0.008, dur * 0.5) * 0.3, at)
        out = _room(np, out, 0.3, 1.1)
    elif name == "bubble":
        n = int(SR * 0.16)
        t = np.arange(n) / SR
        f = 350 + 900 * (t / t[-1]) ** 2
        out = np.sin(2 * math.pi * np.cumsum(f) / SR) * _env(np, n, 0.004, 0.05)
    elif name == "laser":
        n = int(SR * 0.3)
        t = np.arange(n) / SR
        f = 2200 * np.exp(-t * 9) + 180
        out = np.sign(np.sin(2 * math.pi * np.cumsum(f) / SR)) * 0.4 * _env(np, n, 0.002, 0.1)
    elif name == "clap":
        out = np.zeros(int(SR * 1.2))
        for k in range(14):
            n = int(SR * 0.04)
            hit = np.diff(rng.standard_normal(n), prepend=0) * _env(np, n, 0.0008, 0.01)
            _place(np, out, hit * float(rng.uniform(0.5, 1.0)), k * 0.07 + float(rng.uniform(0, 0.02)))
    elif name == "surprise":
        n = int(SR * 0.75)
        t = np.arange(n) / SR
        f = 520 + 900 * np.clip(t / 0.09, 0, 1) ** 2 + 18 * np.sin(2 * math.pi * 22 * t)
        ph = 2 * math.pi * np.cumsum(f) / SR
        out = (np.sin(ph) + 0.4 * np.sin(1.5 * ph) + 0.25 * np.sin(2 * ph)) * _env(np, n, 0.004, 0.24)
    elif name == "impact":
        n = int(SR * 1.1)
        t = np.arange(n) / SR
        out = np.sin(2 * math.pi * np.cumsum(140 * np.exp(-t * 11) + 38) / SR) * _env(np, n, 0.001, 0.3)
        out = _room(np, np.tanh(out * 2.2) + 0.7 * _lp(np, rng.standard_normal(n), 0.35) * _env(np, n, 0.0008, 0.07), 0.3, 1.2)
    elif name == "suspense":
        out = np.zeros(int(SR * 1.9))
        for at, amp in ((0.0, 1.0), (0.2, 0.7), (0.85, 1.0), (1.05, 0.7)):
            n = int(SR * 0.32)
            t = np.arange(n) / SR
            _place(np, out, amp * np.tanh(1.8 * np.sin(2 * math.pi * np.cumsum(70 * np.exp(-t * 9) + 52) / SR)) * _env(np, n, 0.004, 0.08), at)
    elif name == "question":
        n = int(SR * 0.5)
        t = np.arange(n) / SR
        f = 330 + 420 * np.clip((t - 0.14) / 0.3, 0, 1) ** 1.6
        ph = 2 * math.pi * np.cumsum(f) / SR
        out = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)) * np.sin(np.pi * np.clip(t / 0.5, 0, 1)) ** 0.5
    elif name == "wrong":
        n = int(SR * 0.7)
        t = np.arange(n) / SR
        out = sum(np.sin(2 * math.pi * 155 * h * t) / h + np.sin(2 * math.pi * 164 * h * t) / h for h in (1, 2, 3, 4, 5, 6, 7))
        out = np.tanh(out) * np.clip(t / 0.005, 0, 1) * np.clip((0.62 - t) / 0.06, 0, 1)
    elif name == "typing":
        out = np.zeros(int(SR * 1.05))
        at = 0.0
        while at < 0.95:
            n = int(SR * 0.045)
            t = np.arange(n) / SR
            hit = (rng.standard_normal(n) * 0.8 + np.sin(2 * math.pi * float(rng.uniform(1500, 2300)) * t)) * _env(np, n, 0.0004, 0.005)
            _place(np, out, hit * float(rng.uniform(0.6, 1.0)), at)
            at += float(rng.uniform(0.065, 0.12))
    elif name == "swipe":
        n = int(SR * 0.2)
        u = np.arange(n) / n
        out = np.diff(_lp(np, rng.standard_normal(n), 0.5), prepend=0) * np.sin(np.pi * u ** 0.6) ** 3
    elif name == "swoosh_big":
        n = int(SR * 1.1)
        u = np.arange(n) / n
        noise = rng.standard_normal(n)
        low, high = _lp(np, noise, 0.02), _lp(np, noise, 0.18)
        w = np.sin(np.pi * u) ** 2
        out = (low * 5 * (1 - w) + high * 1.8 * w) * np.sin(np.pi * u) ** 1.6
    elif name == "riser":
        n = int(SR * 1.6)
        t = np.arange(n) / SR
        u = t / t[-1]
        ph = 2 * math.pi * np.cumsum(180 * 2 ** (u * 2.6)) / SR
        out = (np.sin(ph) + 0.5 * np.sin(1.498 * ph) + 0.8 * _lp(np, rng.standard_normal(n), 0.3) * u) * u ** 1.7 * np.clip((1 - u) / 0.015, 0, 1)
    elif name == "drop":
        n = int(SR * 0.8)
        t = np.arange(n) / SR
        ph = 2 * math.pi * np.cumsum(1250 * np.exp(-t * 3.6) + 90) / SR
        out = (np.sin(ph) + 0.2 * np.sin(2 * ph)) * np.clip(t / 0.01, 0, 1) * np.clip((0.8 - t) / 0.12, 0, 1)
    elif name == "tick":
        out = np.zeros(int(SR * 2.0))
        for k in range(4):
            n = int(SR * 0.06)
            t = np.arange(n) / SR
            f = 2600 if k % 2 == 0 else 1900
            _place(np, out, (np.sin(2 * math.pi * f * t) + 0.4 * rng.standard_normal(n)) * _env(np, n, 0.0004, 0.009), k * 0.5)
    elif name == "bell":
        n = int(SR * 2.0)
        t = np.arange(n) / SR
        out = sum(a * np.sin(2 * math.pi * 620 * r * t) * np.exp(-t / d)
                  for r, a, d in ((0.5, 0.35, 1.1), (1, 1, 0.8), (1.19, 0.5, 0.6), (1.56, 0.35, 0.4), (2.0, 0.45, 0.35), (2.74, 0.25, 0.2), (3.76, 0.15, 0.12)))
        out *= np.clip(t / 0.002, 0, 1) * np.clip((2.0 - t) / 0.2, 0, 1)
    elif name == "slide_up":
        out = np.zeros(int(SR * 0.8))
        for k, f in enumerate((1046.5, 1174.7, 1318.5, 1568.0, 1760.0, 2093.0, 2637.0)):
            _place(np, out, _glock(np, f, 0.35, 0.11, 0.7) * 0.7, k * 0.045)
        out = _room(np, out, 0.25)
    elif name == "scratch":
        n = int(SR * 0.42)
        t = np.arange(n) / SR
        rate = np.where(t < 0.16, 1 + 4 * t / 0.16, np.maximum(0.15, 4.5 - 14 * (t - 0.16)))
        src = _lp(np, rng.standard_normal(4096), 0.55)
        idx = np.cumsum(rate) * 0.55
        out = src[idx.astype(int) % 4096] * (0.4 + 0.6 * np.sin(2 * math.pi * np.cumsum(260 * rate) / SR)) * np.clip(t / 0.01, 0, 1) * np.clip((0.42 - t) / 0.08, 0, 1)
    elif name == "cash":
        out = np.zeros(int(SR * 1.0))
        n = int(SR * 0.09)
        _place(np, out, rng.standard_normal(n) * _env(np, n, 0.0008, 0.018) * 0.8, 0.0)
        for at, f in ((0.12, 2093.0), (0.12, 2637.0), (0.17, 3136.0)):
            _place(np, out, _glock(np, f, 0.8, 0.24) * 0.7, at)
        out = _room(np, out, 0.2)
    elif name == "magic":
        out = np.zeros(int(SR * 1.7))
        for k in range(22):
            f = 1046.5 * 2 ** ((k % 5) * 2 / 12 + (k // 5) * 0.5)
            _place(np, out, _glock(np, min(f, 6500), 0.5, 0.15, 0.6) * (0.35 + 0.02 * k), k * 0.048)
        out = _room(np, out, 0.35, 1.2)
    else:
        raise KeyError(name)      # 실제 녹음으로만 있는 소리
    # 효과음끼리 체감 크기를 맞춘다: 평균 세기(RMS) 0.22 목표, 단 최고점은 0.9 넘지 않게
    peak = float(np.max(np.abs(out))) or 1.0
    rms = float(np.sqrt(np.mean(out ** 2))) or 1.0
    return out * min(0.9 / peak, 0.22 / rms)


def _write_wav(path: Path, samples) -> Path:
    np = _np()
    data = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    return path


def sample_path(name: str) -> Path:
    """미리듣기용 효과음 WAV (임시 폴더에 한 번 만들어 재사용)."""
    d = Path(tempfile.gettempdir()) / "autoedit_sfx_v2"   # 소리를 고치면 숫자를 올린다 (만들어 둔 옛 파일을 쓰지 않게)
    d.mkdir(exist_ok=True)
    p = d / f"{name}.wav"
    if not p.exists():
        _write_wav(p, _synth(name))
    return p


def _cue_time(cap: Caption) -> float:
    """효과음 타이밍 = 첫 강조 단어(크게/형광펜/빨강 우선) 시작, 없으면 자막 시작."""
    from .styles import words_for

    words = words_for(cap)
    emph = cap.emph or {}
    for kinds in (("big", "marker", "red"), ("color",)):
        idx = sorted(i for i, k in emph.items() if k in kinds and i < len(words))
        if idx:
            return words[idx[0]].start
    return cap.start


def plan_cues(
    captions: List[Caption], auto: bool = False, extra: Optional[List[Tuple[float, str]]] = None
) -> List[Tuple[float, str]]:
    """(재생 시각, 효과음 이름) 목록. auto=True 면 강조 종류에 맞춰 자동 배치."""
    cues: List[Tuple[float, str]] = []
    for cap in captions:
        name = cap.sfx
        if not name and auto and cap.emph:
            for kind in ("marker", "big", "red"):
                if kind in cap.emph.values():
                    name = AUTO_BY_EMPH[kind]
                    break
        if name and name in SFX_LIST:
            cues.append((_cue_time(cap), name))
    cues += [(t, n) for t, n in (extra or []) if n in SFX_LIST]
    # 너무 붙어 있으면(0.6초 이내) 시끄러우니 뒤의 것을 뺀다
    cues.sort()
    out: List[Tuple[float, str]] = []
    for t, n in cues:
        if not out or t - out[-1][0] >= 0.6:
            out.append((t, n))
    return out


def apply_sfx(
    video: Path,
    captions: List[Caption],
    out_path: Path,
    work_dir: Path,
    *,
    volume: float = 0.5,
    auto: bool = False,
    run: Optional[Callable] = None,
    extra: Optional[List[Tuple[float, str]]] = None,
) -> Path:
    """효과음을 영상 음성에 섞는다. 효과음이 하나도 없으면 원본 경로를 그대로 돌려준다."""
    from .ffmpeg import probe_duration, run as ff_run
    from .utils import logger

    cues = plan_cues(captions, auto, extra)
    if not cues:
        return video
    np = _np()
    dur = probe_duration(video)
    track = np.zeros(int(SR * (dur + 1.5)))
    cache: Dict[str, object] = {}
    for t, name in cues:
        if name not in cache:
            cache[name] = _synth(name)
        _place(np, track, cache[name], max(0.0, t - 0.02))
    wav = _write_wav(work_dir / f"{out_path.stem}_sfx.wav", track * volume)
    logger.info("효과음 %d개 삽입", len(cues))
    (run or ff_run)(
        [
            "ffmpeg", "-y", "-i", str(video), "-i", str(wav),
            "-filter_complex",
            "[0:a][1:a]amix=inputs=2:duration=first:normalize=0[a]",
            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            str(out_path),
        ]
    )
    return out_path


refresh_my_sfx()
