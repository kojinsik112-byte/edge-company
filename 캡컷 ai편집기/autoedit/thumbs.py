"""썸네일 3안 — Pillow + Pretendard 로 그리는 유튜브 썸네일(1280×720).

기존 thumbnail.py(ffmpeg 자막 필터로 글자 얹기)와 달리 레이아웃을 '디자인'한다.
  A안 — 좌하단 큰 제목 + 그라데이션 (가장 무난, 뉴스·브이로그)
  B안 — 중앙 박스 제목 (강한 문구, 숏츠 커버)
  C안 — 상단 제목 + 포인트 밑줄 (깔끔, 정보형)
세 안 모두 브랜드 칩(엣지컴퍼니)과 포인트색(오렌지)을 쓴다. 과장 문구는 호출하는 쪽이 넣지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .config import OutputConfig
from .ffmpeg import run
from .utils import logger

W, H = 1280, 720
NAVY = (19, 37, 74)
ORANGE = (255, 164, 59)
WHITE = (255, 255, 255)


@dataclass
class ThumbSpec:
    at: float                     # 프레임 시각(초, 해당 영상 기준)
    title: str                    # 큰 문구 ("\n"으로 줄바꿈)
    accent: Optional[str] = None  # 포인트색으로 칠할 단어
    layout: str = "A"             # A / B / C
    focus_y: float = 0.5          # 세로 영상을 16:9로 자를 때 기준점 (0=위, 1=아래)
    sub: Optional[str] = None     # 작은 보조 문구


def _font(fonts_dir: Path, size: int, bold: bool = True):
    from PIL import ImageFont

    cands = ["Pretendard-Bold.otf", "Pretendard-ExtraBold.otf"] if bold else ["Pretendard-Regular.otf", "Pretendard-Medium.otf"]
    for n in cands:
        p = fonts_dir / n
        if p.exists():
            return ImageFont.truetype(str(p), size)
    for p in (Path("C:/Windows/Fonts/malgunbd.ttf"), Path("C:/Windows/Fonts/malgun.ttf")):
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def grab_frame(video: Path, at: float, out_png: Path, *, vf: str = "") -> Path:
    run(["ffmpeg", "-y", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", *(["-vf", vf] if vf else []), str(out_png)])
    return out_png


def _cover(img, focus_y: float):
    """어떤 비율이든 1280×720 으로 꽉 채워 자른다. 세로 영상은 focus_y 지점을 중심으로."""
    from PIL import Image

    sw, sh = img.size
    scale = max(W / sw, H / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    x0 = (nw - W) // 2
    y0 = int(round((nh - H) * min(max(focus_y, 0.0), 1.0)))
    return img.crop((x0, y0, x0 + W, y0 + H))


def _draw_text_block(draw, lines: Sequence[str], font, x: int, y: int, *, accent: Optional[str], align: str = "left",
                     stroke: int = 6, line_gap: float = 1.12) -> Tuple[int, int]:
    """여러 줄 제목. 포인트 단어는 오렌지. (x, y)는 왼쪽 위(align=left) 또는 가운데(align=center)."""
    total_h = 0
    widths = []
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font, stroke_width=stroke)
        widths.append(bb[2] - bb[0])
        total_h += int((bb[3] - bb[1]) * line_gap)
    cy = y
    for ln, wdt in zip(lines, widths):
        cx = x - wdt // 2 if align == "center" else x
        # 포인트 단어만 색을 바꾸기 위해 토큰 단위로 그린다
        pos = cx
        for tok in ln.split(" "):
            color = ORANGE if (accent and accent in tok) else WHITE
            draw.text((pos, cy), tok, font=font, fill=color, stroke_width=stroke, stroke_fill=NAVY)
            pos += draw.textlength(tok + " ", font=font)
        bb = draw.textbbox((0, 0), ln, font=font, stroke_width=stroke)
        cy += int((bb[3] - bb[1]) * line_gap)
    return max(widths), total_h


def _brand_chip(draw, font, text: str = "엣지컴퍼니", x: int = 44, y: int = 40):
    pad_x, pad_y = 22, 10
    bb = draw.textbbox((0, 0), text, font=font)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    draw.rounded_rectangle((x, y, x + w + pad_x * 2, y + h + pad_y * 2 + 6), radius=14, fill=NAVY)
    draw.text((x + pad_x, y + pad_y - 2), text, font=font, fill=WHITE)


def render_thumbnail(frame_png: Path, spec: ThumbSpec, out_png: Path, fonts_dir: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFilter

    base = _cover(Image.open(frame_png).convert("RGB"), spec.focus_y)
    # 살짝 선명하게 + 채도 (폰 영상 특유의 밋밋함 보정)
    base = base.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=3))
    img = base.convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    lines = spec.title.split("\n")
    chip_font = _font(fonts_dir, 30)
    sub_font = _font(fonts_dir, 34, bold=False)

    if spec.layout == "B":
        # 중앙 네이비 박스 + 큰 글자
        font = _font(fonts_dir, 104)
        draw = ImageDraw.Draw(overlay)
        bw = max(draw.textlength(ln, font=font) for ln in lines) + 120
        bh = len(lines) * 118 + 50
        bx, by = (W - bw) // 2, (H - bh) // 2
        od.rounded_rectangle((bx, by, bx + bw, by + bh), radius=26, fill=NAVY + (225,))
        img = Image.alpha_composite(img, overlay)
        draw = ImageDraw.Draw(img)
        _draw_text_block(draw, lines, font, W // 2, by + 28, accent=spec.accent, align="center", stroke=0)
        _brand_chip(draw, chip_font)
    elif spec.layout == "C":
        # 상단 제목 + 포인트 밑줄, 아래쪽은 그대로
        grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for i in range(260):
            a = int(170 * (1 - i / 260))
            gd.line([(0, i), (W, i)], fill=(10, 16, 32, a))
        img = Image.alpha_composite(img, grad)
        draw = ImageDraw.Draw(img)
        font = _font(fonts_dir, 92)
        wdt, hgt = _draw_text_block(draw, lines, font, 56, 108, accent=spec.accent, stroke=5)
        draw.rounded_rectangle((56, 108 + hgt + 14, 56 + min(wdt, 520), 108 + hgt + 28), radius=7, fill=ORANGE)
        _brand_chip(draw, chip_font, y=36)
        if spec.sub:
            draw.text((58, 108 + hgt + 48), spec.sub, font=sub_font, fill=WHITE, stroke_width=3, stroke_fill=NAVY)
    else:
        # A: 좌하단 그라데이션 + 큰 제목
        grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for i in range(H // 2):
            a = int(200 * (i / (H / 2)) ** 1.4)
            gd.line([(0, H // 2 + i), (W, H // 2 + i)], fill=(10, 16, 32, a))
        img = Image.alpha_composite(img, grad)
        draw = ImageDraw.Draw(img)
        font = _font(fonts_dir, 108)
        total_h = sum(int((draw.textbbox((0, 0), ln, font=font, stroke_width=6)[3]) * 1.12) for ln in lines)
        y = H - 64 - total_h - (46 if spec.sub else 0)
        _draw_text_block(draw, lines, font, 56, y, accent=spec.accent, stroke=6)
        if spec.sub:
            draw.text((60, H - 64 - 40), spec.sub, font=sub_font, fill=(235, 235, 235))
        _brand_chip(draw, chip_font)

    img.convert("RGB").save(out_png, quality=95)
    return out_png


def make_thumbnails(video: Path, specs: Sequence[ThumbSpec], out_dir: Path, work_dir: Path, fonts_dir: Path,
                    stem: str, *, vf: str = "") -> List[Path]:
    """썸네일 N안을 만든다 (파일명: <stem>_썸네일_A.png …)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    outs: List[Path] = []
    for i, sp in enumerate(specs):
        frame = grab_frame(video, sp.at, work_dir / f"thumb_src_{i}.png", vf=vf)
        out = out_dir / f"{stem}_썸네일_{sp.layout}{'' if sp.layout not in [s.layout for s in specs[:i]] else i + 1}.png"
        render_thumbnail(frame, sp, out, fonts_dir)
        logger.info("썸네일 %s안: %.1f초 프레임 + '%s'", sp.layout, sp.at, sp.title.replace(chr(10), " / "))
        outs.append(out)
    return outs
