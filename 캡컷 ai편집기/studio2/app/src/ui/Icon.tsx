/** 앱 전용 선 아이콘 — 20px 격자, 굵기 1.6. 한 벌로 통일한다 (OS 이모지·문자 기호 금지). */
const P: Record<string, string> = {
  home: 'M3.5 9 10 3.5 16.5 9v7a1 1 0 0 1-1 1h-3.7v-4.6H8.2V17H4.5a1 1 0 0 1-1-1z',
  stack: 'M10 3 17 6.6 10 10.2 3 6.6zM3.4 10.2 10 13.6l6.6-3.4M3.4 13.6 10 17l6.6-3.4',
  brand: 'M4 4h5v5H4zM11.5 6.5a2.5 2.5 0 1 0 5 0 2.5 2.5 0 0 0-5 0M4 11.5h5v5H4zM14 11.3l2.7 5.2h-5.4z',
  film: 'M3 5.5A1.5 1.5 0 0 1 4.5 4h11A1.5 1.5 0 0 1 17 5.5v9a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 14.5zM8.3 7.4v5.2l4.4-2.6z',
  films: 'M6 3.5h9A1.5 1.5 0 0 1 16.5 5v7M3.5 8A1.5 1.5 0 0 1 5 6.5h7A1.5 1.5 0 0 1 13.5 8v7A1.5 1.5 0 0 1 12 16.5H5A1.5 1.5 0 0 1 3.5 15z',
  folder: 'M3 6a1.5 1.5 0 0 1 1.5-1.5h3l1.7 2h6.3A1.5 1.5 0 0 1 17 8v6.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 14.5z',
  check: 'M4.5 10.5 8.3 14l7.2-8',
  right: 'M8 5l5 5-5 5',
  left: 'M12 5l-5 5 5 5',
  back: 'M16 10H4.5M9 5l-5 5 5 5',
  plus: 'M10 4v12M4 10h12',
  copy: 'M7.5 7.5h8v8h-8zM12.5 7.5V4.5h-8v8h3',
  undo: 'M4 8h8a4 4 0 0 1 0 8H8M7 4.5 3.5 8 7 11.5',
  export: 'M10 12.5V3.5M6.5 6.7 10 3.3l3.5 3.400M4 12v3.5A1.5 1.5 0 0 0 5.5 17h9a1.5 1.5 0 0 0 1.5-1.5V12',
  sound: 'M3.5 8v4h2.7L10 15.5v-11L6.2 8zM13 7.5a3.5 3.5 0 0 1 0 5M15.2 5.2a6.7 6.7 0 0 1 0 9.600',
  text: 'M4 5.5V4h12v1.5M10 4v12M7.5 16h5',
  spark: 'M10 3v3.5M10 13.5V17M3 10h3.5M13.5 10H17M5.3 5.3l2 2M12.7 12.7l2 2M14.7 5.3l-2 2M7.3 12.7l-2 2',
  image: 'M3.5 4.5h13v11h-13zM3.5 13l3.7-3.7 3 3 2.3-2.3 4 4M12.5 7.5h.01',
  face: 'M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14M7.500 8.500h.01M12.500 8.500h.01M7.200 12a3.800 3.800 0 0 0 5.600 0',
  frame: 'M6 3v11h11M3 6h11v11',
  redo: 'M16 8H8a4 4 0 0 0 0 8h4M13 4.500 16.500 8 13 11.500',
  zoom: 'M8.7 14.2a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11M12.8 12.8l4 4',
  alert: 'M10 3.5 17.5 16.5h-15zM10 8.5v3.7M10 14.3h.01',
  min: 'M4.5 10h11',
  max: 'M5 5h10v10H5z',
  close: 'M5 5l10 10M15 5 5 15',
  card: 'M3.5 5.5A1.5 1.5 0 0 1 5 4h10a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 15 16H5a1.5 1.5 0 0 1-1.5-1.5zM6.5 7.5v5M9.5 8.5h4M9.5 11.5h2.5',
  shield: 'M10 3 16 5.5v4.2c0 3.6-2.6 6.2-6 7.3-3.4-1.1-6-3.7-6-7.3V5.5zM7.5 10l1.8 1.8L12.8 8.4',
}
const SOLID: Record<string, string> = {
  play: 'M6.5 4.2v11.600a.8.8 0 0 0 1.2.7l9.2-5.8a.8.8 0 0 0 0-1.400L7.7 3.5a.8.8 0 0 0-1.2.7z',
  pause: 'M5.5 4h3v12h-3zM11.5 4h3v12h-3z',
}
export type IconName = string
export default function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  const solid = SOLID[name]
  return (
    <svg className="ic" width={size} height={size} viewBox="0 0 20 20" fill={solid ? 'currentColor' : 'none'} stroke={solid ? 'none' : 'currentColor'}
      strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={solid || P[name]} /></svg>
  )
}
