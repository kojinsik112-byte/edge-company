"""ffmpeg 없이 검증 가능한 순수 로직 단위 테스트."""

from autoedit.utils import (
    fmt_timestamp,
    fmt_duration,
    merge_intervals,
    invert_intervals,
)
from autoedit.transcribe import Caption, slice_captions, _wrap, write_srt, parse_srt
from autoedit.shorts import _score_windows, _select_non_overlapping
from autoedit.fillers import is_filler, find_filler_ranges, remap_captions
from autoedit.subtitles import write_ass, _ass_time
from autoedit.config import ShortsConfig, Config


def test_fmt_timestamp():
    assert fmt_timestamp(0) == "00:00:00,000"
    assert fmt_timestamp(3661.5) == "01:01:01,500"
    assert fmt_timestamp(-1) == "00:00:00,000"


def test_fmt_duration():
    assert fmt_duration(45) == "45s"
    assert fmt_duration(83) == "1m 23s"


def test_merge_intervals():
    assert merge_intervals([]) == []
    assert merge_intervals([(0, 1), (1, 2)], gap=0.1) == [(0, 2)]
    assert merge_intervals([(0, 1), (5, 6)]) == [(0, 1), (5, 6)]
    # 겹치는 구간
    assert merge_intervals([(0, 3), (2, 5)]) == [(0, 5)]


def test_invert_intervals():
    # 무음 [2,4] 를 빼면 말소리는 [0,2], [4,10]
    assert invert_intervals([(2, 4)], 10) == [(0, 2), (4, 10)]
    # 무음이 없으면 전체가 말소리
    assert invert_intervals([], 10) == [(0, 10)]
    # 처음과 끝이 무음
    assert invert_intervals([(0, 2), (8, 10)], 10) == [(2, 8)]


def test_slice_captions():
    caps = [Caption(0, 2, "a"), Caption(3, 5, "b"), Caption(6, 8, "c")]
    out = slice_captions(caps, 3, 8)
    # 3~8 구간 → b, c 가 0기준으로 재정렬
    assert [c.text for c in out] == ["b", "c"]
    assert out[0].start == 0.0
    assert out[0].end == 2.0


def test_wrap():
    assert _wrap("짧은글", 10) == "짧은글"
    wrapped = _wrap("가나다라마바사아자차카타", 4)
    assert "\n" in wrapped


def test_shorts_selection_non_overlapping():
    # 0~30, 30~60 두 개의 알찬 구간이 있는 자막
    caps = [Caption(float(i), float(i + 1), "가나다라" * 5) for i in range(0, 60)]
    cfg = ShortsConfig(min_duration=20, max_duration=30, count=2)
    windows = _score_windows(caps, cfg)
    assert windows, "후보 구간이 생성되어야 함"
    chosen = _select_non_overlapping(windows, cfg.count)
    assert len(chosen) <= cfg.count
    # 선택된 구간끼리 겹치지 않아야 함
    for a in range(len(chosen)):
        for b in range(a + 1, len(chosen)):
            x, y = chosen[a], chosen[b]
            assert x.end <= y.start or x.start >= y.end


def test_config_defaults():
    cfg = Config()
    assert cfg.silence.enabled is True
    assert cfg.shorts.width == 1080 and cfg.shorts.height == 1920
    assert cfg.output.width == 1920 and cfg.output.height == 1080


def test_is_filler():
    assert is_filler("어")
    assert is_filler("음...")
    assert is_filler("어어")
    assert is_filler("아 ")
    assert not is_filler("아니요")
    assert not is_filler("그래서")
    assert not is_filler("저는")
    assert not is_filler("")


def test_filler_removal_and_remap():
    caps = [
        Caption(0, 1, "안녕하세요"),
        Caption(1, 1.5, "어"),
        Caption(1.5, 3, "오늘은"),
        Caption(3, 3.4, "음.."),
        Caption(3.4, 5, "강의입니다"),
    ]
    ranges = find_filler_ranges(caps)
    assert len(ranges) == 2
    new = remap_captions(caps, ranges)
    # 추임새 2개는 빠지고 3개만 남는다
    assert [c.text for c in new] == ["안녕하세요", "오늘은", "강의입니다"]
    # 시간이 앞으로 당겨져 연속적이어야 한다 (간격 없음)
    assert new[0].start == 0.0
    assert new[1].start < 1.5  # 추임새 제거로 당겨짐
    assert new[2].end < 5.0


