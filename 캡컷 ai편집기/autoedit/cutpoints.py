"""전문가 컷 지점 — 어디서 자를지를 '편집자의 귀'로 정한다.

Phase 2(엣지 스튜디오 2.0). 음성인식 단어 시각만 믿고 자르면 숨소리 중간·단어 꼬리에서 '뚝' 끊긴다.
여기서는 오디오 에너지 곡선을 읽어 다음 규칙으로 컷 지점을 보정한다.

  ① 말 끝 호흡에서 자른다 — 단어 끝 뒤, 소리가 바닥(무음)까지 내려온 첫 지점 + 80ms 여유.
  ② 숨소리 중간은 절대 피한다 — 여유 구간 안에서 숨(작은 에너지 봉우리)이 시작되면 그 직전에서 끝낸다.
  ③ 들어오는 쪽은 말 시작 전 호흡을 통째로 살린다 — 문장 앞 들숨은 자연스럽고, 반 토막 난 들숨은 티가 난다.
  ④ 단어 경계 +80ms — 어떤 경우에도 단어 꼬리를 물지 않는다.

컷 강도 3단(가볍게/보통/세게)의 모든 수치는 CutProfile 한 곳에 둔다 (서버·CLI·앱이 같은 값을 쓴다).
"""

from __future__ import annotations

import re
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from .ffmpeg import extract_audio
from .utils import logger, merge_intervals

Seg = Tuple[float, float]


# ──────────────────────────────────────────────────────────────────────────────
# 컷 강도 프로필
# ──────────────────────────────────────────────────────────────────────────────
@dataclass
class CutProfile:
    """컷 강도 한 단계의 모든 수치. 앱의 '가볍게/보통/세게'가 곧 이것이다."""

    key: str
    label: str
    desc: str
    pad: float = 0.08            # 단어 경계 여유(초). 스펙: +80ms
    bridge_gap: float = 0.35     # 말 사이 이보다 짧은 틈은 자르지 않는다(초)
    min_keep: float = 0.30       # 이보다 짧은 말 토막은 버린다(초)
    fillers: bool = True         # 추임새("어/음/아") 컷
    stutter: str = "exact"       # 더듬 제거: none / exact(같은 말 반복) / prefix(앞글자 더듬 "그 그러니까"까지)
    dup_sentences: bool = False  # 같은 문장 재촬영(NG 테이크) 앞 것 컷
    backchannel: bool = False    # "네/그렇죠/음 그니까"만 있는 잡담 문장 컷
    breath: bool = True          # 호흡 기반 컷 지점 보정
    fade_frames: int = 2         # 컷마다 크로스페이드 프레임 수
    jcut: float = 0.10           # J컷: 소리가 먼저 들어오고 영상은 이만큼 늦게 바뀐다(초). 문장 사이 컷에만
    jcut_min_gap: float = 0.40   # 잘린 틈이 이보다 길 때만 J컷(문장 경계로 본다)
    punch: float = 1.04          # 펀치인: 컷마다 번갈아 이 배율로 살짝 확대(1.0 = 끔). 스펙: 3~5%
    min_gap: float = 0.20        # 보정 뒤 컷 틈이 이보다 짧으면 자르지 않고 이어 둔다(크로스페이드+J컷 자리)
    min_pause: float = 0.45      # 단어 사이 틈이 이보다 짧으면 어떤 강도에서도 자르지 않는다 — 한 호흡 안의 말


PROFILES: Dict[str, CutProfile] = {
    "gentle": CutProfile(
        "gentle", "가볍게", "무음·추임새만 정리해요",
        bridge_gap=0.60, stutter="exact", dup_sentences=False, backchannel=False,
    ),
    "normal": CutProfile(
        "normal", "보통", "무음·추임새·더듬·같은 말 반복까지 정리해요",
        bridge_gap=0.35, stutter="prefix", dup_sentences=True, backchannel=False,
    ),
    "strong": CutProfile(
        "strong", "세게", "잡담(네·그렇죠·음 그니까)까지 잘라 밀도를 높여요",
        bridge_gap=0.18, stutter="prefix", dup_sentences=True, backchannel=True,
    ),
}


def profile(key: Optional[str]) -> CutProfile:
    return PROFILES.get(key or "normal", PROFILES["normal"])


