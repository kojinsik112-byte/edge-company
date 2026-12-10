//! 엣지 스튜디오 데스크탑 셸.
//! 파이썬 편집 엔진(autoedit.api, FastAPI)을 사이드카로 띄우고, 창을 닫으면 함께 끝낸다.
//!
//! 경로 규칙(윈도우): `canonicalize()`가 돌려주는 `\\?\C:\...` 확장 경로는 PowerShell·일부 프로그램이
//! 드라이브를 못 읽어 "drive 인수가 null" 오류를 낸다. 외부로 넘기는 모든 경로는 `clean_path()`로 접두사를 떼고 쓴다.
//! 엔진 준비(가상환경·패키지 설치)는 PowerShell 없이 파이썬을 직접 호출한다(한글·공백 경로 안전).

use serde::Serialize;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::{Emitter, Manager};

struct Engine(Mutex<Option<Child>>);

const ENGINE_PORT: &str = "8818";

/// 윈도우 확장 경로 접두사(`\\?\`, `\\?\UNC\`)를 떼어 사람이 쓰는 경로로 되돌린다.
fn clean_path(p: &Path) -> PathBuf {
    let s = p.to_string_lossy();
    if let Some(rest) = s.strip_prefix(r"\\?\UNC\") {
        return PathBuf::from(format!(r"\\{rest}"));
    }
    if let Some(rest) = s.strip_prefix(r"\\?\") {
        return PathBuf::from(rest);
    }
    p.to_path_buf()
}

fn canon(p: &Path) -> Option<PathBuf> {
    p.canonicalize().ok().map(|c| clean_path(&c))
}

/// 따옴표를 인식하는 명령줄 분리. `"C:\캡컷 ai편집기\.venv\Scripts\python.exe" -m autoedit.api` 처럼
/// 공백 있는 경로를 한 토큰으로 유지한다.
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

/// 개발 모드에서 엔진 루트(`캡컷 ai편집기` 폴더)를 찾는다: 현재 폴더부터 위로 4단계.
fn find_engine_root() -> Option<PathBuf> {
    let here = std::env::current_dir().ok()?;
    let mut base = here;
    for _ in 0..5 {
        if base.join("autoedit").join("api").join("app.py").exists() {
            return canon(&base);
        }
        base = base.parent()?.to_path_buf();
    }
    None
}

#[cfg(windows)]
fn venv_python(root: &Path) -> PathBuf {
    root.join(".venv").join("Scripts").join("python.exe")
}
#[cfg(not(windows))]
fn venv_python(root: &Path) -> PathBuf {
    root.join(".venv").join("bin").join("python")
}

/// 엔진 실행 명령을 찾는다.
/// 1) EDGE_ENGINE_EXE (+ EDGE_ENGINE_ARGS)  2) EDGE_ENGINE_CMD (따옴표 지원)
/// 3) 설치본: 앱 리소스 engine/edge-engine.exe  4) 개발: 저장소 `캡컷 ai편집기/.venv` 파이썬으로 `-m autoedit.api`
fn engine_command(app: &tauri::AppHandle) -> Option<(PathBuf, Vec<String>, PathBuf)> {
    if let Ok(exe) = std::env::var("EDGE_ENGINE_EXE") {
        let exe = PathBuf::from(exe.trim_matches('"'));
        let args = std::env::var("EDGE_ENGINE_ARGS").map(|a| split_cmdline(&a)).unwrap_or_default();
        let cwd = exe.parent().map(PathBuf::from).unwrap_or_default();
        return Some((exe, args, cwd));
    }
    if let Ok(cmd) = std::env::var("EDGE_ENGINE_CMD") {
        let mut parts = split_cmdline(&cmd).into_iter();
        let exe = PathBuf::from(parts.next()?);
        let cwd = exe.parent().map(PathBuf::from).unwrap_or_default();
        return Some((exe, parts.collect(), cwd));
    }
    if let Ok(res) = app.path().resource_dir() {
        let res = clean_path(&res);
        let packaged = res.join("engine").join("edge-engine.exe");
        if packaged.exists() {
            return Some((packaged, vec!["--quiet".into()], res.join("engine")));
        }
    }
    let root = find_engine_root()?;
    let py = venv_python(&root);
    if py.exists() {
        return Some((py, vec!["-m".into(), "autoedit.api".into(), "--quiet".into()], root));
    }
    None
}