def test_parse_srt_roundtrip(tmp_path):
    caps = [Caption(0, 2, "첫째 줄입니다"), Caption(2.5, 4, "둘째 줄, 쉼표 포함")]
    srt = write_srt(caps, tmp_path / "x.srt")
    back = parse_srt(srt)
    assert len(back) == 2
    assert back[0].text == "첫째 줄입니다"
    assert abs(back[1].start - 2.5) < 0.01


def test_ass_time():
    assert _ass_time(0) == "0:00:00.00"
    assert _ass_time(3661.5) == "1:01:01.50"


def test_write_ass_no_leading_comma(tmp_path):
    caps = [Caption(0, 2, "테스트 자막")]
    ass = write_ass(
        caps,
        tmp_path / "t.ass",
        width=1080,
        height=1920,
        font="Malgun Gothic",
        font_size=64,
        primary_color="&H00FFFFFF",
        outline_color="&H00000000",
        outline=3,
        margin_v=360,
    )
    content = ass.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    dialogue = [ln for ln in content.splitlines() if ln.startswith("Dialogue:")][0]
    # Text는 9번째 필드(0-based 인덱스 8). 콤마가 하나 더 있으면 자막 앞에 ','가 찍힌다.
    text_field = dialogue.split(",", 8)[8]
    assert text_field == "테스트 자막"


def test_metadata_chapters_and_keywords():
    from autoedit.metadata import build_chapters, extract_keywords, suggest_titles

    caps = [
        Caption(0, 3, "오늘은 주식 투자 기초를 배웁니다"),
        Caption(60, 63, "분산 투자가 정말 중요합니다"),
        Caption(140, 143, "마지막으로 투자 원칙을 정리합니다"),
    ]
    chapters = build_chapters(caps, min_gap=40)
    assert chapters[0][0] == 0.0          # 첫 챕터는 0:00
    assert len(chapters) == 3
    kws = extract_keywords(caps, 5)
    assert "투자" in kws and "투자가" not in kws
    kws2 = extract_keywords([Caption(0, 3, "공간을 넓게 쓰고 견적서를 받다가 어디 있는지를 봤어요")], 5)
    assert {"공간", "견적서"} <= set(kws2) and not {"받다", "있는지"} & set(kws2)
    assert "투자" in kws                  # 빈도 높은 키워드
    titles = suggest_titles(kws, 3)
    assert len(titles) == 3 and all(titles)


def test_find_duplicate_takes():
    from autoedit.redundancy import find_duplicate_indices

    caps = [
        Caption(0, 3, "오늘은 주식 투자를 배워봅시다"),
        Caption(3, 6, "오늘은 주식 투자를 배워보겠습니다"),  # 재촬영 NG
        Caption(6, 9, "분산투자가 정말 중요합니다"),
        Caption(30, 33, "전혀 다른 주제 영상 편집 이야기"),
    ]
    drop = find_duplicate_indices(caps)
    assert 0 in drop          # 앞 NG 테이크는 버린다
    assert 1 not in drop      # 마지막 테이크는 유지
    assert 2 not in drop and 3 not in drop  # 서로 다른 문장은 유지


# ── 프리미엄 자막 엔진 / 자막 편집 ──────────────────────────────

from autoedit.styles import (  # noqa: E402
    Layout,
    auto_emphasis,
    build_ass,
    line_breaks_of,
    make_phrases,
    words_for,
)
from autoedit.transcribe import Word, captions_from_json  # noqa: E402


def test_words_keep_timing_when_typo_fixed():
    c = Caption(0, 2, "아그로 실링팬", words=[Word(0, 1, "아그로"), Word(1, 2, "실링팬")])
    c.text = "아크로 실링팬"  # 사람이 오타 수정 (단어 수 같음)
    ws = words_for(c)
    assert [w.text for w in ws] == ["아크로", "실링팬"]
    assert ws[1].start == 1


