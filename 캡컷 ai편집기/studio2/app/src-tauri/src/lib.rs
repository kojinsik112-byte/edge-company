//! 엣지 스튜디오 데스크탑 셸.
//! 파이썬 편집 엔진(autoedit.api, FastAPI)을 사이드카로 띄우고, 창을 닫으면 함께 끝낸다.
//! 설치본은 첫 실행 때 임베디드 파이썬을 받아 엔진을 준비한다(engine/bootstrap.ps1) — 설치 파일을 작게 유지.
//!
//! 경로 규칙(윈도우): `canonicalize()`·`resource_dir()`가 주는 `\\?\C:\...` 확장 경로는 PowerShell(Join-Path 등)이
//! 드라이브를 못 읽어 "drive 인수가 null" 오류를 낸다. 외부 프로세스로 넘기는 모든 경로는 `plain_path()`를 거친다.

use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::Manager;

struct Engine(Mutex<Option<Child>>);
struct Bootstrap(Mutex<Option<Child>>);

/// 설치본 엔진 런타임 폴더: %LOCALAPPDATA%\EdgeStudio\engine
/// `\\?\C:\...` 확장 경로 접두어를 뗀다 — PowerShell(Join-Path)이 이 형식을 못 읽어 "drive 가 null" 오류로 첫 실행 준비가 멈춘다
fn plain_path(p: PathBuf) -> PathBuf {
    let s = p.to_string_lossy();
    match s.strip_prefix(r"\\?\UNC\") {
        Some(rest) => PathBuf::from(format!(r"\\{rest}")),
        None => match s.strip_prefix(r"\\?\") {
            Some(rest) => PathBuf::from(rest),
            None => p,
        },
    }
}