# ──────────────────────────────────────────────────────────────────────────────
# 오디오 에너지 곡선
# ──────────────────────────────────────────────────────────────────────────────
class Envelope:
    """10ms 간격 RMS(dBFS) 곡선. 말/숨/무음을 구분하는 문턱값을 영상마다 스스로 잡는다."""

    HOP = 0.010
    WIN = 0.020

    def __init__(self, db: np.ndarray, hop: float):
        self.db = db
        self.hop = hop
        self.duration = len(db) * hop
        voiced = db[db > db.min() + 1.0] if len(db) else db
        self.floor = float(np.percentile(voiced, 10)) if len(voiced) else -70.0
        self.speech = float(np.percentile(voiced, 90)) if len(voiced) else -20.0
        # 바닥보다 8dB 위 또는 말소리보다 28dB 아래 중 높은 쪽 = '조용하다'의 기준.
        # 숨소리(보통 말소리 -20~-30dB)는 이 위에 걸려 '조용하지 않음'으로 잡힌다 → 숨 중간을 피할 수 있다.
        self.thresh = max(self.floor + 8.0, self.speech - 28.0)

    @classmethod
    def from_video(cls, video: Path) -> "Envelope":
        wd = Path(tempfile.mkdtemp(prefix="env_"))
        wav = wd / "a.wav"
        try:
            extract_audio(video, wav, 16000)
            with wave.open(str(wav), "rb") as w:
                sr = w.getframerate()
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        finally:
            try:
                wav.unlink()
                wd.rmdir()
            except OSError:
                pass
        hop = int(sr * cls.HOP)
        win = int(sr * cls.WIN)
        if len(pcm) < win:
            return cls(np.full(1, -90.0, dtype=np.float32), cls.HOP)
        sq = np.concatenate([[0.0], np.cumsum(pcm.astype(np.float64) ** 2)])
        n = (len(pcm) - win) // hop + 1
        idx = np.arange(n) * hop
        mean_sq = (sq[idx + win] - sq[idx]) / win
        db = (10.0 * np.log10(mean_sq + 1e-10)).astype(np.float32)
        return cls(db, cls.HOP)

    # ── 조회 ────────────────────────────────────────────────────────────
    def _i(self, t: float) -> int:
        return int(min(max(t, 0.0) / self.hop, len(self.db) - 1))

    def level(self, t: float) -> float:
        return float(self.db[self._i(t)])

    def quiet(self, t: float, hold: float = 0.03) -> bool:
        """t 를 끝으로 하는 hold 구간이 전부 문턱 아래인가 (한 프레임 요행은 조용함으로 치지 않는다)."""
        i = self._i(t)
        need = max(1, int(round(hold / self.hop)))
        lo = max(0, i - need + 1)
        return bool(np.all(self.db[lo:i + 1] < self.thresh))

    def peak(self, a: float, b: float) -> float:
        """[a, b] 안의 최대 레벨(dB)."""
        return float(self.db[self._i(a):self._i(b) + 1].max())

    def argmin(self, a: float, b: float) -> float:
        """[a, b] 안에서 가장 조용한 지점."""
        i, j = self._i(a), self._i(b)
        if j <= i:
            return a
        return (i + int(np.argmin(self.db[i:j + 1]))) * self.hop

    def first_quiet_after(self, t: float, limit: float, hold: float = 0.03) -> Optional[float]:
        """t 이후 limit 초 안에서, 소리가 문턱 아래로 내려가 hold 만큼 머무는 첫 지점."""
        i, end = self._i(t), self._i(t + limit)
        need = max(1, int(round(hold / self.hop)))
        run = 0
        for k in range(i, end + 1):
            if self.db[k] < self.thresh:
                run += 1
                if run >= need:
                    return (k - need + 1) * self.hop
            else:
                run = 0
        return None

    def first_loud_in(self, a: float, b: float) -> Optional[float]:
        """[a, b] 안에서 소리가 문턱 위로 올라오는 첫 지점(숨·말 시작)."""
        for k in range(self._i(a), self._i(b) + 1):
            if self.db[k] >= self.thresh:
                return k * self.hop
        return None

    def last_quiet_before(self, t: float, limit: float, hold: float = 0.03) -> Optional[float]:
        """t 에서 거꾸로 limit 초 안에서, 마지막으로 hold 만큼 연속 조용했던 지점의 끝(= 소리 시작 직전)."""
        i, lo = self._i(t), self._i(max(0.0, t - limit))
        need = max(1, int(round(hold / self.hop)))
        run = 0
        for k in range(i, lo - 1, -1):
            if self.db[k] < self.thresh:
                run += 1
                if run >= need:
                    return (k + need - 1) * self.hop
            else:
                run = 0
        return None

    def bump_onset_before(self, t: float, limit: float) -> float:
        """t 가 소리 봉우리(숨) 안이면 그 봉우리가 시작된 지점, 아니면 t. 봉우리가 limit 보다 길면 그 안의 가장 조용한 곳."""
        if self.quiet(t):
            return t
        q = self.last_quiet_before(t, limit)
        return (q + self.hop) if q is not None else self.argmin(max(0.0, t - limit), t)


