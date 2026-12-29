"""편집 파이프라인 설정.

CLI 기본값 + (선택) YAML 파일로 모든 파라미터를 조정할 수 있다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional

# 음성인식이 자주 틀리는 회사·제품 용어 (Whisper 힌트 + AI 교정 사전)
DEFAULT_VOCAB = [
    "엣지컴퍼니", "아크로", "실링팬", "주관사", "입주박람회", "입주민", "분양",
    "엣지리브커튼", "전동커튼", "블라인드", "스마트스토어", "BLDC", "블루투스",
]


def load_glossary() -> List[str]:
    """assets/glossary_ko.txt (한 줄에 한 단어, # 주석) + 기본 고유명사. 음성인식 힌트·오타 교정·강조에 쓴다."""
    words = list(DEFAULT_VOCAB)
    p = Path(__file__).resolve().parent.parent / "assets" / "glossary_ko.txt"
    try:
        for ln in p.read_text(encoding="utf-8").splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln and ln not in words:
                words.append(ln)
    except OSError:
        pass
    return words

try:
    import yaml  # type: ignore
except Exception:  # PyYAML 미설치 환경에서도 기본값으로 동작
    yaml = None


@dataclass
class SilenceConfig:
    """무음 구간 자동 컷 설정."""

    enabled: bool = True
    level: str = "normal"        # 컷 강도 gentle(가볍게)/normal(보통)/strong(세게) — 수치는 cutpoints.PROFILES
    speech_only: bool = True     # 말하는 구간만 남기고 나머지(준비·응시·무음) 전부 컷 (가장 과감)
    speech_pad: float = 0.08     # 단어 경계 여유(초) = 스펙 +80ms. 프로필 기본값과 다르면 프로필을 덮는다
    bridge_gap: float = 0.35     # 말 사이 이보다 짧은 틈은 유지(초). 프로필 기본값과 다르면 프로필을 덮는다
    noise_db: float = -30.0      # (dB 방식 대비용) 이 값보다 조용하면 무음
    min_silence: float = 0.4     # (dB 방식) 잘라낼 무음 최소 길이(초)
    keep_pad: float = 0.07       # (dB 방식) 말 앞뒤 여유(초)
    min_keep: float = 0.30       # 이보다 짧은 말 토막은 버린다 (초)
    keep_head: float = 1.5       # 첫 말 앞을 이만큼 살림 (초) — 등장·인사 동작
    keep_tail: float = 600.0     # 마지막 말 뒤는 끝까지 살림 (초) — 손 흔들기·끝 인사는 절대 안 자름


@dataclass
class SubtitleConfig:
    """자동 자막(번인) 설정."""

    enabled: bool = True
    model: str = "small"         # whisper 모델 크기 (tiny/base/small/medium/large-v3). base=빠름·괜찮은 정확도
    device: str = "auto"         # "auto"(GPU 라이브러리가 있으면 cuda, 아니면 cpu) / "cpu" / "cuda"
    language: Optional[str] = "ko"
    burn_in: bool = False        # 화면에 자막 글자 표시 (오타 우려로 기본 끔). 켜려면 true
    dynamic: bool = False        # 말하는 단어가 칠해지는 동적(노래방) 자막 (burn_in 켤 때만)
    highlight_color: str = "&H0000FFFF"  # 동적 자막 강조색 (노란색)
    remove_fillers: bool = True  # "어/아/음" 같은 추임새를 영상에서 잘라냄 (글자 표시와 무관)
    font: str = "Malgun Gothic"  # 한국어 Windows 기본 한글 폰트 (맑은 고딕)
    font_size: int = 48          # 자막 글자 크기 (영상 해상도 기준 픽셀)
    primary_color: str = "&H00FFFFFF"   # ASS 색상 (흰색)
    outline_color: str = "&H00000000"   # 검정 외곽선
    outline: int = 3             # 외곽선 두께 (px)
    margin_v: int = 60           # 화면 하단 여백 (px)
    max_line_chars: int = 28     # SRT 파일 줄바꿈 기준 (번인은 자동 줄바꿈)
    style: str = "pop"           # 자막 디자인 (pop/clean/box/variety/neon/edge/cinema, classic=예전 방식)
    vocab: List[str] = field(default_factory=load_glossary)  # 용어집(assets/glossary_ko.txt) + 기본 고유명사
    ai_typo_fix: bool = True     # AI가 문맥으로 음성인식 오타 교정 (API 키 있을 때)
    pos: str = "bottom"          # 자막 기본 위치 bottom/middle/top (자막마다 따로 지정 가능)
    align: str = "center"        # 자막 기본 정렬 left/center/right
    scale: int = 100             # 자막 글자 크기 (%)
    offset: float = 0.0          # 위아래 미세조정 (화면 높이 %, +면 위로)
    sfx_volume: float = 0.5      # 효과음 크기 (0~1) — 구형 합성음 경로
    sfx_gain_db: float = 0.0     # 효과음 레벨 보정(dB). 기준: 피크 -14dBFS, 음성 피크-6dB 아래 (sound.py)
    auto_sfx: bool = False       # 강조 단어(크게/형광펜/빨강)에 효과음 자동
    punch_zoom: bool = False     # 강조 순간 화면 살짝 확대(펀치인) — 기본 끔
    auto_emph: bool = False      # 숫자·핵심어 자동 색칠 — 기본 끔 (직접 고른 강조만)
    anim: str = "auto"           # 단어 애니메이션 auto(프리셋 기본)/pop/bounce/typing/sweep/none
    zoom_strength: float = 1.08  # 확대 정도 (1.05~1.15)


@dataclass
class ShortsConfig:
    """숏츠 자동 생성 설정."""

    enabled: bool = True
    count: int = 3               # 만들 숏츠 개수
    min_duration: float = 15.0   # 숏츠 최소 길이 (초)
    max_duration: float = 45.0   # 숏츠 최대 길이 (초) — 훅·밀도·완결성으로 15~45초 창을 고른다
    width: int = 1080
    height: int = 1920
    burn_subtitles: bool = False  # 숏츠에 자막 글자 표시 (오타 우려로 기본 끔)
    font_size: int = 64          # 세로 영상은 글자를 더 크게 (px)
    margin_v: int = 360          # 세로 영상 자막 하단 여백 (px, 폰 UI 피해 위로)
    hook_text: Optional[str] = None  # 숏츠 상단 훅 문구 (없으면 첫 자막 사용)
    hook_font_size: int = 72     # 훅 문구 글자 크기 (px)
    track: bool = True           # 가로 영상 → 세로로 자를 때 얼굴 따라가기
    frame: str = "auto"          # auto(해상도 보고 결정) / track(얼굴 따라 꽉 채움) / fit(전체+흐린 배경)


@dataclass
class BrandingConfig:
    """인트로/아웃트로/BGM 설정."""

    enabled: bool = True
    intro: Optional[str] = None  # 인트로 영상 경로 (assets/intro.mp4 등)
    outro: Optional[str] = None
    bgm: Optional[str] = None    # 배경음악 경로
    bgm_volume: float = 0.12     # 본 음성 대비 BGM 볼륨 (0~1) — 구형 경로
    bgm_gain_db: float = 0.0     # 더킹 곡선 전체 보정(dB). 말할 때 -18 / 쉴 때 -8 / 인트로·아웃트로 -5 (sound.py)


@dataclass
class OutputConfig:
    """출력/인코딩 설정."""

    width: int = 1920
    height: int = 1080
    fps: int = 30                # 원본 fps 를 못 읽을 때만 사용 (보통은 원본 fps 유지)
    video_codec: str = "libx264"
    crf: int = 16                # 최종 화질 (낮을수록 고화질) — 16 = 원본 수준, 넓은 벽·하늘도 덜 뭉개짐
    preset: str = "medium"       # 최종 인코딩 (medium = 같은 용량에서 더 선명, 조금 더 걸림)
    inter_crf: int = 12          # 중간 파일(컷 편집본 등) 화질 — 여러 번 다시 압축해도 안 깎이게 거의 무손실
    inter_preset: str = "veryfast"
    speed: float = 1.0           # 재생 속도 (0.85~1.2, 말이 빠르면 0.9) — 목소리 높이는 그대로
    audio_bitrate: str = "192k"


@dataclass
class AudioConfig:
    """오디오 음질 개선 설정."""

    enabled: bool = True
    denoise: bool = True         # 잡음 제거 (afftdn)
    loudnorm: bool = True        # 음량 정규화
    target_lufs: float = -14.0   # (구형 경로) 분석 단계 정규화
    master: bool = True          # 완성본 마감: 통합 -16 LUFS / -1.5 dBTP 로 맞추고 측정값 보고
    master_lufs: float = -16.0


@dataclass
class VideoFixConfig:
    """화면 보정 (밝기·색 / 손떨림)."""

    color: bool = True           # 어둡거나 칙칙하면 필요한 만큼만 자동 보정
    stabilize: bool = False      # 손떨림 보정 (가장자리 2% 확대, 시간 더 걸림)


@dataclass
class BrollConfig:
    """B롤 자동 삽입 — 말한 제품·주제 이름에 맞춰 내 사진·영상을 컷어웨이로."""

    enabled: bool = False
    dir: str = ""                # 라이브러리 폴더 (하위 폴더 이름 = 키워드)
    image_dur: float = 3.0       # 사진 한 장 노출(초)
    video_dur: float = 4.0       # 영상 클립 최대(초)
    min_gap: float = 10.0        # B롤 사이 최소 간격(초) — 적게 20 / 보통 10 / 많이 5
    max_per_min: float = 3.0     # 분당 최대 개수
    skip: List[str] = field(default_factory=list)  # 사람이 끈 cue id


@dataclass
class PrivacyConfig:
    """얼굴·번호판 자동 가리기 (privacy.py). 흐림/모자이크만 — AI 로 얼굴을 바꾸거나 만들지 않는다."""

    faces: bool = False
    plates: bool = False
    keep_main: bool = True       # 촬영자(가장 크고 오래 나오는 얼굴)는 가리지 않음
    mode: str = "blur"           # blur(흐림) / pixel(모자이크)
    skip: List[str] = field(default_factory=list)   # 사람이 '안 가림'으로 바꾼 트랙 id
    store: str = ""              # 스캔 결과(_privacy.json)·썸네일 폴더 = 프로젝트 폴더


@dataclass
class InfoCardsConfig:
    """숫자 인포카드 · 챕터 소제목 카드 (infocards.py). 자막과 같은 libass 로 한 번에 굽는다."""

    numbers: bool = True         # 말 속 숫자("24dB", "35만원") 나오는 순간 작은 카드
    chapters: bool = True        # 주제가 바뀌는 지점에 '챕터 02 · 제목' 카드 (60초 이상·챕터 2개 이상일 때)
    min_gap: float = 5.0         # 숫자 카드 사이 최소 간격(초)
    chapter_gap: float = 40.0    # 챕터 최소 간격(초)
    skip: List[str] = field(default_factory=list)   # 사람이 뺀 카드 id
    titles: Dict[str, str] = field(default_factory=dict)  # 챕터 id → 제목 (AI 가 지은 것 / 사람이 고친 것)
    accent: str = "#F28C28"      # 포인트색 (채널 브랜드 키트)


@dataclass
class BleepConfig:
    """비속어 삐 (bleep.py). 욕설 구간의 소리를 삐/묵음으로, 자막 글자는 'ㅅ*' 로. 원문은 보존, 자리별로 되돌릴 수 있다."""

    enabled: bool = False
    level: str = "strong"        # strong(강한 욕만) / all(가벼운 비속어까지)
    mode: str = "beep"           # beep(삐) / mute(묵음)
    words: List[str] = field(default_factory=list)  # 사람이 추가한 단어
    skip: List[str] = field(default_factory=list)   # '그냥 두기'로 바꾼 자리 id


@dataclass
class TranslateConfig:
    """다국어 자막 (translate.py). 언어별 SRT 를 추가자료에, bilingual 언어는 한글 자막 아래 한 줄 더 굽는다."""

    langs: List[str] = field(default_factory=list)  # en/ja/zh/vi/es/id/th
    bilingual: str = ""          # 화면에 같이 굽는 언어 코드 ("" = SRT 만)
    store: str = ""              # 번역 캐시(_translations.json) 폴더 = 프로젝트 폴더
    edits: Dict[str, Dict[str, str]] = field(default_factory=dict)  # 사람이 고친 번역 {lang: {원문해시: 번역}}


@dataclass
class FxConfig:
    """사람이 직접 넣는 것 — 줌·사진·글자·효과음(fx.py), 인물 보정·색감(beauty.py), 화면 크기(compose.py). 프로젝트별 값."""

    items: List[Dict] = field(default_factory=list)   # 편집본 시간 기준
    look: Dict[str, float] = field(default_factory=dict)
    canvas: Dict = field(default_factory=dict)
    store: str = ""              # 얼굴 추적 캐시(_beauty.json) 폴더 = 프로젝트 폴더


@dataclass
class WatermarkConfig:
    """회사 로고 워터마크 — 영상 내내 한쪽 구석에."""

    enabled: bool = False
    path: str = ""               # 로고 이미지 (투명 배경 PNG)
    pos: str = "top-right"       # top-right / bottom-right / top-left / bottom-left
    size: float = 11.0           # 화면 폭 대비 %
    opacity: float = 0.9


@dataclass
class CardsConfig:
    """오프닝·엔딩 카드."""

    opening: bool = False
    ending: bool = False
    duration: float = 2.5
    theme: str = "blur"          # blur / white / navy
    title: str = ""              # 비우면 자동 제목
    subtitle: str = ""
    company: str = "엣지컴퍼니"
    phone: str = ""
    site: str = ""
    message: str = "박람회에서 뵙겠습니다"
    logo: str = ""
    qr: str = ""


@dataclass
class ThumbnailConfig:
    """썸네일 자동 생성 설정."""

    enabled: bool = True
    text: Optional[str] = None   # 썸네일 문구 (없으면 자동 생성 제목 사용)
    font: str = "Malgun Gothic"
    font_size: int = 96          # 1280x720 기준 픽셀
    primary_color: str = "&H0000FFFF"   # 노란색 (눈에 띔)
    outline_color: str = "&H00000000"
    outline: int = 6
    chip: str = "엣지컴퍼니"      # 브랜드 칩 글자 (채널 프리셋)
    accent: str = "#F28C28"      # 포인트색 (채널 프리셋)
    count: int = 3               # 썸네일 안 개수 (A/B/C)


@dataclass
class MetadataConfig:
    """제목/설명/해시태그/챕터 자동 생성 설정."""

    enabled: bool = True
    num_titles: int = 5          # 제목 후보 개수
    num_hashtags: int = 12
    min_chapter_gap: float = 40.0  # 챕터 최소 간격(초)
    brand_tags: List[str] = field(default_factory=list)  # 채널 기본 해시태그 (앞에 붙음)
    channel_name: str = ""       # 설명란 서명


@dataclass
class SmartEditConfig:
    """AI 스마트 편집 설정 (자막 내용을 이해해 반복·비문·잡담 컷)."""

    enabled: bool = True         # API 키가 있으면 사용, 없으면 자동으로 휴리스틱 폴백
    model: str = "claude-opus-5-5"
    api_key: Optional[str] = None  # 비워두면 ANTHROPIC_API_KEY 또는 api_key.txt 사용


@dataclass
class Config:
    silence: SilenceConfig = field(default_factory=SilenceConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    video: VideoFixConfig = field(default_factory=VideoFixConfig)
    cards: CardsConfig = field(default_factory=CardsConfig)
    watermark: WatermarkConfig = field(default_factory=WatermarkConfig)
    fx: FxConfig = field(default_factory=FxConfig)
    broll: BrollConfig = field(default_factory=BrollConfig)
    privacy: PrivacyConfig = field(default_factory=PrivacyConfig)
    infocards: InfoCardsConfig = field(default_factory=InfoCardsConfig)
    bleep: BleepConfig = field(default_factory=BleepConfig)
    translate: TranslateConfig = field(default_factory=TranslateConfig)
    subtitle: SubtitleConfig = field(default_factory=SubtitleConfig)
    shorts: ShortsConfig = field(default_factory=ShortsConfig)
    branding: BrandingConfig = field(default_factory=BrandingConfig)
    thumbnail: ThumbnailConfig = field(default_factory=ThumbnailConfig)
    metadata: MetadataConfig = field(default_factory=MetadataConfig)
    smart_edit: SmartEditConfig = field(default_factory=SmartEditConfig)
    output: OutputConfig = field(default_factory=OutputConfig)

    @classmethod
    def load(cls, path: Optional[Path]) -> "Config":
        """YAML 설정 파일을 읽어 Config를 만든다. 경로가 없으면 기본값."""
        cfg = cls()
        if path is None:
            return cfg
        if yaml is None:
            raise RuntimeError(
                "설정 파일을 쓰려면 PyYAML 이 필요합니다: pip install pyyaml"
            )
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        for section, sub in (
            ("silence", SilenceConfig),
            ("audio", AudioConfig),
            ("video", VideoFixConfig),
            ("cards", CardsConfig),
            ("watermark", WatermarkConfig),
            ("broll", BrollConfig),
            ("privacy", PrivacyConfig),
            ("infocards", InfoCardsConfig),
            ("bleep", BleepConfig),
            ("translate", TranslateConfig),
            ("subtitle", SubtitleConfig),
            ("shorts", ShortsConfig),
            ("branding", BrandingConfig),
            ("thumbnail", ThumbnailConfig),
            ("metadata", MetadataConfig),
            ("smart_edit", SmartEditConfig),
            ("output", OutputConfig),
        ):
            if section in data and isinstance(data[section], dict):
                merged = {**asdict(getattr(cfg, section)), **data[section]}
                setattr(cfg, section, sub(**merged))
        return cfg