/// 따옴표를 인식하는 명령줄 분리 — `"C:\\캡컷 ai편집기\\.venv\\Scripts\\python.exe" -m autoedit.api` 처럼
/// 공백 있는 경로를 한 토큰으로 유지한다. (`split_whitespace` 는 '캡컷 ai편집기' 에서 경로가 두 동강 난다)
fn split_cmdline(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut quote: Option<char> = None;
    for ch in s.chars() {
        match (ch, quote) {
            ('"', None) | ('\'', None) => quote = Some(ch),
            (c, Some(q)) if c == q => quote = None,
            (c, None) if c.is_whitespace() => {
                if !cur.is_empty() {
                    out.push(std::mem::take(&mut cur));
                }
            }
            (c, _) => cur.push(c),
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// 윈도우 PowerShell 실행파일 — PATH 에 없어도 시스템 경로로 찾는다.
fn powershell_exe() -> PathBuf {
    if let Ok(root) = std::env::var("SystemRoot") {
        let p = Path::new(&root).join("System32").join("WindowsPowerShell").join("v1.0").join("powershell.exe");
        if p.exists() {
            return p;
        }
    }
    PathBuf::from("powershell")
}

fn runtime_dir() -> PathBuf {
    let base = std::env::var("LOCALAPPDATA").map(PathBuf::from).unwrap_or_else(|_| std::env::temp_dir());
    base.join("EdgeStudio").join("engine")
}

/// 설치본 리소스(engine/run_engine.py · autoedit · assets · bootstrap.ps1)
fn packaged_engine(app: &tauri::AppHandle) -> Option<PathBuf> {
    let res = plain_path(app.path().resource_dir().ok()?);
    let dir = res.join("engine");
    if dir.join("run_engine.py").exists() && dir.join("autoedit").exists() {
        Some(dir)
    } else {
        None
    }
}

#[cfg(windows)]
fn no_window(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
}
#[cfg(not(windows))]
fn no_window(_cmd: &mut Command) {}

/// 엔진 실행 명령을 찾는다.
/// 1) EDGE_ENGINE_CMD 환경변수 ("경로 인자 ...")
/// 2) 설치본: 런타임 파이썬 + 리소스 engine/run_engine.py
/// 3) 개발: 저장소의 캡컷 ai편집기/.venv 파이썬으로 `-m autoedit.api`
fn engine_command(app: &tauri::AppHandle) -> Option<(PathBuf, Vec<String>, PathBuf)> {
    if let Ok(cmd) = std::env::var("EDGE_ENGINE_CMD") {
        let mut parts = split_cmdline(&cmd).into_iter();
        let exe = PathBuf::from(parts.next()?);
        let cwd = exe.parent().map(PathBuf::from).unwrap_or_default();
        return Some((exe, parts.collect(), cwd));
    }
    if let Some(dir) = packaged_engine(app) {
        let py = runtime_dir().join("python").join("python.exe");
        if py.exists() && runtime_dir().join("ready.json").exists() {
            let script = dir.join("run_engine.py");
            return Some((py, vec![script.to_string_lossy().into_owned(), "--quiet".into()], dir));
        }
        return None; // 아직 준비 전 — 화면에서 bootstrap_engine 을 부른다
    }
    // 개발 모드: src-tauri/../../.. = 캡컷 ai편집기
    let here = std::env::current_dir().ok()?;
    for base in [here.clone(), here.join(".."), here.join("../.."), here.join("../../..")] {
        let Ok(root) = base.canonicalize().map(plain_path) else { continue };
        let py = root.join(".venv").join("Scripts").join("python.exe");
        if py.exists() && root.join("autoedit").join("api").join("app.py").exists() {
            return Some((py, vec!["-m".into(), "autoedit.api".into(), "--quiet".into()], root));
        }
    }
    None
}

fn spawn_engine(app: &tauri::AppHandle) -> Option<Child> {
    let (exe, args, cwd) = engine_command(app)?;
    let mut cmd = Command::new(&exe);
    cmd.args(&args).current_dir(&cwd).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    cmd.env("EDGE_STUDIO_API_PORT", "8818");
    cmd.env("PYTHONIOENCODING", "utf-8");
    no_window(&mut cmd);
    cmd.spawn().ok()
}

fn port_open() -> bool {
    std::net::TcpStream::connect_timeout(&"127.0.0.1:8818".parse().unwrap(), std::time::Duration::from_millis(300)).is_ok()
}

#[tauri::command]
fn engine_running(state: tauri::State<'_, Engine>) -> bool {
    let mut guard = state.0.lock().unwrap();
    match guard.as_mut() {
        Some(child) => matches!(child.try_wait(), Ok(None)),
        None => port_open(),
    }
}

#[tauri::command]
fn restart_engine(app: tauri::AppHandle, state: tauri::State<'_, Engine>) -> bool {
    let mut guard = state.0.lock().unwrap();
    if let Some(mut c) = guard.take() {
        let _ = c.kill();
    }
    *guard = spawn_engine(&app);
    guard.is_some()
}

/// 엔진 준비 상태: mode = dev(저장소 파이썬) / ready(설치본 준비됨) / needs_bootstrap / bootstrapping / error,
/// status = bootstrap.ps1 이 쓰는 status.json 내용(있으면)
#[tauri::command]
fn engine_state(app: tauri::AppHandle, boot: tauri::State<'_, Bootstrap>, eng: tauri::State<'_, Engine>) -> serde_json::Value {
    let rt = runtime_dir();
    let status: serde_json::Value = std::fs::read_to_string(rt.join("status.json"))
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or(serde_json::Value::Null);
    let running = {
        let mut g = boot.0.lock().unwrap();
        match g.as_mut() {
            Some(c) => matches!(c.try_wait(), Ok(None)),
            None => false,
        }
    };
    let mode = if packaged_engine(&app).is_none() {
        "dev"
    } else if rt.join("ready.json").exists() && rt.join("python").join("python.exe").exists() {
        "ready"
    } else if running {
        "bootstrapping"
    } else if status.get("error").and_then(|e| e.as_str()).map(|e| !e.is_empty()).unwrap_or(false) {
        "error"
    } else {
        "needs_bootstrap"
    };
    // 첫 실행 준비가 막 끝난 경우: 앱 시작 때는 못 띄운 엔진을 여기서 올린다 (이미 떠 있으면 그대로)
    if mode == "ready" {
        let mut g = eng.0.lock().unwrap();
        let alive = g.as_mut().map(|c| matches!(c.try_wait(), Ok(None))).unwrap_or(false);
        if !alive && !port_open() {
            *g = spawn_engine(&app);
        }
    }
    serde_json::json!({ "mode": mode, "status": status, "runtime_dir": rt.to_string_lossy() })
}

/// 첫 실행: 임베디드 파이썬 + 패키지 설치를 숨긴 PowerShell 로 시작한다 (진행률은 engine_state 로 읽는다)
#[tauri::command]
fn bootstrap_engine(app: tauri::AppHandle, boot: tauri::State<'_, Bootstrap>) -> Result<bool, String> {
    let dir = packaged_engine(&app).ok_or("설치본이 아니에요")?;
    let rt = runtime_dir();
    std::fs::create_dir_all(&rt).map_err(|e| e.to_string())?;
    let _ = std::fs::remove_file(rt.join("status.json"));
    let mut cmd = Command::new(powershell_exe());
    cmd.args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"])
        .arg(dir.join("bootstrap.ps1"))
        .arg("-Target")
        .arg(&rt)
        .arg("-Resources")
        .arg(&dir)
        .current_dir(&rt) // 숨긴 창으로 띄울 때 현재 폴더가 없거나 \\?\ 경로면 PowerShell 이 시작 자체를 못 한다
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    no_window(&mut cmd);
    let child = cmd.spawn().map_err(|e| format!("준비 작업을 시작하지 못했어요: {e}"))?;
    *boot.0.lock().unwrap() = Some(child);
    Ok(true)
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Engine(Mutex::new(None)))
        .manage(Bootstrap(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![engine_running, restart_engine, engine_state, bootstrap_engine])
        .setup(|app| {
            // 이미 떠 있는 엔진(개발 중 수동 실행)이 있으면 그대로 쓰고, 없으면 띄운다
            if !port_open() {
                let child = spawn_engine(app.handle());
                *app.state::<Engine>().0.lock().unwrap() = child;
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                if let Some(mut c) = window.app_handle().state::<Engine>().0.lock().unwrap().take() {
                    let _ = c.kill();
                }
                if let Some(mut c) = window.app_handle().state::<Bootstrap>().0.lock().unwrap().take() {
                    let _ = c.kill();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("엣지 스튜디오를 시작하지 못했어요");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strips_extended_prefix() {
        assert_eq!(plain_path(PathBuf::from(r"\\?\C:\Users\win11\캡컷 ai편집기")), PathBuf::from(r"C:\Users\win11\캡컷 ai편집기"));
        assert_eq!(plain_path(PathBuf::from(r"\\?\UNC\nas\share\v")), PathBuf::from(r"\\nas\share\v"));
        assert_eq!(plain_path(PathBuf::from("/home/x")), PathBuf::from("/home/x"));
    }

    #[test]
    fn cmdline_keeps_quoted_spaces() {
        let v = split_cmdline(r#""C:\캡컷 ai편집기\.venv\Scripts\python.exe" -m autoedit.api --quiet"#);
        assert_eq!(v, vec![r"C:\캡컷 ai편집기\.venv\Scripts\python.exe", "-m", "autoedit.api", "--quiet"]);
        assert_eq!(split_cmdline("  a   b "), vec!["a", "b"]);
    }
}