# ──────────────────────────────────────────────────────────────────────────────
# 더듬·잡담 판정 (단어·문장 텍스트 기반 휴리스틱 — API 키가 있으면 smart_edit 가 더한다)
# ──────────────────────────────────────────────────────────────────────────────
_STRIP = re.compile(r"[\s.,!?~…·\-\"'’”()]+")
# 홀로 쓰여도 뜻이 있는 한 글자 부사 — "다 다른", "더 더해", "안 안돼"는 더듬이 아니다
_LEGIT_ONE = {"다", "더", "안", "못", "잘", "꼭", "딱", "좀", "막", "참", "또", "꽉", "쭉", "쫙"}
# 반복돼도 뜻이 없는 말 — 같은 말 반복이면 바로 더듬
_DEMON = {"그", "저", "이", "뭐", "아니", "근데", "그냥", "이제", "막", "좀", "아", "어", "음", "응", "네", "예"}
# 잡담(맞장구)만으로 된 문장
_BACKCHANNEL = {
    "네", "예", "응", "어", "음", "아", "오", "흠", "네네", "예예", "응응", "어어",
    "그렇죠", "그죠", "그치", "그치요", "그니까", "그러니까", "그러니깐", "맞아", "맞아요", "맞죠", "맞습니다",
    "그래", "그래요", "그렇지", "그렇습니다", "아니", "뭐", "자", "오케이", "오키", "옛", "그럼", "일단", "이제", "뭐지",
}


def _norm(t: str) -> str:
    return _STRIP.sub("", t)


def stutter_indices(words: Sequence, mode: str) -> Set[int]:
    """더듬으로 보이는 '앞쪽' 단어 번호. 연속 반복은 마지막 하나만 남긴다.

    exact : "이거 이거 좋다" → 첫 '이거' 컷 / "그 그 그러니까" → 앞의 '그' 둘 컷
    prefix: 위 + "스마 스마트시티", "저 저기요" 처럼 앞글자만 뱉고 다시 말한 것도 컷
    """
    drop: Set[int] = set()
    if mode == "none" or len(words) < 2:
        return drop
    norms = [_norm(w.text) for w in words]
    for i in range(len(words) - 1):
        a, b = norms[i], norms[i + 1]
        if not a or not b:
            continue
        if words[i + 1].start - words[i].end > 0.5:
            continue
        if a == b and (len(a) >= 2 or a in _DEMON):
            drop.add(i)
            continue
        if mode == "prefix" and len(a) <= 3 and len(b) > len(a) and b.startswith(a) and a not in _LEGIT_ONE:
            drop.add(i)
    return drop


def is_backchannel(text: str) -> bool:
    toks = [_norm(t) for t in text.split()]
    toks = [t for t in toks if t]
    return 0 < len(toks) <= 3 and all(t in _BACKCHANNEL for t in toks)


# ──────────────────────────────────────────────────────────────────────────────
# 컷 지점 보정
# ──────────────────────────────────────────────────────────────────────────────
@dataclass
class Refined:
    keep: List[Seg]
    moved_end: int = 0      # 호흡 끝으로 옮긴 끝점 수
    moved_start: int = 0    # 들숨 앞으로 옮긴 시작점 수
    merged: int = 0         # 틈이 너무 짧아 이어 둔 컷 수
    notes: List[str] = field(default_factory=list)


