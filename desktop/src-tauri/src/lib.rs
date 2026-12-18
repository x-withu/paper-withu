use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

struct SidecarState(Mutex<Option<Child>>);

fn pick_free_port() -> u16 {
    TcpListener::bind("127.0.0.1:0")
        .and_then(|listener| listener.local_addr())
        .map(|addr| addr.port())
        .unwrap_or(7420)
}

fn find_bundled_sidecar() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?;
    for name in [
        "paper-withu-engine.exe",
        "paper-withu-engine-x86_64-pc-windows-msvc.exe",
        "paper-withu-engine",
    ] {
        let candidate = dir.join(name);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    None
}

fn spawn_command(program: &str, args: &[&str]) -> Option<Child> {
    let mut cmd = Command::new(program);
    cmd.args(args)
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.spawn().ok()
}

fn spawn_python_engine(port: u16) -> Option<Child> {
    let port_str = port.to_string();
    if let Some(bundled) = find_bundled_sidecar() {
        if let Some(path_str) = bundled.to_str() {
            if let Some(child) =
                spawn_command(path_str, &["--host", "127.0.0.1", "--port", &port_str])
            {
                return Some(child);
            }
        }
    }

    let dev_candidates: &[(&str, &[&str])] = &[
        ("paper-withu", &["ui", "--host", "127.0.0.1", "--port", &port_str]),
        ("uv", &["run", "paper-withu", "ui", "--host", "127.0.0.1", "--port", &port_str]),
    ];
    for (program, args) in dev_candidates {
        if let Some(child) = spawn_command(program, args) {
            return Some(child);
        }
    }
    None
}

fn wait_for_engine_ready(port: u16, timeout: Duration) {
    let deadline = Instant::now() + timeout;
    let addr = format!("127.0.0.1:{port}");
    while Instant::now() < deadline {
        if let Ok(mut stream) = TcpStream::connect(&addr) {
            let _ = stream.set_read_timeout(Some(Duration::from_millis(400)));
            let req = format!(
                "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
            );
            if stream.write_all(req.as_bytes()).is_ok() {
                let mut buf = [0u8; 64];
                if let Ok(n) = stream.read(&mut buf) {
                    if n > 0 && std::str::from_utf8(&buf[..n]).unwrap_or("").contains("200") {
                        return;
                    }
                }
            }
        }
        thread::sleep(Duration::from_millis(120));
    }
}

fn terminate_sidecar(state: &SidecarState) {
    if let Ok(mut guard) = state.0.lock() {
        if let Some(mut child) = guard.take() {
            #[cfg(windows)]
            {
                let pid = child.id().to_string();
                let mut killer = Command::new("taskkill");
                killer
                    .args(["/PID", &pid, "/T", "/F"])
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .creation_flags(CREATE_NO_WINDOW);
                let _ = killer.status();
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port = pick_free_port();

    let app = tauri::Builder::default()
        .manage(SidecarState(Mutex::new(None)))
        .setup(move |app| {
            let child = spawn_python_engine(port);
            if let Ok(mut guard) = app.state::<SidecarState>().0.lock() {
                *guard = child;
            }
            wait_for_engine_ready(port, Duration::from_secs(18));

            let init_script = format!("window.__PAPER_WITHU_API__ = 'http://127.0.0.1:{port}';");
            WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
                .title("Paper WithU")
                .inner_size(1220.0, 820.0)
                .min_inner_size(900.0, 600.0)
                .center()
                .initialization_script(&init_script)
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Paper WithU desktop application");

    app.run(|app_handle, event| match event {
        RunEvent::Exit | RunEvent::ExitRequested { .. } => {
            terminate_sidecar(&app_handle.state::<SidecarState>());
        }
        _ => {}
    });
}
