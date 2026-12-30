//! 엣지 스튜디오 데스크탑 셸.
//! 파이썬 편집 엔진(autoedit.api, FastAPI)을 사이드카로 띄우고, 창을 닫으면 함께 끝낸다.
//! 설치본은 첫 실행 때 임베디드 파이썬을 받아 엔진을 준비한다(engine/bootstrap.ps1) — 설치 파일을 작게 유지.

use std::path::PathBuf;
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
        let mut parts = cmd.split_whitespace().map(String::from);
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
        let Ok(root) = base.canonicalize() else { continue };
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

/// 자식 프로세스를 손자(ffmpeg 등)까지 함께 끝낸다 — 그냥 kill() 하면 돌던 인코딩이 혼자 남아 CPU 를 먹는다
fn kill_tree(child: &mut Child) {
    let pid = child.id().to_string();
    let mut cmd = Command::new("taskkill");
    cmd.args(["/PID", &pid, "/T", "/F"]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    no_window(&mut cmd);
    let _ = cmd.status();
    let _ = child.kill();
    let _ = child.wait();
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
        kill_tree(&mut c);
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
    let mut cmd = Command::new("powershell");
    cmd.args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-File"])
        .arg(dir.join("bootstrap.ps1"))
        .arg("-Target")
        .arg(&rt)
        .arg("-Resources")
        .arg(&dir)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    no_window(&mut cmd);
    let child = cmd.spawn().map_err(|e| format!("준비 작업을 시작하지 못했어요: {e}"))?;
    *boot.0.lock().unwrap() = Some(child);
    Ok(true)
}

/// 켜짐·닫힘·오류를 한 줄씩 남긴다 — "튕겼다"가 닫힘인지 오류인지 나중에 알 수 있게 (%LOCALAPPDATA%\\EdgeStudio\\app.log)
fn app_log(msg: &str) {
    use std::io::Write;
    let Some(base) = std::env::var_os("LOCALAPPDATA") else { return };
    let path = std::path::Path::new(&base).join("EdgeStudio").join("app.log");
    if std::fs::metadata(&path).map(|m| m.len() > 500_000).unwrap_or(false) {
        let _ = std::fs::rename(&path, path.with_extension("old.log"));
    }
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(&path) {
        let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        let _ = writeln!(f, "{t} v{} pid {} {msg}", env!("CARGO_PKG_VERSION"), std::process::id());
    }
}

pub fn run() {
    std::panic::set_hook(Box::new(|e| app_log(&format!("오류로 멈춤: {e}"))));
    app_log("켜짐");
    tauri::Builder::default()
        // 두 번 켜면 새 창 대신 이미 켜진 창을 앞으로 — 창이 둘이면 먼저 켠 창을 닫을 때 엔진이 꺼져 다른 창이 멈춘다
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.webview_windows().values().next() {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }))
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
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                app_log("창 닫기 누름");
            }
            if let tauri::WindowEvent::Destroyed = event {
                app_log("창 닫힘");
                if let Some(mut c) = window.app_handle().state::<Engine>().0.lock().unwrap().take() {
                    kill_tree(&mut c);
                }
                if let Some(mut c) = window.app_handle().state::<Bootstrap>().0.lock().unwrap().take() {
                    kill_tree(&mut c);
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("엣지 스튜디오를 시작하지 못했어요");
}
