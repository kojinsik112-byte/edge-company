"""전문가 컷(Pro Cut) — 엣지 스튜디오 2.0 Phase 2 기초.

편집자가 손으로 하는 일 중 '컷의 질감'을 담당한다.

  1) 입력 정규화: 폰 HDR(HLG/PQ) → SDR 톤매핑, 회전 반영, 잡음 제거, -16 LUFS 정규화
  2) 구간 잇기: 남길 구간(keep)을 이어 붙이되 컷마다 2프레임 크로스페이드(영상 xfade + 소리 acrossfade)
     → 점프컷이 '툭' 끊기지 않고 의도된 편집처럼 보인다
  3) 시간 지도: 원본 시각 ↔ 편집본 시각 변환 (자막·효과음·로고 전부 이걸로 옮긴다)
  4) 외부 효과음 믹스: assets/sfx 의 실제 음원(Epidemic Sound 등)을 지정 시각에 -14dB 기준으로 깐다
  5) 훅 자막: 숏츠 상단 안전영역(위 1/3)에 띄우는 큰 제목 (단어 애니메이션 없이 또렷하게)

기존 silence.render_cut(하드 컷)과 sfx.apply_sfx(합성 효과음)는 그대로 두고, 이 모듈은 그 '프로 버전'이다.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .config import OutputConfig
from .ffmpeg import encode_args, _header, has_audio, probe_duration, run
from .transcribe import Caption, Word
from .utils import logger

Seg = Tuple[float, float]

# ───────────────────────────── 1) 입력 정규화 ─────────────────────────────


def hdr_transfer(video: Path) -> Optional[str]:
    """HDR 영상이면 전달함수 이름(arib-std-b67=HLG / smpte2084=PQ), 아니면 None."""
    info = _header(video)
    m = re.search(r"(arib-std-b67|smpte2084)", info)
    return m.group(1) if m else None


def tonemap_filter(transfer: str) -> str:
    """HDR → SDR(BT.709) 톤매핑 필터. hable 커브가 폰 HLG 영상에서 가장 자연스럽다."""
    return (
        f"zscale=tin={transfer}:min=bt2020nc:pin=bt2020:t=linear:npl=100,format=gbrpf32le,"
        "zscale=p=bt709,tonemap=tonemap=hable:desat=0:peak=10,"
        "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
    )


def normalize_source(
    video: Path,
    out_path: Path,
    out_cfg: OutputConfig,
    *,
    denoise: bool = True,
    lufs: float = -16.0,
    tonemap: bool = True,
    fps: Optional[int] = None,
) -> Path:
    """원본을 편집하기 좋은 중간 파일로: SDR·회전 반영·CFR·정규화된 소리. 거의 무손실(inter_crf)."""
    vf: List[str] = []
    tr = hdr_transfer(video) if tonemap else None
    if tr:
        logger.info("HDR(%s) 영상 → SDR 톤매핑", "HLG" if tr == "arib-std-b67" else "PQ")
        vf.append(tonemap_filter(tr))
    vf.append("setsar=1")
    af: List[str] = []
    if has_audio(video):
        if denoise:
            af.append("afftdn=nf=-25")
        af.append(f"loudnorm=I={lufs}:TP=-1.5:LRA=11")
        af.append("aformat=sample_rates=48000:channel_layouts=stereo")
    args = [
        "ffmpeg", "-y", "-i", str(video),
        "-vf", ",".join(vf),
        "-r", str(fps or out_cfg.fps), "-fps_mode", "cfr",
        *encode_args(out_cfg, out_cfg.inter_crf, out_cfg.inter_preset),
        "-pix_fmt", "yuv420p",
    ]
    if af:
        args += ["-af", ",".join(af), "-c:a", "aac", "-b:a", out_cfg.audio_bitrate]
    args += ["-movflags", "+faststart", str(out_path)]
    run(args, show_progress=True)
    return out_path


def to_sdr(video: Path, out_path: Path, out_cfg: OutputConfig) -> Optional[Path]:
    """HDR(HLG/PQ) 폰 영상을 SDR(BT.709)로 **한 번만** 바꾼다. 소리는 그대로, 화질은 중간 파일 등급(거의 무손실).

    안 바꾸면 완성본이 HDR 색 태그를 단 채 8비트 H.264 로 나가 일반 플레이어·유튜브·카톡에서 뿌옇고 탁하게 보인다
    (갤럭시 기본 촬영 = HDR10+). SDR 영상이면 None 을 돌려주고 아무 것도 하지 않는다."""
    tr = hdr_transfer(video)
    if not tr:
        return None
    from . import ffmpeg as ff

    logger.info("HDR(%s) 영상 → SDR 색 변환 (한 번만, 거의 무손실)", "HLG" if tr == "arib-std-b67" else "PQ")
    ff.PROGRESS_LABEL = "HDR 색 변환"
    try:
        run([
            "ffmpeg", "-y", "-filter_threads", str(max(2, (os.cpu_count() or 4) - 2)), "-i", str(video),
            "-vf", tonemap_filter(tr) + ",setsar=1",
            *encode_args(out_cfg, out_cfg.inter_crf, out_cfg.inter_preset),
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(out_path),
        ], show_progress=True)
    finally:
        ff.PROGRESS_LABEL = "인코딩"
    return out_path


# ───────────────────────────── 2·3) 크로스페이드 컷 + 시간 지도 ─────────────────────────────


@dataclass
class EditMap:
    """원본 시각 ↔ 편집본 시각. keep 은 원본 기준 남긴 구간(정렬·겹침 없음), fade 는 컷마다 겹친 시간."""

    keep: List[Seg]
    fade: float = 0.0

    def starts(self) -> List[float]:
        """편집본에서 각 구간이 시작하는 시각."""
        out, acc = [], 0.0
        for k, (a, b) in enumerate(self.keep):
            out.append(acc - (self.fade * k if k else 0.0))
            acc += (b - a) - (self.fade if k else 0.0)
        return out

    @property
    def duration(self) -> float:
        return sum(b - a for a, b in self.keep) - self.fade * max(0, len(self.keep) - 1)

    def to_edit(self, t: float) -> Optional[float]:
        """원본 → 편집본. 잘린 곳이면 None."""
        for (a, b), s in zip(self.keep, self.starts()):
            if a - 1e-6 <= t <= b + 1e-6:
                return s + (min(max(t, a), b) - a)
        return None

    def snap(self, t: float) -> float:
        """잘린 곳에 떨어진 시각을 가장 가까운 남은 경계의 편집본 시각으로."""
        v = self.to_edit(t)
        if v is not None:
            return v
        best, best_d = 0.0, 1e9
        for (a, b), s in zip(self.keep, self.starts()):
            for src, dst in ((a, s), (b, s + (b - a))):
                if abs(src - t) < best_d:
                    best, best_d = dst, abs(src - t)
        return best

    def to_source(self, t: float) -> float:
        for (a, b), s in zip(self.keep, self.starts()):
            if s - 1e-6 <= t <= s + (b - a) + 1e-6:
                return a + (t - s)
        return self.keep[-1][1] if self.keep else t

    def cut_points(self) -> List[float]:
        """편집본에서 컷(장면 전환)이 일어나는 시각들 — 전환 효과음 자리."""
        return self.starts()[1:]


def _norm_keep(keep: Sequence[Sequence[float]], total: float, min_len: float = 0.2) -> List[Seg]:
    segs = sorted((max(0.0, float(a)), min(total, float(b))) for a, b in keep)
    out: List[Seg] = []
    for a, b in segs:
        if b - a < min_len:
            continue
        if out and a <= out[-1][1] + 0.02:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def render_cut_xfade(
    video: Path,
    keep: Sequence[Sequence[float]],
    out_path: Path,
    out_cfg: OutputConfig,
    *,
    fade_frames: int = 2,
    transition: str = "fade",
) -> Tuple[Path, EditMap]:
    """남길 구간을 잇는다. 컷마다 fade_frames 만큼 영상·소리를 겹쳐(크로스페이드) '툭' 끊김을 없앤다."""
    total = probe_duration(video)
    segs = _norm_keep(keep, total)
    if not segs:
        raise ValueError("남길 구간이 없습니다")
    fps = out_cfg.fps or 30
    fade = fade_frames / float(fps)
    audio = has_audio(video)
    n = len(segs)
    if n == 1:
        fade = 0.0

    filt: List[str] = []
    for i, (a, b) in enumerate(segs):
        filt.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]")
        if audio:
            filt.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{i}]")
    if n == 1:
        vout, aout = "[v0]", "[a0]"
    else:
        durs = [b - a for a, b in segs]
        prev_v, prev_a = "[v0]", "[a0]"
        acc = durs[0]
        for i in range(1, n):
            offset = acc - fade
            filt.append(
                f"{prev_v}[v{i}]xfade=transition={transition}:duration={fade:.4f}:offset={offset:.4f}[x{i}]"
            )
            if audio:
                filt.append(f"{prev_a}[a{i}]acrossfade=d={fade:.4f}:c1=tri:c2=tri[y{i}]")
            prev_v, prev_a = f"[x{i}]", f"[y{i}]"
            acc = offset + durs[i]
        vout, aout = prev_v, prev_a

    args = ["ffmpeg", "-y", "-i", str(video), "-filter_complex", ";".join(filt), "-map", vout]
    if audio:
        args += ["-map", aout, "-c:a", "aac", "-b:a", out_cfg.audio_bitrate]
    args += [
        *encode_args(out_cfg, out_cfg.inter_crf, out_cfg.inter_preset),
        "-pix_fmt", "yuv420p", "-r", str(fps), str(out_path),
    ]
    logger.info("전문가 컷: %d구간, 컷 %d곳에 %d프레임 크로스페이드", n, n - 1, fade_frames if n > 1 else 0)
    run(args, show_progress=True)
    return out_path, EditMap(segs, fade)


def remap_captions(captions: List[Caption], emap: EditMap) -> List[Caption]:
    """자막·단어 시간을 편집본 시간으로 옮긴다. 통째로 잘린 자막은 뺀다."""
    out: List[Caption] = []
    for c in captions:
        if c.words:
            words = []
            for w in c.words:
                mid = (w.start + w.end) / 2
                if emap.to_edit(mid) is None:
                    continue
                words.append(Word(emap.snap(w.start), emap.snap(w.end), w.text, w.prob))
            if not words:
                continue
            # 글자(text)와 단어 수가 다르면 words_for 가 비율로 다시 나눈다 — 글자는 사람이 고친 그대로
            start, end = words[0].start, max(words[-1].end, words[0].start + 0.3)
            text = c.text if len(c.text.split()) == len(words) else " ".join(w.text for w in words)
            out.append(Caption(start, end, text, words, emph=c.emph, pos=c.pos, align=c.align, sfx=c.sfx, zoom=c.zoom, size=c.size, dy=c.dy))
        else:
            mid = (c.start + c.end) / 2
            if emap.to_edit(mid) is None:
                continue
            out.append(Caption(emap.snap(c.start), max(emap.snap(c.end), emap.snap(c.start) + 0.3), c.text,
                               None, emph=c.emph, pos=c.pos, align=c.align, sfx=c.sfx, zoom=c.zoom, size=c.size, dy=c.dy))
    return out


# ───────────────────────────── 4) 외부 효과음 믹스 ─────────────────────────────


@dataclass
class SfxCue:
    at: float            # 편집본 시각(초)
    path: Path           # 음원 파일 (mp3/wav)
    gain_db: float = -14.0
    name: str = ""


def sfx_library(assets_dir: Path) -> Dict[str, Path]:
    """assets/sfx 의 음원 목록 {이름: 경로}. sources.json 에 출처가 함께 기록된다."""
    d = assets_dir / "sfx"
    if not d.exists():
        return {}
    return {p.stem: p for p in sorted(d.iterdir()) if p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a")}


def record_sfx_source(assets_dir: Path, name: str, info: Dict) -> None:
    """효과음 출처 기록(assets/sfx/sources.json). 라이선스 추적용."""
    d = assets_dir / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    f = d / "sources.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    data[name] = info
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def thin_cues(cues: List[SfxCue], *, min_gap: float = 0.8, per_10s: int = 2) -> List[SfxCue]:
    """효과음 과밀 방지: 0.8초 안에 겹치면 뒤 것을 빼고, 10초 창에 2개를 넘으면 뺀다."""
    cues = sorted(cues, key=lambda c: c.at)
    out: List[SfxCue] = []
    for c in cues:
        if out and c.at - out[-1].at < min_gap:
            continue
        if sum(1 for o in out if c.at - o.at < 10.0) >= per_10s:
            continue
        out.append(c)
    return out


def mix_sfx_files(video: Path, cues: Sequence[SfxCue], out_path: Path, out_cfg: OutputConfig) -> Path:
    """실제 음원 효과음을 지정 시각에 섞는다. 영상은 복사(재인코딩 없음)."""
    cues = [c for c in cues if Path(c.path).exists()]
    if not cues or not has_audio(video):
        return video
    args = ["ffmpeg", "-y", "-i", str(video)]
    filt: List[str] = []
    labels: List[str] = []
    for i, c in enumerate(cues, start=1):
        args += ["-i", str(c.path)]
        ms = int(round(max(0.0, c.at) * 1000))
        filt.append(
            f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={c.gain_db:.1f}dB,"
            f"adelay={ms}|{ms}[s{i}]"
        )
        labels.append(f"[s{i}]")
    filt.append(
        f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo[base];"
        f"[base]{''.join(labels)}amix=inputs={len(cues) + 1}:duration=first:normalize=0:dropout_transition=0[a]"
    )
    args += [
        "-filter_complex", ";".join(filt), "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", out_cfg.audio_bitrate, str(out_path),
    ]
    logger.info("효과음 %d개 믹스 (%s)", len(cues), ", ".join(c.name or Path(c.path).stem for c in cues))
    run(args)
    return out_path


# ───────────────────────────── 5) 훅 자막 (숏츠 상단) ─────────────────────────────


def _ass_t(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_c(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def hook_ass(
    text: str,
    width: int,
    height: int,
    *,
    start: float = 0.0,
    end: float = 3.5,
    font: str = "Pretendard",
    accent: Optional[str] = None,
    box_color: str = "#13254A",
    text_color: str = "#FFFFFF",
    accent_color: str = "#FFA43B",
) -> str:
    """숏츠 상단 1/3 안전영역에 띄우는 훅 제목 ASS. 등장 시 살짝 떠오르며 페이드."""
    fs = int(round(width * 0.080))
    margin_v = int(round(height * 0.17))
    margin_lr = int(width * 0.07)
    lines = text.split("\n")
    body = "\\N".join(lines)
    if accent and accent in body:
        body = body.replace(accent, f"{{\\c{_ass_c(accent_color)}}}{accent}{{\\c{_ass_c(text_color)}}}")
    body = f"{{\\fad(180,180)\\move({width // 2},{margin_v + 14},{width // 2},{margin_v},0,160)}}" + body
    return (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {width}\nPlayResY: {height}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Hook,{font},{fs},{_ass_c(text_color)},{_ass_c(text_color)},{_ass_c(box_color, 0xFF)},"
        f"{_ass_c(box_color, 0x18)},1,0,0,0,100,100,0,0,4,{int(fs * 0.32)},0,8,{margin_lr},{margin_lr},{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, Effect, Text\n"
        f"Dialogue: 0,{_ass_t(start)},{_ass_t(end)},Hook,,0,0,,{body}\n"
    )


def burn_ass(video: Path, ass_path: Path, out_path: Path, out_cfg: OutputConfig, fonts_dir: Optional[Path] = None,
             *, final: bool = False) -> Path:
    """ASS 파일 하나를 영상에 굽는다 (libass)."""
    from .subtitles import _escape_filter_path

    vf = f"ass='{_escape_filter_path(ass_path)}'"
    if fonts_dir and fonts_dir.exists():
        vf += f":fontsdir='{_escape_filter_path(fonts_dir)}'"
    run([
        "ffmpeg", "-y", "-i", str(video), "-vf", vf,
        *encode_args(out_cfg, out_cfg.crf if final else out_cfg.inter_crf, out_cfg.preset if final else out_cfg.inter_preset),
        "-pix_fmt", "yuv420p", "-c:a", "copy", str(out_path),
    ], show_progress=True)
    return out_path


def encode_final(video: Path, out_path: Path, out_cfg: OutputConfig) -> Path:
    """최종 배포용 인코딩 (crf/preset 은 설정값, faststart)."""
    run([
        "ffmpeg", "-y", "-i", str(video),
        *encode_args(out_cfg, out_cfg.crf, out_cfg.preset),
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", out_cfg.audio_bitrate,
        "-movflags", "+faststart", str(out_path),
    ], show_progress=True)
    return out_path


def measure_loudness(video: Path) -> Dict[str, float]:
    """통합 라우드니스(LUFS)·트루피크 측정 (검수용)."""
    import subprocess

    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(video), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )
    m = re.search(r"\{[^{}]*\}", proc.stderr[-4000:])
    if not m:
        return {}
    d = json.loads(m.group(0))
    return {"lufs": float(d.get("input_i", 0)), "tp": float(d.get("input_tp", 0)), "lra": float(d.get("input_lra", 0))}


def normalize_loudness(video: Path, out_path: Path, lufs: float = -16.0, tp: float = -2.5,
                       audio_bitrate: str = "192k") -> Dict[str, float]:
    """최종 파일의 음량을 목표 LUFS 에 맞춘다 (영상은 재인코딩 없이 복사).

    가벼운 컴프레서(2:1) → 측정 이득 → 피크 리미터 순서. 리미터 문턱은 AAC 오버슈트를 감안해 -2.5dB.
    리미터가 많이 눌러 목표에 못 미치면 한 번 더 보정한다 (최대 2회).
    """
    limit = 10 ** (tp / 20)
    cur = video
    res: Dict[str, float] = {}
    for n in range(2):
        m = measure_loudness(cur)
        if not m:
            raise RuntimeError("음량 측정값을 읽지 못했어요")
        gain = lufs - m["lufs"]
        if abs(gain) < 0.3 and cur is not video:
            break
        tmp = out_path.with_name(out_path.stem + f"_ln{n}.mp4") if n == 0 else out_path
        comp = "acompressor=threshold=-20dB:ratio=2:attack=15:release=200:knee=4," if n == 0 else ""
        af = (f"{comp}volume={gain:.2f}dB,alimiter=limit={limit:.3f}:attack=5:release=80:level=false,"
              "aformat=sample_rates=48000:channel_layouts=stereo")
        run(["ffmpeg", "-y", "-i", str(cur), "-af", af, "-c:v", "copy", "-c:a", "aac", "-b:a", audio_bitrate,
             "-movflags", "+faststart", str(tmp)])
        res = measure_loudness(tmp)
        if n == 0:
            if abs(lufs - res.get("lufs", lufs)) < 0.5:
                tmp.replace(out_path)
                break
            cur = tmp
    for junk in out_path.parent.glob(out_path.stem + "_ln*.mp4"):
        junk.unlink(missing_ok=True)
    return measure_loudness(out_path)


# ───────────────────────────── 2b) 전문가 컷 렌더 (Phase 2) ─────────────────────────────


@dataclass
class ProCutReport:
    """컷마다 무엇을 했는지 — 편집 노트·검증용."""

    cuts: int = 0
    xfade: int = 0
    jcut: int = 0
    punch_in: int = 0
    hard: int = 0
    detail: List[Dict] = field(default_factory=list)


def render_cut_pro(
    video: Path,
    keep: Sequence[Sequence[float]],
    out_path: Path,
    out_cfg: OutputConfig,
    *,
    fade_frames: int = 2,
    jcut: float = 0.10,
    jcut_min_gap: float = 0.40,
    punch: float = 1.04,
) -> Tuple[Path, EditMap, ProCutReport]:
    """남길 구간을 '편집자처럼' 잇는다. 편집본 길이 = 남긴 구간 길이의 합 (시간 지도가 어긋나지 않는다).

    컷마다
      · 크로스페이드 fade_frames 프레임 — 겹치는 재료는 잘라낸 틈에서 가져온다(앞 구간 끝 f/2 + 뒤 구간 앞 f/2)
      · J컷 — 뒤 구간의 소리는 정시에, 영상은 jcut 초 늦게 바뀐다(앞 구간의 영상이 그만큼 더 보임). 문장 사이 컷에만.
      · 펀치인 — 구간마다 1.0 ↔ punch 배율을 번갈아 써서 점프컷을 의도된 줌처럼 보이게. 얼굴이 보이면 얼굴 중심으로 확대
    틈이 너무 짧으면(2프레임 미만) 그 컷은 하드컷으로 잇는다.
    """
    total = probe_duration(video)
    segs = _norm_keep(keep, total, min_len=0.05)
    if not segs:
        raise ValueError("남길 구간이 없습니다")
    from .ffmpeg import probe_dimensions, probe_fps

    fps = probe_fps(video) or out_cfg.fps or 30
    dims = probe_dimensions(video)
    audio = has_audio(video)
    n = len(segs)
    frame = 1.0 / fps
    rep = ProCutReport(cuts=n - 1)

    # 컷마다 f(크로스페이드)·j(J컷) 결정 — 틈에서 재료를 가져오므로 틈 길이에 맞춘다
    fades: List[float] = [0.0]
    js: List[float] = [0.0]
    for k in range(1, n):
        gap = segs[k][0] - segs[k - 1][1]
        f_frames = min(fade_frames, int(gap / frame / 2))
        f = f_frames * frame
        seg_len = segs[k][1] - segs[k][0]
        j = jcut if (jcut > 0 and gap >= jcut_min_gap and gap - f / 2 >= jcut and seg_len > jcut + f) else 0.0
        fades.append(f)
        js.append(j)
        if f > 0:
            rep.xfade += 1
        else:
            rep.hard += 1
        if j > 0:
            rep.jcut += 1

    def zoom_of(i: int) -> float:
        return punch if (punch and punch > 1.0 and i % 2 == 1) else 1.0

    filt: List[str] = []
    for i, (a, b) in enumerate(segs):
        f_in, f_out = fades[i], (fades[i + 1] if i + 1 < n else 0.0)
        j_in, j_out = js[i], (js[i + 1] if i + 1 < n else 0.0)
        va, vb = a + j_in - f_in / 2, b + j_out + f_out / 2
        aa, ab = a - f_in / 2, b + f_out / 2
        va, aa = max(0.0, va), max(0.0, aa)
        vb, ab = min(total, vb), min(total, ab)
        z = zoom_of(i)
        chain = f"[0:v]trim=start={va:.4f}:end={vb:.4f},setpts=PTS-STARTPTS,fps={fps}"
        if z > 1.0 and dims:
            W, H = dims
            # 얼굴 앵커(Phase 5): 얼굴이 보이면 그 자리를 중심으로 확대 — 없으면 화면 중앙·위 40%
            fx, fy = 0.5, 0.4
            try:
                from .faces import anchor as _face_anchor

                fa = _face_anchor(video, (a + b) / 2)
                if fa:
                    fx, fy = min(max(fa[0], 0.0), 1.0), min(max(fa[1], 0.0), 1.0)
                    rep.detail_face = getattr(rep, "detail_face", 0) + 1
            except Exception:  # noqa: BLE001
                pass
            chain += (
                f",crop=floor(iw/{z:.3f}/2)*2:floor(ih/{z:.3f}/2)*2:(iw-ow)*{fx:.3f}:(ih-oh)*{fy:.3f}"
                f",scale={W}:{H}:flags=lanczos"
            )
            rep.punch_in += 1
        chain += f",setsar=1[v{i}]"
        filt.append(chain)
        if audio:
            filt.append(f"[0:a]atrim=start={aa:.4f}:end={ab:.4f},asetpts=PTS-STARTPTS[a{i}]")
        rep.detail.append({
            "src": [round(a, 3), round(b, 3)], "fade": round(f_in, 4), "jcut": round(j_in, 3), "zoom": z,
        })

    if n == 1:
        vout, aout = "[v0]", "[a0]"
    else:
        prev_v, prev_a = "[v0]", "[a0]"
        acc = 0.0  # 편집본에서 지금까지 구간들의 '소리 기준' 길이 합 = 다음 구간 시작 시각
        for k in range(1, n):
            acc += segs[k - 1][1] - segs[k - 1][0]
            f, j = fades[k], js[k]
            if f > 0:
                offset = acc + j - f / 2
                filt.append(f"{prev_v}[v{k}]xfade=transition=fade:duration={f:.4f}:offset={offset:.4f}[x{k}]")
                if audio:
                    filt.append(f"{prev_a}[a{k}]acrossfade=d={f:.4f}:c1=tri:c2=tri[y{k}]")
            else:
                filt.append(f"{prev_v}[v{k}]concat=n=2:v=1:a=0[x{k}]")
                if audio:
                    filt.append(f"{prev_a}[a{k}]concat=n=2:v=0:a=1[y{k}]")
            prev_v, prev_a = f"[x{k}]", f"[y{k}]"
        vout, aout = prev_v, prev_a

    args = ["ffmpeg", "-y", "-i", str(video), "-filter_complex", ";".join(filt), "-map", vout]
    if audio:
        args += ["-map", aout, "-c:a", "aac", "-b:a", out_cfg.audio_bitrate]
    args += [
        *encode_args(out_cfg, out_cfg.inter_crf, out_cfg.inter_preset),
        "-pix_fmt", "yuv420p", "-r", str(fps), "-movflags", "+faststart", str(out_path),
    ]
    logger.info(
        "전문가 컷: %d구간 · 컷 %d곳 (크로스페이드 %d · J컷 %d · 펀치인 %d · 하드 %d)",
        n, rep.cuts, rep.xfade, rep.jcut, rep.punch_in, rep.hard,
    )
    run(args, show_progress=True)
    return out_path, EditMap(segs, 0.0), rep
