"""자유 글자 — 사람이 원하는 자리에 직접 넣는 큰 글자·라벨 (엣지 스튜디오 2.4).

자막·인포카드와 **같은 ASS 문서**에 끼워 libass 가 한 번에 그린다 → 편집실 미리보기와 완성본이 똑같다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .styles import _esc, _t, ass_color, font_available


@dataclass(frozen=True)
class TextPreset:
    label: str
    font: str
    color: str = "#FFFFFF"
    line: str = "#000000"        # 테두리 색
    bord: float = 0.10           # 테두리 굵기 (글자 크기 대비)
    box: Optional[str] = None    # 글자 뒤 판 색
    box_alpha: int = 0x00
    shadow: float = 0.0
    blur: float = 0.0
    bold: bool = False
    size: float = 1.0
    glow: Optional[str] = None


PRESETS: Dict[str, TextPreset] = {
    "impact": TextPreset("크게 강조", "Black Han Sans", "#FFE14D", "#111111", 0.12, shadow=0.05, size=1.35),
    "white": TextPreset("흰 굵은 글자", "Black Han Sans", "#FFFFFF", "#111111", 0.12, shadow=0.04, size=1.2),
    "shout": TextPreset("외침", "Black Han Sans", "#FFFFFF", "#D3121E", 0.15, shadow=0.06, size=1.45),
    "cobalt": TextPreset("파란 판", "Pretendard", "#FFFFFF", bord=0.32, box="#0B57C9", bold=True),
    "label": TextPreset("흰 판", "Pretendard", "#15181E", bord=0.32, box="#FFFFFF", bold=True),
    "black": TextPreset("검은 판", "Pretendard", "#FFFFFF", bord=0.32, box="#101418", box_alpha=0x30, bold=True),
    "sale": TextPreset("빨간 판", "Black Han Sans", "#FFFFFF", bord=0.28, box="#D3121E", size=1.15),
    "marker": TextPreset("형광펜", "Do Hyeon", "#111111", bord=0.16, box="#FFE14D", size=1.1),
    "neon": TextPreset("네온", "Do Hyeon", "#FFFFFF", "#13E0FF", 0.05, glow="#13C8FF", size=1.15),
    "cute": TextPreset("동글동글", "Jua", "#FFFFFF", "#E64980", 0.16, size=1.15),
    "serif": TextPreset("감성 명조", "Gowun Batang", "#FFF6E3", "#2A2018", 0.04, shadow=0.05, blur=0.03, bold=True),
    "thin": TextPreset("얇은 글자", "Pretendard", "#FFFFFF", "#000000", 0.03, shadow=0.03, size=0.85),
}
FONTS = {"Black Han Sans": "검은고딕", "Do Hyeon": "도현", "Jua": "주아", "Pretendard": "프리텐다드", "Gowun Batang": "고운바탕"}
FX = {"pop": "톡 튀어나오기", "slam": "크게 내려찍기", "fade": "부드럽게", "up": "아래에서 올라오기", "left": "왼쪽에서 밀려오기",
      "type": "한 글자씩", "shake": "부르르 떨기", "beat": "두근두근", "none": "바로"}


def public() -> Dict:
    return {"presets": [{"key": k, "label": p.label, "color": p.color, "line": p.line, "box": p.box, "font": p.font, "size": p.size} for k, p in PRESETS.items()],
            "fonts": FONTS, "fx": FX}


def text_ass(items: Sequence[Dict], w: int, h: int) -> Tuple[List[str], List[str]]:
    """글자 항목 → (Style 줄, Dialogue 줄)."""
    styles: List[str] = []
    events: List[str] = []
    base = w * 0.075 if h > w else h * 0.085
    for n, it in enumerate(i for i in items if i["kind"] == "text"):
        p = PRESETS.get(it["preset"], PRESETS["impact"])
        if it.get("font") in FONTS:
            p = replace(p, font=it["font"], bold=it["font"] in ("Pretendard", "Gowun Batang"))
        c = it.get("color") or ""
        if len(c) == 7 and c[0] == "#" and all(x in "0123456789abcdefABCDEF" for x in c[1:]):
            p = replace(p, color=c)
        font = p.font if font_available(p.font) else "Malgun Gothic"
        fs = max(8, base * p.size * it["size"] / 100)
        bord = fs * p.bord
        if p.box:
            line, back, bs = ass_color(p.box, 0xFF), ass_color(p.box, p.box_alpha), 4
        else:
            line, back, bs = ass_color(p.line), ass_color("#000000", 0x60), 1
        sx, sy = int(it["sx"]), int(it["sy"])
        name = f"Txt{n}"
        fmt = "Style: {n},{f},{fs:.0f},{c},{c},{l},{b},{bold},0,0,0,{sx},{sy},0,{ang:.1f},{bs},{o:.1f},{sh:.1f},5,0,0,0,1"
        styles.append(fmt.format(n=name, f=font, fs=fs, c=ass_color(p.color), l=line, b=back, bold=-1 if p.bold else 0,
                                 sx=sx, sy=sy, ang=-it["rot"], bs=bs, o=bord, sh=fs * p.shadow))
        x, y = w * it["x"] / 100, h * (1 - it["y"] / 100)
        a, b = it["at"], it["at"] + it["dur"]
        ms = int(it["dur"] * 1000)
        rows = [_esc(r) for r in it["text"].split("\n")]
        body = "\\N".join(r if r.strip() else " " for r in rows)
        pos = f"\\pos({x:.0f},{y:.0f})"
        fx, tag = it["fx"], ""

        def sc(k: float) -> str:
            return f"\\fscx{sx * k:.0f}\\fscy{sy * k:.0f}"

        if fx == "pop":
            tag = f"{sc(0.6)}\\t(0,110,{sc(1.12)})\\t(110,190,{sc(1)})\\fad(50,120)"
        elif fx == "slam":
            tag = f"{sc(2.4)}\\alpha&HA0&\\t(0,130,0.6,{sc(0.94)}\\alpha&H00&)\\t(130,210,{sc(1)})\\fad(0,120)"
        elif fx == "fade":
            tag = "\\fad(260,220)"
        elif fx == "up":
            pos, tag = f"\\move({x:.0f},{y + h * 0.05:.0f},{x:.0f},{y:.0f},0,220)", "\\fad(160,140)"
        elif fx == "left":
            pos, tag = f"\\move({x - w * 0.22:.0f},{y:.0f},{x:.0f},{y:.0f},0,220)", "\\fad(120,140)"
        elif fx == "shake":
            ang = -it["rot"]
            tag = "".join(f"\\t({k * 45},{k * 45 + 45},\\frz{ang + (3.2 if k % 2 == 0 else -3.2) * (1 - k / 12):.1f})" for k in range(12)) \
                + f"\\t(540,600,\\frz{ang:.1f})\\fad(40,120)"
        elif fx == "beat":
            tag = "".join(f"\\t({k},{k + 90},{sc(1.12)})\\t({k + 90},{k + 400},{sc(1)})" for k in range(0, min(ms, 15000), 500)) + "\\fad(60,120)"
        blur = f"\\blur{max(1.0, fs * p.blur):.1f}" if p.blur else ""
        if p.glow:
            styles.append(fmt.format(n=name + "g", f=font, fs=fs, c=ass_color(p.glow, 0xFF), l=ass_color(p.glow, 0x30), b=ass_color(p.glow, 0xFF),
                                     bold=-1 if p.bold else 0, sx=sx, sy=sy, ang=-it["rot"], bs=1, o=fs * 0.16, sh=0))
            events.append(f"Dialogue: 5,{_t(a)},{_t(b)},{name}g,,0,0,0,,{{{pos}{tag}\\blur{fs / 9:.1f}}}{body}")
        if fx == "type":
            # 자리는 처음부터 고정, 글자만 차례로 보이게 (\alpha) — 60ms 에 한 글자, 길면 전체 길이의 절반 안에
            step = max(15, min(60, int(ms * 0.5 / max(1, sum(len(r) for r in rows)))))
            k, out = 0, []
            for r in rows:
                seg = ""
                for ch in r:
                    seg += f"{{\\alpha&HFF&\\t({k * step},{k * step + 1},\\alpha&H00&)}}{ch}"
                    k += 1
                out.append(seg or " ")
            body, tag = "\\N".join(out), "\\fad(0,120)"
        events.append(f"Dialogue: 6,{_t(a)},{_t(b)},{name},,0,0,0,,{{{pos}{tag}{blur}}}{body}")
    return styles, events
