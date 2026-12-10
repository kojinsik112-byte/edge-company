/** 편집 엔진(파이썬 사이드카) 준비·상태. Tauri 셸의 Rust 명령을 감싼다.
 *  온보딩 "편집 엔진 준비" 단계는 반드시 이 모듈을 쓴다 — PowerShell 호출 금지(한글·공백·\\?\ 경로에서 깨짐). */
import { invoke } from '@tauri-apps/api/core'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'

export type EngineInfo = {
  root: string | null        // 캡컷 ai편집기 폴더 (사람용 경로)
  python: string | null      // .venv 파이썬 경로
  venv_ready: boolean        // 가상환경이 이미 있는가
  packaged: boolean          // 설치본(edge-engine.exe)인가
  port_open: boolean         // 엔진이 이미 응답 중인가 (127.0.0.1:8818)
  system_python: string | null // PC에 설치된 파이썬 (없으면 null → 설치 안내)
}

export const engineInfo = () => invoke<EngineInfo>('engine_info')
export const engineRunning = () => invoke<boolean>('engine_running')
export const restartEngine = () => invoke<boolean>('restart_engine')

/** 가상환경 생성 → 패키지 설치 → 엔진 기동. onStep 으로 한국어 진행 문장을 받는다.
 *  실패하면 사람 말로 된 원인·해결책 문자열을 throw 한다(그대로 화면에 보여도 됨). */
export async function prepareEngine(onStep?: (msg: string) => void): Promise<string> {
  let off: UnlistenFn | undefined
  if (onStep) off = await listen<string>('engine-prepare', (e) => onStep(e.payload))
  try {
    return await invoke<string>('prepare_engine')
  } finally {
    off?.()
  }
}