fn hide_window(#[allow(unused_variables)] cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
}

fn spawn_engine(app: &tauri::AppHandle) -> Option<Child> {
    let (exe, args, cwd) = engine_command(app)?;
    let mut cmd = Command::new(&exe);
    cmd.args(&args).current_dir(&cwd).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    cmd.env("EDGE_STUDIO_API_PORT", ENGINE_PORT);
    hide_window(&mut cmd);
    cmd.spawn().ok()
}

fn engine_port_open() -> bool {
    std::net::TcpStream::connect_timeout(
        &format!("127.0.0.1:{ENGINE_PORT}").parse().unwrap(),
        std::time::Duration::from_millis(300),
    )
    .is_ok()
}

#[tauri::command]
fn engine_running(state: tauri::State<'_, Engine>) -> bool {
    let mut guard = state.0.lock().unwrap();
    match guard.as_mut() {
        Some(child) => matches!(child.try_wait(), Ok(None)),
        None => engine_port_open(),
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

/// 온보딩 화면이 보여줄 엔진 상태. 경로는 전부 `clean_path` 처리된 사람용 경로.
#[derive(Serialize)]
struct EngineInfo {
    root: Option<String>,
    python: Option<String>,
    venv_ready: bool,
    packaged: bool,
    port_open: bool,
    system_python: Option<String>,
}

/// 시스템 파이썬을 찾는다(py 런처 → python → python3). 찾으면 실행파일 경로를 돌려준다.
fn find_system_python() -> Option<String> {
    let candidates: &[(&str, &[&str])] = if cfg!(windows) {
        &[("py", &["-3", "-c", "import sys;print(sys.executable)"]), ("python", &["-c", "import sys;print(sys.executable)"])]
    } else {
        &[("python3", &["-c", "import sys;print(sys.executable)"]), ("python", &["-c", "import sys;print(sys.executable)"])]
    };
    for (exe, args) in candidates {
        let mut cmd = Command::new(exe);
        cmd.args(*args);
        hide_window(&mut cmd);
        if let Ok(out) = cmd.output() {
            if out.status.success() {
                let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
                if !s.is_empty() {
                    return Some(s);
                }
            }
        }
    }
    None
}

#[tauri::command]
fn engine_info(app: tauri::AppHandle) -> EngineInfo {
    let root = find_engine_root();
    let python = root.as_ref().map(|r| venv_python(r));
    let packaged = app
        .path()
        .resource_dir()
        .map(|r| clean_path(&r).join("engine").join("edge-engine.exe").exists())
        .unwrap_or(false);
    EngineInfo {
        root: root.as_ref().map(|p| p.to_string_lossy().into_owned()),
        venv_ready: python.as_ref().map(|p| p.exists()).unwrap_or(false),
        python: python.map(|p| p.to_string_lossy().into_owned()),
        packaged,
        port_open: engine_port_open(),
        system_python: find_system_python(),
    }
}

fn emit_step(app: &tauri::AppHandle, msg: &str) {
    let _ = app.emit("engine-prepare", msg.to_string());
}

fn run_logged(mut cmd: Command, what: &str) -> Result<(), String> {
    hide_window(&mut cmd);
    let out = cmd.output().map_err(|e| format!("{what}을(를) 실행하지 못했어요: {e}"))?;
    if out.status.success() {
        return Ok(());
    }
    let err = String::from_utf8_lossy(&out.stderr);
    let tail: String = err.lines().rev().take(6).collect::<Vec<_>>().into_iter().rev().collect::<Vec<_>>().join("\n");
    Err(format!("{what}에 실패했어요.\n{tail}"))
}

/// 편집 엔진 준비: 가상환경 생성 → pip 업그레이드 → requirements 설치. PowerShell을 쓰지 않는다.
/// 진행 상황은 `engine-prepare` 이벤트로 한국어 문장을 보낸다.
#[tauri::command]
fn prepare_engine(app: tauri::AppHandle, state: tauri::State<'_, Engine>) -> Result<String, String> {
    let root = find_engine_root().ok_or_else(|| {
        "편집 엔진 폴더(캡컷 ai편집기)를 찾지 못했어요. 앱을 저장소 안의 studio2/app 에서 실행했는지 확인해 주세요.".to_string()
    })?;
    let py = venv_python(&root);

    if !py.exists() {
        let sys_py = find_system_python().ok_or_else(|| {
            "파이썬이 설치되어 있지 않아요. python.org 에서 설치할 때 'Add Python to PATH'를 꼭 체크해 주세요.".to_string()
        })?;
        emit_step(&app, "파이썬 작업 공간(.venv)을 만드는 중");
        let mut cmd = Command::new(&sys_py);
        cmd.args(["-m", "venv", ".venv"]).current_dir(&root);
        run_logged(cmd, "가상환경 만들기")?;
    }

    emit_step(&app, "설치 도구(pip)를 최신으로 맞추는 중");
    let mut cmd = Command::new(&py);
    cmd.args(["-m", "pip", "install", "--upgrade", "pip", "--quiet", "--disable-pip-version-check"]).current_dir(&root);
    run_logged(cmd, "pip 업그레이드")?;

    let req = root.join("requirements.txt");
    if req.exists() {
        emit_step(&app, "편집 엔진 부품(Whisper·ffmpeg 등)을 설치하는 중 · 몇 분 걸릴 수 있어요");
        let mut cmd = Command::new(&py);
        cmd.args(["-m", "pip", "install", "-r"]).arg(&req).args(["--quiet", "--disable-pip-version-check"]).current_dir(&root);
        run_logged(cmd, "패키지 설치")?;
    }

    emit_step(&app, "편집 엔진을 깨우는 중");
    {
        let mut guard = state.0.lock().unwrap();
        if let Some(mut c) = guard.take() {
            let _ = c.kill();
        }
        *guard = spawn_engine(&app);
        if guard.is_none() {
            return Err("엔진을 시작하지 못했어요. 가상환경은 만들어졌으니 '다시 시도'를 눌러 주세요.".into());
        }
    }
    for _ in 0..60 {
        if engine_port_open() {
            return Ok(py.to_string_lossy().into_owned());
        }
        std::thread::sleep(std::time::Duration::from_millis(500));
    }
    Err("엔진이 30초 안에 응답하지 않았어요. 바이러스 백신이 python.exe 를 막고 있는지 확인해 주세요.".into())
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Engine(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![engine_running, restart_engine, engine_info, prepare_engine])
        .setup(|app| {
            // 이미 떠 있는 엔진(개발 중 수동 실행)이 있으면 그대로 쓰고, 없으면 띄운다
            if !engine_port_open() {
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strips_extended_prefix() {
        assert_eq!(clean_path(Path::new(r"\\?\C:\Users\win11\캡컷 ai편집기")), PathBuf::from(r"C:\Users\win11\캡컷 ai편집기"));
        assert_eq!(clean_path(Path::new(r"\\?\UNC\nas\share\v")), PathBuf::from(r"\\nas\share\v"));
        assert_eq!(clean_path(Path::new("/home/x")), PathBuf::from("/home/x"));
    }

    #[test]
    fn cmdline_keeps_quoted_spaces() {
        let v = split_cmdline(r#""C:\캡컷 ai편집기\.venv\Scripts\python.exe" -m autoedit.api --quiet"#);
        assert_eq!(v, vec![r"C:\캡컷 ai편집기\.venv\Scripts\python.exe", "-m", "autoedit.api", "--quiet"]);
        assert_eq!(split_cmdline("  a   b "), vec!["a", "b"]);
    }
}
