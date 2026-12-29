"""전체 자동 편집 파이프라인 오케스트레이션.

원본 영상 1개 →
  1) 무음 컷
  2) 자막 생성 + 추임새 제거
  3) 자막 굽기 / 숏츠 생성
  4) 인트로/아웃트로/BGM
→ 완성 영상 + 숏츠 + (수정 가능한) 자막 파일.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

from .audio import enhance_audio
from .branding import apply_branding
from .config import Config
from .fillers import find_filler_ranges, remap_captions
from .ffmpeg import has_audio, ensure_ffmpeg, probe_dimensions, probe_duration, probe_fps
from .metadata import write_metadata
from .silence import cut_silence, render_cut
from .subtitles import burn_subtitles
from .thumbnail import make_thumbnail
from .transcribe import (
    Caption,
    WhisperUnavailable,
    captions_to_json,
    parse_srt,
    transcribe,
    write_srt,
)
from .shorts import make_shorts
from .utils import (
    Segment,
    fmt_duration,
    invert_intervals,
    logger,
    merge_intervals,
)


def _match_orientation(config: Config, video: Path) -> None:
    """세로로 찍은 영상이면 출력 규격(인트로/아웃트로 맞춤 등)도 세로로 바꾼다."""
    dims = probe_dimensions(video)
    out = config.output
    if dims and dims[1] > dims[0] and out.width > out.height:
        out.width, out.height = out.height, out.width
        logger.info("세로 영상 → 출력도 세로 %dx%d", out.width, out.height)
    # 원본 fps 유지 (60fps로 찍은 영상을 30fps로 깎지 않도록)
    fps = probe_fps(video)
    if fps:
        out.fps = fps


@dataclass
class PipelineResult:
    final_video: Optional[Path] = None
    srt: Optional[Path] = None
    clean_video: Optional[Path] = None
    thumbnail: Optional[Path] = None
    metadata_file: Optional[Path] = None
    shorts: List[Path] = field(default_factory=list)
    steps: List[str] = field(default_factory=list)
    captions_json: Optional[Path] = None
    title: Optional[str] = None
    cut: Optional[dict] = None   # {"source", "keep", "total"} 컷 타임라인
    captions: Optional[List[Caption]] = None
    keywords: Set[str] = field(default_factory=set)
    audio: dict = field(default_factory=dict)   # 사운드 리포트 {sfx, bgm, master, jumps}
    thumbnails: List[Path] = field(default_factory=list)  # 썸네일 3안 (A/B/C)
    shorts_info: List[dict] = field(default_factory=list)  # 숏츠별 구간·훅·이유
    meta: dict = field(default_factory=dict)    # 제목 5안·설명·태그·챕터
    broll: List[dict] = field(default_factory=list)  # 깔린 B롤 cue 목록
    privacy: dict = field(default_factory=dict)
    bleep: dict = field(default_factory=dict)        # 비속어 삐 {count, mode, hits}
    translations: dict = field(default_factory=dict) # 번역 자막 {lang: srt 경로, engine}      # 가리기 결과 {faces, plates, found_faces, found_plates, main_kept, note}
    cards: List[dict] = field(default_factory=list)  # 얹은 인포카드·챕터 카드


def _remove_fillers(
    video: Path, captions: List[Caption], work_dir: Path, config: Config
) -> tuple[Path, List[Caption]]:
    """추임새 구간을 영상에서 잘라내고 자막 시간을 다시 맞춘다."""
    ranges = find_filler_ranges(captions)
    if not ranges:
        logger.info("추임새: 제거할 구간 없음")
        return video, captions

    total = probe_duration(video)
    keep = invert_intervals(ranges, total)
    keep_segments = [Segment(s, e) for s, e in keep if e - s > 0.05]
    if not keep_segments:
        return video, captions

    removed = sum(e - s for s, e in ranges)
    logger.info("추임새 %d곳 제거 (%.1f초)", len(ranges), removed)
    out = work_dir / "defiller.mp4"
    render_cut(video, keep_segments, out, config.output)
    new_caps = remap_captions(captions, ranges)
    return out, new_caps


def _speech_only_cut(
    video: Path,
    captions: List[Caption],
    work_dir: Path,
    config: Config,
    extra_drop: Optional[set] = None,
) -> tuple[Path, List[Caption]]:
    """말하는 구간만 남기는 전문가 컷 (Phase 2).

    제거 대상: ① 말 안 하는 구간(준비·응시·무음) ② 단어 사이의 긴 뜸 ③ 추임새("어/아/음")
    ④ 더듬("그 그러니까", "이거 이거") ⑤ 같은 말 반복(재촬영 NG) ⑥ 잡담(맞장구만 있는 문장)
    ⑦ AI가 판단한 비문·잡담(extra_drop). 강도별 적용 범위는 cutpoints.PROFILES.
    컷 지점은 오디오 에너지로 '말 끝 호흡'에 맞춰 보정하고(cutpoints.refine), 컷마다 2프레임
    크로스페이드·J컷·펀치인을 넣어 잇는다(procut.render_cut_pro).
    잘라낸 문장은 버리지 않고 last_dropped 에 (원본 시간·이유) 남겨 편집실에서 회색으로 보이고 복원된다.
    """
    from . import cutpoints as cp
    from .fillers import is_filler
    from .procut import remap_captions as _remap_pro, render_cut_pro
    from .redundancy import find_duplicate_indices

    total = probe_duration(video)
    sil = config.silence
    prof = cp.profile(sil.level)
    # 서버/CLI 가 수치를 직접 바꿨으면(옛 설정 호환) 프로필 위에 덮는다
    if sil.speech_pad != 0.08:
        prof = cp.CutProfile(**{**prof.__dict__, "pad": sil.speech_pad})
    if sil.bridge_gap != cp.PROFILES[prof.key].bridge_gap:
        prof = cp.CutProfile(**{**prof.__dict__, "bridge_gap": sil.bridge_gap})

    # ── 1) 문장 단위 판정: 무엇을 통째로 뺄지 ──
    reasons: Dict[int, str] = {}
    if prof.dup_sentences:
        for i in find_duplicate_indices(captions):
            reasons[i] = "반복"
    for i, c in enumerate(captions):
        if i in reasons:
            continue
        if prof.fillers and is_filler(c.text):
            reasons[i] = "추임새"
        elif prof.backchannel and cp.is_backchannel(c.text):
            reasons[i] = "잡담"
    if extra_drop:
        for i in extra_drop:
            reasons.setdefault(i, "AI 판단")
    kept = [c for i, c in enumerate(captions) if i not in reasons]
    if not kept:
        logger.warning("말하는 구간을 못 찾아 전문가 컷을 건너뜁니다.")
        _speech_only_cut.last_keep = None
        return video, captions

    # ── 2) 단어 단위: 추임새·더듬 단어는 구멍으로 ──
    raw: List[tuple[float, float]] = []
    holes: List[tuple[float, float]] = []
    all_words: List = []
    word_level = False
    n_stutter = 0
    for c in kept:
        if c.words:
            word_level = True
            st = cp.stutter_indices(c.words, prof.stutter)
            n_stutter += len(st)
            for k, w in enumerate(c.words):
                all_words.append(w)
                if (prof.fillers and is_filler(w.text)) or k in st:
                    holes.append((w.start, w.end))
                    continue
                raw.append((w.start, w.end))
        else:
            raw.append((c.start, c.end))

    pad = prof.pad
    padded = [(max(0.0, s - pad), min(total, e + pad)) for s, e in raw]
    merged = merge_intervals(padded, gap=prof.bridge_gap)
    # 추임새·더듬 단어가 이어진 구간 안에 남아 있으면 그 자리만 판다 (아주 짧은 구멍은 무시)
    merged = cp.subtract(merged, [(s + 0.02, e - 0.02) for s, e in holes if e - s > 0.04])
    # 시작 직전·끝(마지막 말 뒤 손 흔들기·인사 같은 '말 없는 동작')은 살린다
    if merged and sil.keep_head > 0:
        first = merged[0][0]
        merged = merge_intervals(merged + [(max(0.0, first - sil.keep_head), first)], gap=0.01)
    if merged and sil.keep_tail > 0:
        last = merged[-1][1]
        merged = merge_intervals(merged + [(last, min(total, last + sil.keep_tail))], gap=0.01)
    merged = [(s, e) for s, e in merged if e - s >= prof.min_keep]
    if not merged:
        _speech_only_cut.last_keep = None
        return video, captions

    # ── 3) 컷 지점 보정: 말 끝 호흡·들숨·+80ms ──
    env = None
    if prof.breath:
        try:
            env = cp.Envelope.from_video(video)
        except Exception as exc:  # noqa: BLE001
            logger.warning("오디오 에너지 분석 실패 — 단어 경계로만 자릅니다: %s", exc)
    ref = cp.refine(merged, env, prof, total)
    segments = ref.keep
    _speech_only_cut.last_keep = [(round(a, 3), round(b, 3)) for a, b in segments]
    audit = cp.audit(segments, env, all_words, total)
    _speech_only_cut.last_audit = audit

    kept_dur = sum(b - a for a, b in segments)
    logger.info(
        "전문가 컷(%s·%s): %d구간 유지 · 문장 %d개 제외(반복/추임새/잡담) · 더듬 %d개 · 호흡 보정 끝 %d/시작 %d · 총 %s",
        prof.label, "단어 단위" if word_level else "문장 단위", len(segments), len(reasons), n_stutter,
        ref.moved_end, ref.moved_start, fmt_duration(kept_dur),
    )
    if audit["breath_clips"] or audit["word_clips"]:
        logger.warning("컷 검증: 숨/소리 중간 %d곳, 단어 여유 부족 %d곳", audit["breath_clips"], audit["word_clips"])

    out = work_dir / "speechcut.mp4"
    _, emap, rep = render_cut_pro(
        video, segments, out, config.output,
        fade_frames=prof.fade_frames, jcut=prof.jcut, jcut_min_gap=prof.jcut_min_gap, punch=prof.punch,
    )
    _speech_only_cut.last_pro = {
        "level": prof.key, "fade_frames": prof.fade_frames, "jcut": prof.jcut, "jcut_min_gap": prof.jcut_min_gap,
        "punch": prof.punch, "xfade": rep.xfade, "jcuts": rep.jcut, "punch_in": rep.punch_in, "hard": rep.hard,
        "stutters": n_stutter, "moved_end": ref.moved_end, "moved_start": ref.moved_start,
        "merged": ref.merged, "notes": ref.notes[:40],
    }
    for note in ref.notes[:12]:
        logger.info("  컷 지점: %s", note)

    # ── 4) 자막을 편집본 시간으로 (추임새·더듬 단어는 글자에서도 뺀다) ──
    from .transcribe import captions_to_list

    clean_kept = []
    for c in kept:
        if c.words:
            ws = [w for k, w in enumerate(c.words)
                  if not (prof.fillers and is_filler(w.text)) and k not in cp.stutter_indices(c.words, prof.stutter)]
            if not ws:
                continue
            clean_kept.append(Caption(c.start, c.end, " ".join(w.text for w in ws), ws,
                                      emph=c.emph, pos=c.pos, align=c.align, sfx=c.sfx, zoom=c.zoom, size=c.size, dy=c.dy))
        else:
            clean_kept.append(c)
    new_caps = _remap_pro(clean_kept, emap)
    dropped = [{**d, "reason": reasons[i]} for i, d in enumerate(captions_to_list(captions)) if i in reasons]
    _speech_only_cut.last_dropped = dropped
    return out, new_caps

def _finish(
    clean: Path,
    captions: Optional[List[Caption]],
    stem: str,
    output_dir: Path,
    work_dir: Path,
    config: Config,
    assets_dir: Path,
    result: PipelineResult,
    keywords: Optional[Set[str]] = None,
    overlays: Optional[List[dict]] = None,
) -> None:
    """가리기 → B롤 → 자막·카드 굽기 → 로고 → 효과음 → 숏츠 → 브랜딩. process/reburn 공통 마무리 단계."""
    # 얼굴·번호판 가리기 — 맨 먼저, clean 자체를 바꾼다 (숏츠도 가린 영상에서 나오도록)
    pv = config.privacy
    if pv.faces or pv.plates:
        from . import privacy as _privacy

        store = Path(pv.store) if pv.store else work_dir
        sc = _privacy.ensure_scan(clean, store, faces=pv.faces, plates=pv.plates)
        sel = dict(skip=pv.skip, keep_main=pv.keep_main, faces=pv.faces, plates=pv.plates)
        result.privacy = _privacy.summary(sc, **sel)
        blurred = _privacy.apply(clean, sc, work_dir / "privacy.mp4", config.output, mode=pv.mode, **sel)
        if blurred:
            clean = blurred
            result.steps.append(f"가리기 얼굴 {result.privacy['faces']}·번호판 {result.privacy['plates']}")
    # 꾸미기(2.4): 인물 보정·조명·색감 / 화면 크기 / 줌·사진·글자·직접 놓은 효과음
    from dataclasses import replace as _with

    from . import compose as _compose
    from . import fx as _fx
    from .beauty import clean_look, is_active

    fxc = config.fx
    look, canvas = clean_look(fxc.look), _compose.clean_canvas(fxc.canvas)
    items = _fx.clean_items(fxc.items)
    items = [i for i in items if i["at"] < probe_duration(clean)]
    sub_cfg = config.subtitle
    if sub_cfg.burn_in and sub_cfg.punch_zoom and captions:
        items = sorted(items + _fx.auto_zooms(captions, sub_cfg.zoom_strength), key=lambda i: i["at"])
    sub_cfg = _with(sub_cfg, punch_zoom=False)      # 줌은 compose 가 한다 (정수 픽셀로 떨리던 ffmpeg 줌 대체)
    if canvas["quality"] == "ultra":
        config.output.crf, config.output.inter_crf = min(config.output.crf, 13), min(config.output.inter_crf, 9)
        config.output.audio_bitrate = "320k"
        if config.output.preset == "medium":
            config.output.preset = "slow"
    look_store = Path(fxc.store) if fxc.store else None
    if is_active(look):
        result.steps.append("인물 보정·색감")
        if config.shorts.enabled:                   # 숏츠도 보정된 화면에서 나오도록 clean 을 먼저 바꾼다
            clean = _compose.apply(clean, work_dir / "look.mp4", config.output, look=look, store=look_store, label="인물 보정")
            look = None
    src_dims = probe_dimensions(clean) or (config.output.width, config.output.height)
    cw, ch = _compose.canvas_size(canvas, *src_dims)
    # 비속어 삐 — 소리는 clean 에서 바로(숏츠도 삐 처리), 자막 글자는 가린 복사본으로 (원문 보존)
    bl = config.bleep
    orig_captions = captions          # 번역 캐시·사람이 고친 번역은 원문 기준이라 원문을 따로 들고 간다
    bleep_hits = []
    if bl.enabled and captions:
        from .bleep import apply_bleep, mask_captions, plan_bleep
        from .bleep import summary as bleep_summary

        hits = plan_bleep(captions, level=bl.level, extra=bl.words, skip=bl.skip)
        result.bleep = bleep_summary(hits, mode=bl.mode, level=bl.level)
        if hits:
            bleep_hits = hits
            captions = mask_captions(captions, hits, level=bl.level, extra=bl.words)
            write_srt(captions, output_dir / f"{stem}.srt", config.subtitle.max_line_chars)   # 한국어 SRT 도 가린 글자로
            beeped = apply_bleep(clean, hits, work_dir / "bleep.mp4", config.output, mode=bl.mode)
            if beeped:
                clean = beeped
            result.steps.append(f"비속어 {len(hits)}곳 " + ("삐" if bl.mode != "mute" else "묵음"))
        else:
            logger.info("비속어 삐: 가릴 말 없음")
    # 숫자 인포카드·챕터 카드 — 자막과 같은 ASS 문서에 끼워 한 번에 굽는다 (숏츠에는 안 얹음)
    ic = config.infocards
    cards_ass = None
    if captions and (ic.numbers or ic.chapters):
        from .infocards import cards_ass_parts, plan_cards

        cards = plan_cards(captions, probe_duration(clean), ic)
        if cards:
            dims = (cw, ch)
            cards_ass = cards_ass_parts(cards, dims[0], dims[1], accent=ic.accent, sub_pos=config.subtitle.pos)
            result.cards = [c.public() for c in cards]
            nn, nc = sum(1 for c in cards if c.kind == "number"), sum(1 for c in cards if c.kind == "chapter")
            logger.info("인포카드 %d개 (숫자 %d · 챕터 %d)", len(cards), nn, nc)
    # 다국어 자막 — 언어별 SRT 저장, 고른 언어 하나는 한글 자막 아래 한 줄 더 (같은 libass 패스)
    tc = config.translate
    trans_ass = None
    if captions and tc.langs:
        from .translate import LANGS, Translations, trans_ass_parts
        from .translate import write_srt as write_trans_srt

        trs = Translations(Path(tc.store) if tc.store else work_dir, config.smart_edit, tc.edits)
        done_langs = []
        for lang in tc.langs:
            if lang not in LANGS:
                continue
            logger.info("번역 자막 %s", LANGS[lang][0])
            trs.ensure([c.text for c in orig_captions], lang)
            lines = trs.lines(orig_captions, lang)
            if bleep_hits:
                from .bleep import mask_text

                lines = [mask_text(l, level=bl.level, extra=bl.words) if l else l for l in lines]
            p = write_trans_srt(captions, lines, output_dir / f"{stem}_자막_{lang}.srt")
            result.translations[lang] = str(p)
            done_langs.append(lang)
            if lang == tc.bilingual:
                dims = (cw, ch)
                sc = config.subtitle
                trans_ass = trans_ass_parts(captions, lines, dims[0], dims[1], lang, style_key=sc.style,
                                            pos=sc.pos, align=sc.align, scale=sc.scale, offset=sc.offset)
        if done_langs:
            result.translations["engine"] = trs.engine.kind
            result.steps.append("번역 자막 " + "·".join(LANGS[l][0] for l in done_langs) + f" ({trs.engine.label.split(' — ')[0]})")
    # 카드 + 이중 자막 = 자막과 같은 ASS 문서
    extra_ass = None
    from .texts import text_ass

    txt_ass = text_ass(items, cw, ch)
    parts = [p for p in (cards_ass, trans_ass, txt_ass) if p and p[1]]
    if parts:
        extra_ass = (sum((list(p[0]) for p in parts), []), sum((list(p[1]) for p in parts), []))
    # B롤 컷어웨이 (자막보다 먼저 — 자막이 B롤 위에 얹히도록). 숏츠는 B롤 없는 clean 에서 만든다.
    main = clean
    if config.broll.enabled and captions:
        from .broll import apply_broll, plan_broll

        cues = plan_broll(captions, config.broll, probe_duration(clean))
        if cues:
            main = apply_broll(clean, cues, work_dir / "broll.mp4", config.output)
            result.steps.append(f"B롤 {len(cues)}개")
            result.broll = [c.public() for c in cues]
    done = _compose.apply(main, work_dir / "compose.mp4", config.output, look=look, items=items, canvas=canvas, store=look_store)
    if done != main:
        main = done
        n_img, n_zoom = len(_fx.of_kind(items, "image")), len(_fx.of_kind(items, "zoom"))
        result.steps.append(f"화면 {cw}×{ch}" + (f" · 줌 {n_zoom}" if n_zoom else "") + (f" · 사진 {n_img}" if n_img else ""))
    if txt_ass[1]:
        result.steps.append(f"글자 {len(_fx.of_kind(items, 'text'))}개")
    clean_for_subs = main
    if config.subtitle.burn_in and captions:
        logger.info("자막 번인(굽기)")
        burned = work_dir / "subbed.mp4"
        burn_subtitles(
            clean_for_subs,
            captions,
            burned,
            sub_cfg,
            config.output,
            work_dir,
            width=config.output.width,
            height=config.output.height,
            keywords=keywords,
            extra_ass=extra_ass,
        )
        main = burned
        result.steps.append("자막 번인" + (f" + 카드 {len(result.cards)}개" if cards_ass else "") + (" + 이중 자막" if trans_ass else ""))
    elif extra_ass:
        from .infocards import cards_ass_document
        from .subtitles import burn_ass_document

        logger.info("자막 번인 없이 카드만 굽기")
        dims = probe_dimensions(clean_for_subs) or (config.output.width, config.output.height)
        doc = cards_ass_document([], dims[0], dims[1])  # 머리글
        doc = doc.split("[Events]")[0] + "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        from .infocards import merge_ass
        doc = merge_ass(doc, extra_ass[0], extra_ass[1])
        main = burn_ass_document(clean_for_subs, doc, work_dir / "cards.mp4", config.output, work_dir)
        result.steps.append((f"카드 {len(result.cards)}개" if cards_ass else "") + (" 이중 자막" if trans_ass else ""))

    # 효과음 (자막마다 고른 소리 / 강조 단어 자동)
    # 로고·스티커 (+ 회사 로고 워터마크: 처음부터 끝까지)
    from .overlays import apply_overlays, sfx_cues, valid

    wm = config.watermark
    if wm.enabled and wm.path and Path(wm.path).exists():
        overlays = list(overlays or []) + [{
            "path": wm.path, "start": 0.0, "dur": 100000.0, "pos": wm.pos, "size": wm.size,
            "anim": "none", "sfx": None, "opacity": wm.opacity, "watermark": True,
        }]
    overlays = valid(overlays)
    if overlays:
        with_ov = apply_overlays(main, overlays, work_dir / "overlay.mp4", config.output)
        if with_ov != main:
            main = with_ov
            result.steps.append(f"로고 {len(overlays)}개")

    placed = _fx.cues_of(items)
    if captions or overlays or placed:
        from .sound import add_items, mix_sfx, plan_sfx

        cues = add_items(plan_sfx(captions or [], auto=config.subtitle.auto_sfx, extra=sfx_cues(overlays)), placed)
        if cues:
            logger.info("효과음 %d개 배치 (%s)", len(cues),
                        ", ".join(f"{c.at:.1f}s {c.name}·{c.why}" for c in cues[:8]) + (" …" if len(cues) > 8 else ""))
            with_sfx, info = mix_sfx(
                main, cues, work_dir / "sfx.mp4", config.output, assets_dir,
                level_db=config.subtitle.sfx_gain_db,
            )
            result.audio["sfx"] = info
            if with_sfx != main:
                main = with_sfx
                result.steps.append(f"효과음 {len(cues)}개")
        else:
            logger.info("효과음: 넣을 자리 없음")

    # 숏츠 — 항상 '자막 안 구운' clean 영상에서 생성 (이중 자막 방지)
    if config.shorts.enabled:
        logger.info("[3/4] 숏츠 자동 생성")
        result.shorts = make_shorts(
            clean,
            output_dir / "shorts",
            work_dir,
            captions,
            config.shorts,
            config.output,
            sub_cfg,
            stem,
            keywords,
            overlays,
            items=items,
            report=result.shorts_info,
        )
        if result.shorts:
            result.steps.append(f"숏츠 {len(result.shorts)}개")
    else:
        logger.info("[3/4] 숏츠 건너뜀 (비활성화)")

    # 오프닝·엔딩 카드 → 브랜딩의 인트로/아웃트로 자리에 끼운다
    branding = config.branding
    cc = config.cards
    if cc.opening or cc.ending:
        from dataclasses import replace

        from .cards import CardInfo, make_card_video

        W, H = probe_dimensions(main) or (config.output.width, config.output.height)
        info = CardInfo(
            title=cc.title or (result.title or ""), subtitle=cc.subtitle, company=cc.company,
            phone=cc.phone, site=cc.site, message=cc.message, logo=cc.logo, qr=cc.qr, theme=cc.theme,
        )
        intro = make_card_video("opening", info, main, W, H, config.output.fps, cc.duration, work_dir) if cc.opening else None
        outro = make_card_video("ending", info, main, W, H, config.output.fps, cc.duration + 0.5, work_dir) if cc.ending else None
        branding = replace(
            branding, enabled=True,
            intro=str(intro) if intro else branding.intro,
            outro=str(outro) if outro else branding.outro,
        )
        result.steps.append("오프닝·엔딩 카드")

    # 배경음악 — 말하는 구간에 맞춰 더킹 (sound.py). 브랜딩 단계의 구형 BGM 믹스는 쓰지 않는다.
    if branding.enabled and branding.bgm and Path(branding.bgm).exists():
        from dataclasses import replace as _rep

        from .sound import mix_bgm

        with_bgm, info = mix_bgm(
            main, captions or [], Path(branding.bgm), work_dir / "bgm.mp4", work_dir, config.output,
            level_db=branding.bgm_gain_db,
        )
        result.audio["bgm"] = info
        main = with_bgm
        branding = _rep(branding, bgm=None)
        result.steps.append("배경음악 더킹")

    # 브랜딩
    final_out = output_dir / f"{stem}_edited.mp4"
    if branding.enabled:
        logger.info("[4/4] 인트로/아웃트로/BGM")
        # 인트로/아웃트로를 붙일 때 본편 해상도 그대로 (2560x1440 영상을 1920x1080 으로 줄이지 않게)
        from dataclasses import replace as _replace
        from .ffmpeg import probe_dimensions as _dims

        md = _dims(main)
        out_for_brand = _replace(config.output, width=md[0], height=md[1]) if md else config.output
        apply_branding(
            main, final_out, work_dir, branding, out_for_brand, assets_dir
        )
        result.steps.append("브랜딩")
    else:
        logger.info("[4/4] 브랜딩 건너뜀 (비활성화)")
        shutil.copy2(main, final_out)

    # 음량 마감 — 통합 -16 LUFS / -1.5 dBTP (유튜브 기준). 측정값을 리포트에 남긴다.
    if config.audio.master and has_audio(final_out):
        from .sound import level_jumps, master

        try:
            mastered = work_dir / "master.mp4"
            result.audio["master"] = master(final_out, mastered, config.output, lufs=config.audio.master_lufs)
            shutil.move(str(mastered), str(final_out))
            result.audio["jumps"] = level_jumps(final_out)
            result.steps.append(f"음량 {config.audio.master_lufs:g} LUFS")
            logger.info("음량 마감 결과: %s LUFS · %s dBTP · 볼륨 튐 %d건",
                        result.audio["master"]["lufs"], result.audio["master"]["tp"], result.audio["jumps"]["jumps"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("음량 마감 건너뜀: %s", exc)
    result.final_video = final_out


def process(
    input_video: Path,
    output_dir: Path,
    config: Config,
    *,
    assets_dir: Optional[Path] = None,
    keep_temp: bool = False,
    review: bool = False,
) -> PipelineResult:
    """원본 영상 한 개를 받아 완성 영상과 숏츠를 만든다.

    review=True 면 컷 편집 + 자막 분석까지만 하고 멈춘다(자막 오타를 사람이 고친 뒤
    render_final 로 완성본을 만든다).
    """
    ensure_ffmpeg()
    input_video = input_video.resolve()
    if not input_video.exists():
        raise FileNotFoundError(f"입력 영상을 찾을 수 없습니다: {input_video}")

    output_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = (assets_dir or (Path.cwd() / "assets")).resolve()
    stem = input_video.stem
    result = PipelineResult()

    work_dir = Path(tempfile.mkdtemp(prefix="autoedit_"))
    logger.info("작업 폴더: %s", work_dir)
    try:
        dur = probe_duration(input_video)
        _match_orientation(config, input_video)
        logger.info("입력 영상: %s (%s)", input_video.name, fmt_duration(dur))

        # ── 0) HDR 폰 영상 → SDR (한 번만) ─────────────────────────
        # 갤럭시 기본 촬영(HDR10+/HLG)을 그대로 자르면 완성본이 HDR 태그를 단 8비트 영상이 되어 뿌옇게 보인다.
        current = input_video
        from .procut import to_sdr

        sdr = to_sdr(current, work_dir / "sdr.mp4", config.output)
        if sdr:
            current = sdr
            result.steps.append("HDR→SDR")

        # ── 0-1) 오디오 음질 개선 ───────────────────────────────────
        if config.audio.enabled:
            current = enhance_audio(
                current, work_dir / "audio.mp4", config.audio, config.output
            )
            if current != input_video:
                result.steps.append("음질 개선")

        # ── 0-2) 화면 보정 (밝기·색 / 손떨림) ─────────────────────────
        if config.video.color or config.video.stabilize:
            from .enhance import enhance_video

            fixed = enhance_video(
                current, work_dir / "videofix.mp4", work_dir, config.output,
                color=config.video.color, stabilize=config.video.stabilize,
            )
            if fixed != current:
                current = fixed
                result.steps.append("화면 보정" + (" + 손떨림" if config.video.stabilize else ""))

        # ── 1·2) 음성 분석 → 과감한 컷 (말하는 구간만 남김) ─────────
        captions: Optional[List[Caption]] = None
        pre_cut: Optional[Path] = None
        cut_keep = None
        if config.subtitle.enabled:
            logger.info("[1/5] 음성 분석 (말하는 구간·추임새·반복 찾기)")
            try:
                captions = transcribe(
                    current,
                    work_dir,
                    config.subtitle,
                    want_words=config.silence.speech_only,
                )
            except WhisperUnavailable as exc:
                logger.warning("음성 분석 건너뜀: %s", exc)

        if captions and config.silence.enabled and config.silence.speech_only:
            # AI 스마트 편집: 자막 '내용'을 이해해 비문·잡담·의미중복까지 컷 대상 선정
            smart_drop: set = set()
            if config.smart_edit.enabled:
                from .smart_edit import SmartEditUnavailable, analyze

                try:
                    smart_drop = analyze(captions, config.smart_edit)
                    result.steps.append("AI 스마트편집")
                except SmartEditUnavailable as exc:
                    logger.info("AI 스마트 편집 건너뜀(휴리스틱 사용): %s", exc)

            # 말하는 구간만 남기고 무음·준비·응시·추임새·반복·잡담 전부 컷
            logger.info("[2/5] 전문가 컷 (무음·추임새·더듬·반복·잡담 정리, 호흡 지점 보정)")
            pre_cut = current
            _speech_only_cut.last_keep = None
            _speech_only_cut.last_dropped = None
            _speech_only_cut.last_audit = None
            _speech_only_cut.last_pro = None
            current, captions = _speech_only_cut(
                current, captions, work_dir, config, extra_drop=smart_drop
            )
            cut_keep = _speech_only_cut.last_keep if current != pre_cut else None
            result.steps.append("전문가 컷")
        elif config.silence.enabled:
            # ASR가 없을 때(또는 speech_only 끔)는 dB 기반 무음 컷
            logger.info("[2/5] 무음 구간 자동 컷 (dB 방식)")
            current, _segments = cut_silence(
                current, work_dir / "cut.mp4", config.silence, config.output
            )
            if captions and config.subtitle.remove_fillers:
                current, captions = _remove_fillers(
                    current, captions, work_dir, config
                )

        if captions and config.silence.enabled:
            new_dur = probe_duration(current)
            logger.info(
                "✂️ 편집 결과: %s → %s (%.0f%% 단축)",
                fmt_duration(dur),
                fmt_duration(new_dur),
                (1 - new_dur / dur) * 100 if dur else 0,
            )

        # ── AI 오타 교정 + 핵심 단어 ───────────────────────────────
        keywords: Set[str] = set()
        if captions and config.subtitle.ai_typo_fix:
            from .smart_edit import SmartEditUnavailable
            from .typofix import fix_and_pick_keywords

            try:
                captions, keywords, nfix = fix_and_pick_keywords(
                    captions, config.subtitle.vocab, config.smart_edit
                )
                result.steps.append(f"AI 오타교정 {nfix}줄")
            except SmartEditUnavailable as exc:
                logger.info("AI 오타 교정 건너뜀: %s", exc)
        if captions and config.subtitle.auto_emph:
            # 자동 강조: API 키가 있으면 Claude가 문장당 핵심어 1~2개(숫자·가격·제품명=포인트색, 감정=크게, 경고=빨강),
            # 없으면 같은 규칙의 휴리스틱. 편집실에서 단어마다 바꿀 수 있다.
            from .styles import auto_emphasis

            done = False
            if config.smart_edit.enabled:
                from .smart_edit import SmartEditUnavailable

                try:
                    from .bgm import MOODS
                    from .director import GENRES, ai_direct
                    from .sfx import SFX_LIST

                    caps2, _, _ = ai_direct(
                        captions, GENRES["promo"], list(config.subtitle.vocab), config.smart_edit,
                        {k: v[0] for k, v in SFX_LIST.items()}, {k: v[0] for k, v in MOODS.items()},
                    )
                    if len(caps2) == len(captions):
                        for c, c2 in zip(captions, caps2):
                            c.emph = dict(c2.emph or {})
                        done = True
                        result.steps.append("AI 강조")
                except SmartEditUnavailable as exc:
                    logger.info("AI 강조 건너뜀(규칙 사용): %s", exc)
            if not done:
                auto_emphasis(captions, keywords | set(config.subtitle.vocab))
        result.captions = captions
        result.keywords = keywords

        if captions:
            result.captions_json = captions_to_json(
                captions, output_dir / f"{stem}_자막.json"
            )
            (output_dir / f"{stem}_키워드.txt").write_text(
                "\n".join(sorted(keywords)), encoding="utf-8"
            )

        if captions:
            srt_out = output_dir / f"{stem}.srt"
            write_srt(captions, srt_out, config.subtitle.max_line_chars)
            result.srt = srt_out

        # ── 메타데이터 (제목/설명/해시태그/챕터) ────────────────────
        if config.metadata.enabled and captions:
            logger.info("메타데이터 생성 (제목/설명/해시태그/챕터)")
            meta_out = output_dir / f"{stem}_업로드정보.txt"
            _, meta = write_metadata(captions, meta_out, config.metadata)
            result.metadata_file = meta_out
            result.steps.append("메타데이터")
        else:
            meta = None

        # 자막 수정용으로 '깨끗한' 영상을 보관한다.
        clean_out = output_dir / f"{stem}_clean.mp4"
        shutil.copy2(current, clean_out)
        result.clean_video = clean_out

        # 컷 타임라인: 컷 전 영상을 보관해 두면 편집 화면에서 잘린 구간을 '살리기' 할 수 있다
        src_out = output_dir / f"{stem}_source.mp4"
        if cut_keep and pre_cut is not None:
            shutil.copy2(pre_cut, src_out)
            result.cut = {
                "source": str(src_out), "keep": cut_keep, "total": probe_duration(src_out),
                "dropped": getattr(_speech_only_cut, "last_dropped", None) or [],
                "audit": getattr(_speech_only_cut, "last_audit", None),
                "pro": getattr(_speech_only_cut, "last_pro", None),
            }
        else:
            shutil.copy2(current, src_out)
            total = probe_duration(src_out)
            result.cut = {"source": str(src_out), "keep": [(0.0, round(total, 3))], "total": total}

        if review:
            logger.info("자막 검토 대기 — 오타를 고친 뒤 완성본을 만드세요.")
            return result

        # ── 3·4) 자막 굽기(선택) / 숏츠 / 브랜딩 ────────────────────
        _finish(
            current, captions, stem, output_dir, work_dir, config, assets_dir, result,
            keywords,
        )

        # ── 5) 썸네일 ───────────────────────────────────────────────
        if config.thumbnail.enabled:
            logger.info("[5/5] 썸네일 생성")
            title = meta["titles"][0] if meta and meta.get("titles") else None
            thumb_out = output_dir / f"{stem}_썸네일.png"
            try:
                make_thumbnail(
                    clean_out, thumb_out, work_dir, captions,
                    config.thumbnail, dur, title=title,
                )
                result.thumbnail = thumb_out
                result.steps.append("썸네일")
            except Exception as exc:  # noqa: BLE001
                logger.warning("썸네일 생성 건너뜀: %s", exc)

        return result
    finally:
        if keep_temp:
            logger.info("임시 폴더 보존: %s", work_dir)
        else:
            shutil.rmtree(work_dir, ignore_errors=True)


def reburn(
    clean_video: Path,
    srt: Path,
    output_dir: Path,
    config: Config,
    *,
    assets_dir: Optional[Path] = None,
    keep_temp: bool = False,
) -> PipelineResult:
    """수정한 SRT로 자막을 다시 구워 완성 영상·숏츠를 재생성한다.

    오타 수정 워크플로: 먼저 edit으로 만든 `<이름>_clean.mp4` 와 수정한
    `<이름>.srt` 를 받아, 무음컷/음성인식 없이 빠르게 다시 만든다.
    """
    ensure_ffmpeg()
    clean_video = clean_video.resolve()
    if not clean_video.exists():
        raise FileNotFoundError(f"clean 영상을 찾을 수 없습니다: {clean_video}")
    if not Path(srt).exists():
        raise FileNotFoundError(f"자막(SRT) 파일을 찾을 수 없습니다: {srt}")

    output_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = (assets_dir or (Path.cwd() / "assets")).resolve()
    stem = clean_video.stem
    if stem.endswith("_clean"):
        stem = stem[: -len("_clean")]
    result = PipelineResult(clean_video=clean_video)

    work_dir = Path(tempfile.mkdtemp(prefix="autoedit_reburn_"))
    logger.info("작업 폴더: %s", work_dir)
    try:
        captions = parse_srt(Path(srt))
        logger.info("수정된 자막 %d개로 다시 굽기", len(captions))
        result.srt = Path(srt)
        result.steps.append("자막 재반영")
        _finish(
            clean_video, captions, stem, output_dir, work_dir, config, assets_dir, result
        )
        return result
    finally:
        if keep_temp:
            logger.info("임시 폴더 보존: %s", work_dir)
        else:
            shutil.rmtree(work_dir, ignore_errors=True)


def render_final(
    clean_video: Path,
    captions: List[Caption],
    output_dir: Path,
    config: Config,
    *,
    keywords: Optional[Set[str]] = None,
    assets_dir: Optional[Path] = None,
    keep_temp: bool = False,
    overlays: Optional[List[dict]] = None,
) -> PipelineResult:
    """(사람이 검토·수정한) 자막으로 완성 영상·숏츠·썸네일을 만든다."""
    ensure_ffmpeg()
    clean_video = Path(clean_video).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = (assets_dir or (Path.cwd() / "assets")).resolve()
    stem = clean_video.stem
    if stem.endswith("_clean"):
        stem = stem[: -len("_clean")]
    result = PipelineResult(clean_video=clean_video, captions=captions)
    result.keywords = set(keywords or ())
    _match_orientation(config, clean_video)

    work_dir = Path(tempfile.mkdtemp(prefix="autoedit_render_"))
    try:
        # 편집용 자막 파일(_자막.json)은 '편집 화면 시간' 그대로 저장 — 속도 조절 전에!
        # (예전엔 속도 바꾼 시간이 저장돼, 다시 열 때마다 자막이 밀렸음)
        if captions:
            result.captions_json = captions_to_json(captions, output_dir / f"{stem}_자막.json")
        # 속도 조절: 영상·소리 속도를 바꾸고 자막·로고 시간도 같은 비율로 (완성본에만)
        sp = float(getattr(config.output, "speed", 1.0) or 1.0)
        if abs(sp - 1.0) >= 0.01 and captions is not None:
            from .speed import change_speed, scale_captions, scale_overlays

            logger.info("속도 %.2f배 적용", sp)
            clean_video = change_speed(clean_video, sp, work_dir / "speed.mp4", config.output)
            captions = scale_captions(captions, sp)
            overlays = scale_overlays(overlays or [], sp)
            if config.fx.items:
                from .fx import scale_items

                config.fx.items = scale_items(config.fx.items, sp)
            result.steps.append(f"속도 {sp:g}배")
        if captions:
            # SRT 는 완성본(속도 반영) 시간 기준
            result.srt = write_srt(
                captions, output_dir / f"{stem}.srt", config.subtitle.max_line_chars
            )
        _finish(
            clean_video, captions, stem, output_dir, work_dir, config, assets_dir,
            result, keywords, overlays,
        )
        title = None
        if captions and config.metadata.enabled:
            # 사람이 고친 자막 기준으로 제목·설명·해시태그를 다시 만든다 (숏츠 훅 문장을 제목 후보에)
            logger.info("업로드 정보 (제목 5안·설명·태그·챕터)")
            meta_out = output_dir / f"{stem}_업로드정보.txt"
            hooks = [sh.get("hook", "") for sh in result.shorts_info if sh.get("hook")]
            _, meta = write_metadata(captions, meta_out, config.metadata, hooks=hooks, shorts=result.shorts_info)
            result.metadata_file = meta_out
            result.meta = meta
            # 편집실이 프로젝트를 다시 열 때도 제목 5안·숏츠 정보를 보여주도록 JSON 으로도 남긴다
            import json as _json

            (output_dir / f"{stem}_업로드정보.json").write_text(
                _json.dumps({"upload": meta, "shorts_info": result.shorts_info}, ensure_ascii=False, indent=1), encoding="utf-8")
            title = meta["titles"][0] if meta and meta.get("titles") else None
        result.title = title
        if config.thumbnail.enabled:
            logger.info("썸네일 3안 (표정·선명도 기준 프레임 + 훅 문구)")
            try:
                from .styles import fonts_dir
                from .thumbs import make_thumbnails, plan_specs

                specs = plan_specs(
                    clean_video, captions or [], probe_duration(clean_video), title=title,
                    vocab=list(config.subtitle.vocab or []), count=max(1, config.thumbnail.count),
                    chip=config.thumbnail.chip, accent=config.thumbnail.accent,
                )
                result.thumbnails = make_thumbnails(clean_video, specs, output_dir, work_dir, fonts_dir(), stem)
                if result.thumbnails:
                    # 대표 썸네일(_썸네일.png) = A안 — 프로젝트 카드·예전 경로 호환

                    thumb_out = output_dir / f"{stem}_썸네일.png"
                    shutil.copyfile(result.thumbnails[0], thumb_out)
                    result.thumbnail = thumb_out
                    result.steps.append(f"썸네일 {len(result.thumbnails)}안")
            except Exception as exc:  # noqa: BLE001
                logger.warning("썸네일 생성 건너뜀: %s", exc)
        return result
    finally:
        if keep_temp:
            logger.info("임시 폴더 보존: %s", work_dir)
        else:
            shutil.rmtree(work_dir, ignore_errors=True)