def test_words_reestimated_when_spacing_changes():
    c = Caption(0, 3, "14 .5cm로 얇다", words=[Word(0, 1, "14"), Word(1, 2, ".5cm로"), Word(2, 3, "얇다")])
    c.text = "14.5cm로 얇다"
    ws = words_for(c)
    assert len(ws) == 2 and ws[0].start == 0 and ws[-1].end == 3


def test_manual_line_break_kept_as_one_screen():
    c = Caption(0, 4, "몸통 두께가 14.5cm로\n아주 얇습니다")
    assert line_breaks_of(c.text) == {2}
    ph = make_phrases([c], max_chars=8)
    assert len(ph) == 1 and ph[0].breaks == {2}


def test_long_sentence_two_lines_per_screen():
    # 한 화면 2줄까지. 넘치면 글자를 줄이지 않고 다음 화면으로 — 빠지거나 겹치는 말 없이 이어진다 (README '한국어 줄바꿈')
    text = "이 제품은 몸통 두께가 아주 얇아서 천장이 낮은 집에도 좋습니다"
    ph = make_phrases([Caption(0, 6, text)], max_chars=12)
    assert len(ph) == 2 and all(len(p.breaks) <= 1 for p in ph)
    assert " ".join(w.text for p in ph for w in p.words) == text
    assert ph[0].end <= ph[1].start and ph[1].end >= 6
    # 두 줄에 들어가는 문장은 한 화면에 끝까지
    assert len(make_phrases([Caption(0, 3, "천장이 낮은 집에도 아주 좋습니다")], max_chars=12)) == 1


def test_auto_emphasis_respects_manual_choice():
    a = Caption(0, 1, "소음 24dB")
    b = Caption(1, 2, "소음 24dB", emph={})  # 사람이 강조를 전부 끔
    auto_emphasis([a, b])
    assert a.emph == {1: "color"} and b.emph == {}


def test_build_ass_emphasis_and_position():
    c = Caption(0, 2, "아주 얇습니다", emph={1: "marker"}, pos="top", align="left")
    ass = build_ass([c], "pop", 1920, 1080, layout=Layout())
    assert r"\an7" in ass            # 왼쪽 위
    assert "Dialogue: 1" in ass and ",Marker," in ass  # 형광펜 레이어


def test_captions_json_roundtrip(tmp_path=None):
    import tempfile
    from pathlib import Path
    from autoedit.transcribe import captions_to_json

    d = Path(tmp_path or tempfile.mkdtemp())
    c = Caption(0, 1, "가 나\n다", words=[Word(0, 0.5, "가", 0.3)], emph={2: "big"}, pos="middle", sfx="chime")
    back = captions_from_json(captions_to_json([c], d / "c.json"))[0]
    assert back.text == "가 나\n다" and back.emph == {2: "big"}
    assert back.pos == "middle" and back.sfx == "chime" and back.words[0].prob == 0.3


def test_sfx_cue_at_first_emphasis():
    from autoedit.sfx import plan_cues

    c = Caption(0, 2, "가 나", words=[Word(0, 1, "가"), Word(1, 2, "나")], emph={1: "big"})
    assert plan_cues([c], auto=True) == [(1, "pop")]


# ── 컷 타임라인 · 속도 · 줌 · 얼굴 따라가기 ───────────────────────

def test_timeline_restore_shifts_later_captions():
    from autoedit import timeline as tl

    old = [(0.0, 10.0), (12.0, 20.0)]          # 10~12초가 잘려 있었음
    new = [(0.0, 20.0)]                        # 살림
    caps = [Caption(1.0, 2.0, "앞"), Caption(11.0, 12.0, "뒤")]  # 편집 시간 (뒤 = 원본 13~14초)
    out = tl.remap_captions(caps, old, new)
    assert out[0].start == 1.0 and abs(out[1].start - 13.0) < 1e-6


def test_timeline_cut_more_drops_caption():
    from autoedit import timeline as tl

    out = tl.remap_captions([Caption(5.0, 6.0, "잘림")], [(0.0, 10.0)], [(0.0, 4.0), (7.0, 10.0)])
    assert out == []


