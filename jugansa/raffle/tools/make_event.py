"""단지별 이벤트 전용 추첨기 만들기.

index.html(공용 추첨기)을 복사하면서 단지명·제목·테마·추첨 방식·상품을 미리 채웁니다.
저장 키도 단지별로 분리되어, 같은 PC에서 다른 단지 추첨기를 열어도 설정이 섞이지 않습니다.

사용법:
    python tools/make_event.py hillstate-xmas-1            # events/ 아래에 생성 (1단지)
    python tools/make_event.py hillstate-xmas-2 출력.html  # 경로 지정 (2단지)
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

def _sangsaeng(danji):
    """힐스테이트 더샵 상생공원 크리스마스 댓글 이벤트 — 단지별 추첨(카페가 단지마다 따로)"""
    site = f'힐스테이트 더샵 상생공원 {danji}단지'
    return {
        'file': f'힐스테이트더샵상생공원_{danji}단지_크리스마스추첨.html',
        'preset': {
            'key': f'edge-xmas-hillstate-thesharp-sangsaeng-{danji}-2026',
            'site': site,
            'title': '크리스마스 댓글 이벤트',
            'skin': 'xmas',
            'mode': 'santa',
            'tiers': [{'label': '산타 선물', 'name': '크리스마스 선물', 'qty': 10}],
            'opts': {'dup': 'household'},  # 한 세대 여러 계정 → 세대당 1회
            'docTitle': f'{site} · 크리스마스 추첨',
        },
    }


PRESETS = {
    'hillstate-xmas-1': _sangsaeng(1),
    'hillstate-xmas-2': _sangsaeng(2),
}

MARK = 'const PRESET = null; // @PRESET'


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in PRESETS:
        print('사용법: python tools/make_event.py <' + '|'.join(PRESETS) + '> [출력.html]')
        sys.exit(1)
    cfg = PRESETS[sys.argv[1]]
    src = (ROOT / 'index.html').read_text(encoding='utf-8')
    assert src.count(MARK) == 1, 'index.html에서 PRESET 표시를 찾지 못했습니다'
    line = 'const PRESET = ' + json.dumps(cfg['preset'], ensure_ascii=False) + '; // @PRESET'
    out = src.replace(MARK, line, 1)
    title = cfg['preset'].get('docTitle')
    if title:
        out = out.replace('<title>엣지 그랜드 드로우</title>', f'<title>{title}</title>', 1)
    dst = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / 'events' / cfg['file']
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(out, encoding='utf-8')
    print(f'만들었습니다: {dst}')


if __name__ == '__main__':
    main()