def refine(raw: Sequence[Seg], env: Optional[Envelope], prof: CutProfile, total: float) -> Refined:
    """단어 시각으로 만든 구간(raw)을 호흡 규칙으로 보정한다. raw 는 정렬·겹침 없음.

    끝점: 마지막 단어 끝 → 소리가 바닥에 닿는 첫 지점(≤0.45s) → +pad. 그 여유 안에서 숨이 시작되면 숨 직전.
    시작점: 첫 단어 시작 → 소리가 올라오기 직전 지점(≤0.30s) → -pad. 그 지점이 들숨 한가운데면 들숨 시작까지.
    """
    out: List[Seg] = []
    r = Refined(keep=[])
    segs = [(max(0.0, a), min(total, b)) for a, b in raw if b > a]
    prev_w_end: Optional[float] = None
    for k, (a, b) in enumerate(segs):
        prev_end = out[-1][1] if out else 0.0
        next_start = segs[k + 1][0] if k + 1 < len(segs) else total
        # 보정 전 단어 경계는 pad 가 이미 더해져 있으므로 원래 단어 끝/시작으로 되돌려 생각한다
        w_end, w_start = b - prof.pad, a + prof.pad

        if env is not None and prof.breath:
            # ── 말 사이 틈이 min_pause 보다 짧거나 120ms 이상 이어지는 침묵이 없으면 자르지 않는다 (같은 호흡으로 이어 말한 것) ──
            gap_words = w_start - prev_w_end if prev_w_end is not None else 9.0
            if out and prev_w_end is not None and (
                gap_words < prof.min_pause
                or env.first_quiet_after(prev_w_end, max(0.0, gap_words), hold=0.12) is None
            ):
                out[-1] = (out[-1][0], max(out[-1][1], b))
                prev_w_end = w_end
                r.merged += 1
                r.notes.append(f"{prev_end:.2f}~{a:.2f}s 틈에 침묵 없음 → 이어 둠")
                continue
            # ── 끝: 말 끝 호흡 ──
            limit_end = max(w_end + prof.pad, min(w_end + 0.8, next_start - 0.05))
            q = env.first_quiet_after(w_end, 0.45)
            if q is None:
                # 말 뒤에 소리가 바로 이어진다. 숨·잡음(말소리보다 10dB 이상 작음)이면 끝날 때까지 타고, 말소리면 바로 뒤에서 끊는다
                q2 = env.first_quiet_after(w_end, limit_end - w_end)
                soft = env.peak(w_end + 0.02, (q2 if q2 is not None else limit_end)) < env.speech - 10.0
                if q2 is not None and soft:
                    end = min(q2 + 0.02, limit_end)
                    r.notes.append(f"{w_end:.2f}s 뒤 숨·잡음 {q2:.2f}s 까지 살림")
                else:
                    end = max(w_end + prof.pad, env.argmin(w_end + prof.pad, min(w_end + 0.25, limit_end)))
                    r.notes.append(f"{w_end:.2f}s 뒤 소리 이어짐 → {end:.2f}s(가장 조용한 곳)에서 끊음")
            else:
                end = q + prof.pad
                bump = env.first_loud_in(q, end)
                if bump is not None and bump > q + 0.01:
                    # 여유 구간 안에서 숨(작은 봉우리)이 시작된다. 숨 중간은 절대 안 자른다:
                    #  · 숨이 짧고 말소리보다 10dB 이상 작고 다음 말 전에 끝나면 → 숨을 통째로 살리고 그 뒤에서
                    #  · 아니면(다른 말소리가 이어짐) → 숨 직전에서
                    bend = env.first_quiet_after(bump, max(0.05, limit_end - bump))
                    peak = env.peak(bump, min(bump + 0.6, next_start))
                    if bend is not None and peak < env.speech - 10.0 and bend + 0.02 <= limit_end:
                        end = bend + 0.02
                        r.notes.append(f"{w_end:.2f}s 뒤 숨 {bump:.2f}~{bend:.2f}s 통째로 살림")
                    else:
                        end = max(bump - 0.01, w_end + 0.03)
                        r.notes.append(f"{w_end:.2f}s 뒤 소리 {bump:.2f}s 직전에서 끊음")
            if abs(end - b) > 0.015:
                r.moved_end += 1
            # ── 시작: 들숨 통째로 ──
            q2 = env.last_quiet_before(w_start, 0.30)
            onset = (q2 + env.hop) if q2 is not None else w_start
            start = onset - prof.pad
            start = env.bump_onset_before(start, 0.30)
            if abs(start - a) > 0.015:
                r.moved_start += 1
        else:
            start, end = a, b

        start = max(prev_end, start, 0.0)
        end = min(end, next_start, total)
        if end - start < 0.05:
            start, end = a, b
        if out and start - out[-1][1] < prof.min_gap:
            out[-1] = (out[-1][0], max(out[-1][1], end))
            r.merged += 1
        else:
            out.append((start, end))
        prev_w_end = w_end
    r.keep = [(round(a, 3), round(b, 3)) for a, b in out if b - a > 0]
    return r