def test_speed_scales_times():
    from autoedit.speed import scale_captions, scale_overlays

    c = scale_captions([Caption(9.0, 18.0, "가", [Word(9.0, 18.0, "가")])], 0.9)[0]
    assert abs(c.start - 10.0) < 1e-6 and abs(c.words[0].end - 20.0) < 1e-6
    assert scale_overlays([{"start": 9, "dur": 9}], 0.9)[0]["start"] == 10.0


def test_zoom_windows_follow_emphasis():
    from autoedit.zoom import zoom_windows

    caps = [Caption(0, 2, "평범한 말"), Caption(3, 5, "가격 3만원", emph={1: "big"}),
            Caption(6, 8, "끔", emph={0: "big"}, zoom=False)]
    w = zoom_windows(caps)
    assert len(w) == 1 and 3.0 <= w[0][0] < 5.0


def test_track_expr_centers_face():
    from autoedit.track import crop_x_expr

    e = crop_x_expr([(0.0, 0.5), (1.0, 0.5)], 1920, 608)
    assert float(e) == 1920 * 0.5 - 304


def test_auto_highlights():
    from autoedit.fx import clean_items
    from autoedit.highlight import LEVELS, plan_highlights

    texts = ["안녕하세요 반갑습니다", "가전부터 천천히 볼게요", "이거 모르면 정말 손해 봅니다", "가격은 120만원부터 시작합니다", "설치비는 무료입니다", "소음은 단 24dB 입니다"]
    caps = [Caption(i * 9.0, i * 9.0 + 4, t) for i, t in enumerate(texts)]
    n = []
    for lv, (gap, _, _) in LEVELS.items():
        ms = plan_highlights(caps, level=lv)
        n.append(len(ms))
        assert all(b["at"] - a["at"] >= gap - 0.01 for a, b in zip(ms, ms[1:]))
        assert all(m["i"] >= 2 for m in ms if m["why"] != "핵심어")          # 인사·'가전부터'(전부 아님)는 안 고른다
        assert len(clean_items([m["item"] for m in ms if m["item"]])) == len([m for m in ms if m["item"]])
    assert n[0] <= n[1] <= n[2] and n[1] >= 4
    words = " ".join(m["word"] for m in plan_highlights(caps, level=2))
    assert "손해" in words and "120만원" in words and "무료" in words
    # 사람이 고른 소리·놓은 줌은 건드리지 않는다
    caps[4].sfx = "pop"
    ms = plan_highlights(caps, level=2, busy=[(36.0, 41.0)])
    assert all(m["item"] is None for m in ms if m["i"] == 4)
    # 화면은 기본으로 움직이지 않고, 켜도 12초에 한 번까지
    assert not [m for m in plan_highlights(caps, level=3) if m["item"] and m["item"]["kind"] == "zoom"]
    z = [m["at"] for m in plan_highlights(caps, level=3, move=True) if m["item"] and m["item"]["kind"] == "zoom"]
    assert z and all(b - a >= 12 for a, b in zip(z, z[1:]))


def test_sfx_files_and_my_folder():
    import tempfile
    from pathlib import Path

    from autoedit import sfx
    from autoedit.sound import sample_file

    built = [k for k in sfx.SFX_LIST if not k.startswith("my_")]
    assert sorted(built) == sorted(k for _, ks in sfx.SFX_GROUPS for k in ks)
    assert all(sample_file(k)[1] for k in built)            # 전부 실제 파일이 있다
    keep = sfx.MY_DIR
    with tempfile.TemporaryDirectory() as d:
        try:
            sfx.MY_DIR = Path(d)
            (Path(d) / "내 소리.mp3").write_bytes(b"x")
            (Path(d) / "메모.txt").write_text("x")
            (key,) = sfx.refresh_my_sfx()
            assert sfx.SFX_LIST[key][0] == "내 소리" and sample_file(key)[0].name == "내 소리.mp3"
            (Path(d) / "내 소리.mp3").unlink()
            assert not sfx.refresh_my_sfx() and key not in sfx.SFX_LIST
        finally:
            sfx.MY_DIR = keep
            sfx.refresh_my_sfx()
