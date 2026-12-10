//! 엣지 스튜디오 데스크탑 셸.
//! 파이썬 편집 엔진(autoedit.api, FastAPI)을 사이드카로 띄우고, 창을 닫으면 함께 끝낸다.

use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::Manager;

struct Engine(Mutex<Option<Child>>);

/// 엔진 실행 명령을 찾는다.
/// 1) EDGE_ENGINE_CMD 환경변수 ("경로 인자 ...")  2) 설치본: 앱 옆 engine/edge-engine.exe
/// 3) 개발: 저장소의 캡컷 ai편집기/.venv 파이썬으로 `-m autoedit.api`
fn engine_command(app: &tauri::AppHandle) -> Option<(PathBuf, Vec<String>, PathBuf)> {
    if let Ok(cmd) = std::env::var("EDGE_ENGINE_CMD") {
        let mut parts = cmd.split_whitespace().map(String::from);
        let exe = PathBuf::from(parts.next()?);
        let cwd = exe.parent().map(PathBuf::from).unwrap_or_default();
        return Some((exe, parts.collect(), cwd));
    }
    if let Ok(res) = app.path().resource_dir() {
        let packaged = res.join("engine").join("edge-engine.exe");
        if packaged.exists() {
            return Some((packaged, vec!["--quiet".into()], res.join("engine")));
        }
    }
    // 개발 모드: src-tauri/../../.. = 캡컷 ai편집기
    let here = std::env::current_dir().ok()?;
    for base in [here.clone(), here.join(".."), here.join("../.."), here.join("../../..")] {
        let root = base.canonicalize().ok()?;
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
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    cmd.spawn().ok()
}

#[tauri::command]
fn engine_running(state: tauri::State<'_, Engine>) -> bool {
    let mut guard = state.0.lock().unwrap();
    match guard.as_mut() {
        Some(child) => matches!(child.try_wait(), Ok(None)),
        None => false,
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

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Engine(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![engine_running, restart_engine])
        .setup(|app| {
            // 이미 떠 있는 엔진(개발 중 수동 실행)이 있으면 그대로 쓰고, 없으면 띄운다
            let already = std::net::TcpStream::connect_timeout(
                &"127.0.0.1:8818".parse().unwrap(),
                std::time::Duration::from_millis(300),
            )
            .is_ok();
            if !already {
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
            }
        })
        .run(tauri::generate_context!())
        .expect("엣지 스튜디오를 시작하지 못했어요");
}