# ──────────────────────────────────────────────────────────────────────────────
# 검증 — 컷 지점에서 숨소리·단어 잘림을 수치로 확인한다 (귀 대신 측정)
# ──────────────────────────────────────────────────────────────────────────────
def audit(keep: Sequence[Seg], env: Optional[Envelope], words: Sequence, total: float) -> Dict:
    """각 컷 경계가 ① 소리 한가운데가 아닌지(경계 양쪽 30ms 가 모두 크면 '잘림') ② 남긴 단어가 여유를 갖는지 센다.

    경계 한쪽만 큰 것은 소리의 가장자리에서 자른 것(숨 시작·말 끝)이라 정상이다. 들리는 건 '한가운데' 컷이다."""
    breath_bad: List[Dict] = []
    word_bad: List[Dict] = []
    bounds: List[Tuple[str, float]] = []
    for k, (a, b) in enumerate(keep):
        if a > 0.02:
            bounds.append(("in", a))
        if b < total - 0.02:
            bounds.append(("out", b))
    borderline: List[Dict] = []
    if env is not None:
        for kind, t in bounds:
            # 경계 양쪽(각 30ms) 중 조용한 쪽의 최대 레벨 — 양쪽 다 크면 소리 한가운데를 자른 것
            lv = min(env.peak(t - 0.035, t - 0.005), env.peak(t + 0.005, t + 0.035))
            item = {"t": round(t, 3), "kind": kind, "db": round(lv, 1), "thresh": round(env.thresh, 1)}
            if lv >= env.thresh + 3.0:
                breath_bad.append(item)
            elif lv >= env.thresh:
                borderline.append(item)
    for w in words:
        mid = (w.start + w.end) / 2
        for a, b in keep:
            if a <= mid <= b:
                head, tail = w.start - a, b - w.end
                if (head < 0.06 and a > 0.02) or (tail < 0.06 and b < total - 0.02):
                    word_bad.append({"text": w.text, "start": round(w.start, 3), "end": round(w.end, 3),
                                     "head": round(head, 3), "tail": round(tail, 3)})
                break
    return {
        "cuts": max(0, len(keep) - 1),
        "boundaries": len(bounds),
        "breath_clips": len(breath_bad),
        "borderline": len(borderline),
        "word_clips": len(word_bad),
        "breath_detail": breath_bad[:20],
        "borderline_detail": borderline[:20],
        "word_detail": word_bad[:20],
        "thresh_db": round(env.thresh, 1) if env is not None else None,
        "floor_db": round(env.floor, 1) if env is not None else None,
        "speech_db": round(env.speech, 1) if env is not None else None,
    }


def subtract(keep: Sequence[Seg], holes: Sequence[Seg], min_hole: float = 0.12) -> List[Seg]:
    """keep 에서 holes(더듬·추임새 단어 구간)를 뺀다. 너무 짧은 구멍(min_hole 미만)은 무시 — 미세 컷은 오히려 티가 난다."""
    out: List[Seg] = []
    hs = [(a, b) for a, b in merge_intervals(list(holes)) if b - a >= min_hole]
    for a, b in keep:
        cur = a
        for x, y in hs:
            if y <= cur or x >= b:
                continue
            if x > cur:
                out.append((cur, x))
            cur = max(cur, y)
        if cur < b:
            out.append((cur, b))
    return out


__all__ = [
    "CutProfile", "PROFILES", "profile", "Envelope", "Refined", "refine", "audit",
    "stutter_indices", "is_backchannel", "subtract",
]
