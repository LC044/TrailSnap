mod legacy_ai;
mod ai_gateway;
mod ai_runtime;
mod data_directory;
mod library_link;
mod import_flow;
mod maintenance_wait;
mod process_shutdown;
mod hardware;
mod llama_runtime;
mod portable;
mod update_manager;
mod update_network;
mod installed_updates;
mod update_transaction;

use data_directory::{desktop_data_directory, desktop_set_data_directory, DataDirectory};

use ai_gateway::AIGateway;
use serde::Serialize;
use serde_json::{json, Value};
use std::{
    fs::{self, OpenOptions},
    io::{BufRead, BufReader},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    time::{Duration, Instant},
};
use tauri::{Emitter, Manager, RunEvent};

#[derive(Clone, Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct MigrationProgress {
    stage: String,
    completed: u64,
    total: u64,
    bytes_done: u64,
    bytes_total: u64,
}

#[derive(Clone, Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct RuntimeStatus {
    api_url: String,
    session_secret: String,
    phase: String,
    message: Option<String>,
    ready: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    migration_progress: Option<MigrationProgress>,
    #[serde(default)]
    cancellable: bool,
}

#[derive(Default)]
struct DesktopState {
    child: Mutex<Option<Child>>,
    migration_child: Arc<Mutex<Option<Child>>>,
    migration_cancelled: Arc<AtomicBool>,
    status: Arc<Mutex<RuntimeStatus>>,
    activity: Arc<Mutex<(bool, usize)>>,
    drain: Mutex<Option<maintenance_wait::Drain>>,
}

struct ActivityGuard(Arc<Mutex<(bool, usize)>>);
impl Drop for ActivityGuard {
    fn drop(&mut self) {
        self.0.lock().expect("activity poisoned").1 -= 1;
    }
}
fn begin_activity(app: &tauri::AppHandle) -> Result<ActivityGuard, String> {
    let activity = app.state::<DesktopState>().activity.clone();
    {
        let mut state = activity.lock().expect("activity poisoned");
        if state.0 {
            return Err("正在准备数据迁移，请在重启完成后重试".into());
        }
        state.1 += 1;
    }
    Ok(ActivityGuard(activity))
}

#[tauri::command]
fn desktop_open_data_directory(app: tauri::AppHandle) -> Result<(), String> {
    use tauri_plugin_opener::OpenerExt;
    let root = app.state::<DataDirectory>().root();
    app.opener()
        .open_path(root.to_string_lossy(), None::<&str>)
        .map_err(|err| err.to_string())
}

#[tauri::command]
fn desktop_open_instance_directory(app: tauri::AppHandle) -> Result<(), String> {
    use tauri_plugin_opener::OpenerExt;
    let state = app.state::<DataDirectory>();
    let root = state.instance_root.clone().unwrap_or_else(|| state.root());
    app.opener()
        .open_path(root.to_string_lossy(), None::<&str>)
        .map_err(|e| e.to_string())
}

#[tauri::command]
async fn desktop_migration_preview(
    app: tauri::AppHandle,
    source_path: Option<String>,
) -> Result<Value, String> {
    let root = source_path
        .map(PathBuf::from)
        .unwrap_or_else(|| app.state::<DataDirectory>().root());
    let executable = server_executable(&app.path().resource_dir().map_err(|e| e.to_string())?);
    tauri::async_runtime::spawn_blocking(move || {
        let mut command = Command::new(executable);
        command
            .arg("--preview-portable")
            .arg(root)
            .env("PYTHONIOENCODING", "utf-8")
            .stdin(Stdio::null());
        #[cfg(windows)]
        command.creation_flags(0x08000000);
        let output = command.output().map_err(|e| e.to_string())?;
        if !output.status.success() {
            return Err(String::from_utf8_lossy(&output.stderr).into_owned());
        }
        serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn desktop_convert_portable(
    app: tauri::AppHandle,
    path: String,
    copy_external: bool,
    source_path: Option<String>,
    activate: Option<bool>,
) -> Result<Value, String> {
    let current = app.state::<DataDirectory>().root();
    let source = portable::clean_path(source_path.map(PathBuf::from).unwrap_or_else(|| current.clone()).canonicalize().map_err(|e| e.to_string())?);
    let _source_lock = if source != current { Some(portable::lock_directory(&source)?) } else { None };
    let target = data_directory::validate_target(&source, Path::new(&path))?;
    data_directory::validate_target(&current, &target)?;
    if let Some(root) = &app.state::<DataDirectory>().instance_root { data_directory::validate_target(root, &target)?; }
    let resource = app.path().resource_dir().map_err(|e| e.to_string())?;
    if !resource.join("portable-launcher.exe").is_file() { return Err("当前发行包缺少启动器，请安装完整新版程序".into()); }
    import_flow::start(app, source, target, copy_external, activate.unwrap_or(true)).await
}

#[tauri::command]
fn desktop_reveal_photo(path: String) -> Result<(), String> {
    let file = Path::new(&path);
    if !file.is_absolute() || !file.is_file() {
        return Err("照片原文件不存在或所在磁盘不可用".into());
    }
    tauri_plugin_opener::reveal_item_in_dir(file).map_err(|err| err.to_string())
}

#[tauri::command]
async fn desktop_prepare_migration(app: tauri::AppHandle) -> Result<(), String> {
    let target = app
        .state::<DataDirectory>()
        .pending()
        .ok_or("请先保存迁移设置")?;
    drain_desktop(&app, "migration").await?;
    app.state::<DataDirectory>().authorize_migration(&target)?;
    Ok(())
}

async fn drain_desktop(app: &tauri::AppHandle, purpose: &str) -> Result<(), String> {
    let receiver = {
        let state = app.state::<DesktopState>();
        let mut drain = state.drain.lock().expect("drain poisoned");
        if let Some(drain) = &*drain {
            drain.for_operation(purpose)?
        } else {
            let (sender, receiver) = tokio::sync::watch::channel(None);
            *drain = Some(maintenance_wait::Drain::new(purpose, receiver.clone()));
            let handle = app.clone();
            // The task outlives the UI wait. Dropping a timed-out request must
            // never cancel shutdown halfway through or authorize an offline copy.
            tauri::async_runtime::spawn(async move {
                let result = drain_desktop_inner(&handle).await;
                if let Err(error) = &result {
                    handle.state::<AIGateway>().record_maintenance("failed", Some(error));
                }
                let _ = sender.send(Some(result));
            });
            receiver
        }
    };
    maintenance_wait::wait(receiver, Duration::from_secs(30)).await
}

#[tauri::command]
async fn desktop_wait_for_drain(app: tauri::AppHandle) -> Result<(), String> {
    let (purpose, receiver) = {
        let state = app.state::<DesktopState>();
        let drain = state.drain.lock().expect("drain poisoned");
        let active = drain.as_ref().ok_or("没有正在等待的图库操作")?;
        (active.purpose().to_string(), active.receiver.clone())
    };
    maintenance_wait::wait(receiver, Duration::from_secs(30)).await?;
    if purpose == "migration" {
        if let Some(target) = app.state::<DataDirectory>().pending() {
            app.state::<DataDirectory>().authorize_migration(&target)?;
        }
    }
    Ok(())
}

fn migration_stage_message(stage: &str) -> &'static str {
    match stage {
        "scanning" => "正在扫描需要搬迁的图库文件，请勿关闭行影集",
        "database" => "正在整理图库数据库索引，请勿关闭行影集",
        "copying" => "正在复制并校验数据目录，请勿关闭行影集",
        "publishing" => "正在完成数据目录切换，请勿关闭行影集",
        _ => "正在迁移数据目录，请勿关闭行影集",
    }
}

fn resolve_migration_outcome(
    succeeded: bool,
    exit_desc: &str,
    stderr: &str,
    cancelled: bool,
) -> Result<(), String> {
    if succeeded && !cancelled {
        return Ok(());
    }
    if cancelled {
        return Err("已取消本次数据搬迁，原数据目录完整保留。".into());
    }
    let trimmed = stderr.trim();
    if trimmed.is_empty() {
        Err(format!(
            "数据迁移进程异常中止（{exit_desc}），已保留原数据目录。可查看原目录下的 logs/migration.log 了解详情。"
        ))
    } else {
        Err(trimmed.to_string())
    }
}

fn cleanup_owned_staging(staging: &Path) {
    let valid_name = staging
        .file_name()
        .and_then(|name| name.to_str())
        .is_some_and(|name| name.starts_with(".trailsnap-migration-"));
    if !valid_name {
        return;
    }
    if let Ok(meta) = fs::symlink_metadata(staging) {
        if !meta.file_type().is_symlink() && meta.is_dir() {
            let _ = fs::remove_dir_all(staging);
        }
    }
}

#[tauri::command]
fn desktop_cancel_migration(app: tauri::AppHandle) -> Result<(), String> {
    let state = app.state::<DesktopState>();
    let pid = state
        .migration_child
        .lock()
        .expect("migration child poisoned")
        .as_ref()
        .map(Child::id)
        .ok_or("当前没有正在执行的数据搬迁")?;
    state.migration_cancelled.store(true, Ordering::SeqCst);
    let current_progress = state
        .status
        .lock()
        .expect("desktop status poisoned")
        .migration_progress
        .clone();
    update_status(
        &app,
        RuntimeStatus {
            phase: "migrating".into(),
            message: Some("正在取消搬迁并清理临时文件…".into()),
            migration_progress: current_progress,
            cancellable: false,
            ..Default::default()
        },
    );
    #[cfg(windows)]
    {
        let _ = Command::new("taskkill")
            .args(["/pid", &pid.to_string(), "/t", "/f"])
            .creation_flags(0x08000000)
            .output();
    }
    #[cfg(unix)]
    unsafe {
        let _ = libc::kill(pid as i32, libc::SIGTERM);
    }
    Ok(())
}

async fn drain_desktop_inner(app: &tauri::AppHandle) -> Result<(), String> {
    if !desktop_runtime_status(app.state()).ready {
        return Err("本地服务尚未就绪，请稍后重试".into());
    }
    {
        let state = app.state::<DesktopState>();
        let mut activity = state.activity.lock().expect("activity poisoned");
        if activity.0 || activity.1 > 0 {
            return Err("正在安装、导入或准备迁移，请等待完成后重试".into());
        }
        activity.0 = true;
    }
    app.state::<AIGateway>().prepare_migration();
    app.state::<AIGateway>().record_maintenance("waiting_server_tasks", None);
    let status = desktop_runtime_status(app.state());
    let response: Value = reqwest::Client::new()
        .post(format!(
            "{}/api/system/desktop/prepare-migration",
            status.api_url
        ))
        .header("X-TrailSnap-Desktop-Secret", status.session_secret)
        .send()
        .await
        .map_err(|err| format!("准备迁移失败，请重启后重试：{err}"))?
        .json()
        .await
        .map_err(|err| err.to_string())?;
    if response["code"] != 0 || response["data"]["ready"] != true {
        return Err(response["msg"]
            .as_str()
            .unwrap_or("准备迁移失败，请重启后重试")
            .into());
    }
    app.state::<AIGateway>().record_maintenance("waiting_server_exit", None);
    loop {
        let exited = {
            let state = app.state::<DesktopState>();
            let mut child = state.child.lock().expect("desktop child poisoned");
            match child
                .as_mut()
                .ok_or("本地服务未运行")?
                .try_wait()
                .map_err(|err| err.to_string())?
            {
                Some(exit) if exit.success() => {
                    *child = None;
                    true
                }
                Some(_) => return Err("本地服务异常退出，停止迁移".into()),
                None => false,
            }
        };
        if exited {
            break;
        }
        tokio::time::sleep(Duration::from_millis(200)).await;
    }
    app.state::<AIGateway>().drain_for_migration().await?;
    Ok(())
}

#[tauri::command]
async fn desktop_safe_exit(app: tauri::AppHandle) -> Result<(), String> {
    drain_desktop(&app, "exit").await?;
    app.exit(0);
    Ok(())
}

#[tauri::command]
async fn desktop_prepare_update(app: tauri::AppHandle) -> Result<(), String> {
    drain_desktop(&app, "installed-update").await?;
    let root = app.state::<DataDirectory>().root();
    let executable = server_executable(&app.path().resource_dir().map_err(|e| e.to_string())?);
    tauri::async_runtime::spawn_blocking(move || {
        let mut command = Command::new(executable);
        command
            .arg("--snapshot-data")
            .arg(&root)
            .arg(
                root.join("backups")
                    .join(format!("installer-{}", uuid::Uuid::new_v4())),
            )
            .stdin(Stdio::null());
        #[cfg(windows)]
        command.creation_flags(0x08000000);
        let output = command.output().map_err(|e| e.to_string())?;
        if !output.status.success() {
            return Err(String::from_utf8_lossy(&output.stderr).into_owned());
        }
        Ok(())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn desktop_restart_for_port(app: tauri::AppHandle) -> Result<(), String> {
    let status = desktop_runtime_status(app.state());
    if status.ready {
        drain_desktop(&app, "port-change").await?;
    } else if status.phase != "failed" {
        return Err("本地服务仍在启动，请稍后重试".into());
    }
    desktop_restart(app)
}

#[tauri::command]
fn desktop_restart(app: tauri::AppHandle) -> Result<(), String> {
    if app.state::<DesktopState>().drain.lock().expect("drain poisoned")
        .as_ref().is_some_and(|drain| drain.receiver.borrow().is_none()) {
        return Err(maintenance_wait::PENDING.into());
    }
    if let Some(root) = &app.state::<DataDirectory>().instance_root {
        portable::write_json(
            &root.join("maintenance/restart.json"),
            &json!({"restart":true}),
        )?;
        app.exit(0);
    } else {
        app.restart();
    }
    Ok(())
}

#[tauri::command]
fn desktop_runtime_status(state: tauri::State<'_, DesktopState>) -> RuntimeStatus {
    state
        .status
        .lock()
        .expect("desktop status poisoned")
        .clone()
}

fn server_executable(resource_dir: &Path) -> PathBuf {
    if let Some(value) = std::env::var_os("TS_DESKTOP_SERVER_BINARY") {
        return PathBuf::from(value);
    }
    let name = if cfg!(windows) {
        "trailsnap-server.exe"
    } else {
        "trailsnap-server"
    };
    resource_dir.join("server").join(name)
}

fn prepare_data_dir(_app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let root = _app.state::<DataDirectory>().root();
    let data_dir = root.join("data");
    fs::create_dir_all(root.join("logs"))
        .and_then(|_| fs::create_dir_all(&data_dir))
        .map_err(|error| format!("无法创建桌面数据目录：{error}"))?;
    let env_file = data_dir.join(".env");
    if !env_file.exists() {
        fs::write(
            &env_file,
            concat!(
                "# TrailSnap Desktop uses SQLite in this data directory.\n",
                "TS_DESKTOP=1\n",
            ),
        )
        .map_err(|error| format!("无法创建桌面配置：{error}"))?;
    }
    Ok(data_dir)
}

fn log_file(path: PathBuf) -> Result<std::fs::File, String> {
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|error| format!("无法打开日志文件：{error}"))
}

fn update_status(app: &tauri::AppHandle, next: RuntimeStatus) {
    if next.phase == "failed" && std::env::var("TS_DESKTOP_VERIFY").as_deref() == Ok("1") {
        if let Some(root) = &app.state::<DataDirectory>().instance_root {
            let _ = portable::write_json(
                &root.join("maintenance/validation-error.json"),
                &json!({"nonce":std::env::var("TS_UPDATE_NONCE").unwrap_or_default(), "error":next.message}),
            );
        }
    }
    let state = app.state::<DesktopState>();
    *state.status.lock().expect("desktop status poisoned") = next.clone();
    let _ = app.emit("desktop-runtime-status", next);
}

fn spawn_server(app: tauri::AppHandle, ai_gateway_port: u16) -> Result<(), String> {
    spawn_server_attempt(app, ai_gateway_port, 0)
}

fn spawn_server_attempt(app: tauri::AppHandle, ai_gateway_port: u16, attempt: usize) -> Result<(), String> {
    let port = app.state::<DataDirectory>().server_port(attempt > 0)?;
    let api_url = format!("http://127.0.0.1:{port}");
    update_status(
        &app,
        RuntimeStatus {
            api_url: api_url.clone(),
            session_secret: String::new(),
            phase: "starting".into(),
            message: Some("正在启动本地服务".into()),
            ready: false,
            ..Default::default()
        },
    );

    let resource_dir = app
        .path()
        .resource_dir()
        .map_err(|error| format!("无法定位安装资源：{error}"))?;
    let executable = server_executable(&resource_dir);
    if !executable.is_file() {
        return Err(format!("找不到后端程序：{}", executable.display()));
    }
    let data_dir = prepare_data_dir(&app)?;
    let log_dir = data_dir
        .parent()
        .expect("data directory has parent")
        .join("logs");
    let stdout = log_file(log_dir.join("server.log"))?;
    let stderr = log_file(log_dir.join("server.err.log"))?;
    let database_url = format!(
        "sqlite:///{}",
        data_dir
            .join("trailsnap.sqlite")
            .to_string_lossy()
            .replace('\\', "/")
    );
    let railway_database_url = format!(
        "sqlite:///{}",
        data_dir
            .join("railway.sqlite")
            .to_string_lossy()
            .replace('\\', "/")
    );

    let mut command = Command::new(&executable);
    let startup_error = app
        .state::<DataDirectory>()
        .root()
        .join("startup-error.json");
    let _ = fs::remove_file(&startup_error);
    let nonce =
        std::env::var("TS_UPDATE_NONCE").unwrap_or_else(|_| uuid::Uuid::new_v4().to_string());
    command
        .args([
            "--port",
            &port.to_string(),
            "--parent-pid",
            &std::process::id().to_string(),
        ])
        .current_dir(&data_dir)
        .env("TS_DATA_DIR", &data_dir)
        .env("TS_DESKTOP", "1")
        .env("TS_DESKTOP_BUNDLED_AI", "1")
        .env("LOG_DIR", &log_dir)
        .env("TS_DESKTOP_START_NONCE", &nonce)
        .env("TS_DB_URL", database_url)
        .env("RAILWAY_DB_URL", railway_database_url)
        .env(
            "TS_DESKTOP_AI_GATEWAY",
            format!("http://127.0.0.1:{ai_gateway_port}"),
        )
        .env(
            "TS_AI_API_URL",
            format!("http://127.0.0.1:{ai_gateway_port}"),
        )
        .env("AI_API_URL", format!("http://127.0.0.1:{ai_gateway_port}"))
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr));
    #[cfg(windows)]
    command.creation_flags(0x08000000); // CREATE_NO_WINDOW
    let child = command
        .spawn()
        .map_err(|error| format!("启动本地服务失败：{error}"))?;
    *app.state::<DesktopState>()
        .child
        .lock()
        .expect("desktop child poisoned") = Some(child);

    tauri::async_runtime::spawn(async move {
        // On Windows a refused localhost connection can take about a second.
        // Bound connection attempts separately from the health response timeout.
        let client = reqwest::Client::builder()
            .no_proxy()
            .connect_timeout(Duration::from_millis(100))
            .build()
            .expect("desktop health client");
        let health_url = format!("{api_url}/health-check");
        let started = Instant::now();
        loop {
            let exited = {
                let state = app.state::<DesktopState>();
                let mut child = state.child.lock().expect("desktop child poisoned");
                child
                    .as_mut()
                    .and_then(|child| child.try_wait().ok().flatten())
            };
            if let Some(exit) = exited {
                let details: Option<Value> = portable::read_json(&startup_error).ok();
                let code = details.as_ref().and_then(|v| v["code"].as_str());
                if data_directory::retry_port_start(app.state::<DataDirectory>().fixed_port(), attempt, code) {
                    if let Err(message) = spawn_server_attempt(app.clone(), ai_gateway_port, attempt + 1) {
                        update_status(&app, RuntimeStatus { phase: "failed".into(), message: Some(message), ..Default::default() });
                    }
                    break;
                }
                let message = details.as_ref().and_then(|v|v["message"].as_str()).map(str::to_string)
                    .unwrap_or_else(||format!("本地服务已退出（{exit}）。请检查磁盘空间、写入权限和日志：{}。数据目录不会自动切换。", log_dir.display()));
                if matches!(code, Some("port_bind_failed" | "port_listener_failed")) {
                    app.state::<DataDirectory>().mark_port_error(message.clone());
                }
                update_status(
                    &app,
                    RuntimeStatus {
                        api_url,
                        session_secret: String::new(),
                        phase: "failed".into(),
                        message: Some(message),
                        ready: false,
                        ..Default::default()
                    },
                );
                break;
            }
            if started.elapsed()
                > Duration::from_secs(if std::env::var_os("TS_INSTANCE_ROOT").is_some() {
                    30 * 60
                } else {
                    60
                })
            {
                update_status(
                    &app,
                    RuntimeStatus {
                        api_url,
                        session_secret: String::new(),
                        phase: "failed".into(),
                        message: Some("等待本地服务启动超时，请检查日志".into()),
                        ready: false,
                        ..Default::default()
                    },
                );
                break;
            }
            if let Ok(response) = client
                .get(&health_url)
                .timeout(Duration::from_millis(1200))
                .send()
                .await
            {
                if response.status().is_success() {
                    let secret_path = data_dir.join("desktop_session.secret");
                    let session_secret = fs::read_to_string(&secret_path).unwrap_or_default();
                    if !session_secret.is_empty() {
                        let identity = client
                            .get(format!("{api_url}/api/system/desktop/runtime"))
                            // A migration proof can hash copied media for much
                            // longer than 30s. Keep this request alive instead of
                            // repeatedly starting verification after disconnects.
                            .timeout(Duration::from_secs(if std::env::var("TS_DESKTOP_VERIFY").as_deref() == Ok("1") {
                                30 * 60
                            } else {
                                30
                            }))
                            .header("X-TrailSnap-Desktop-Secret", &session_secret)
                            .send()
                            .await;
                        let valid = if let Ok(response) = identity {
                            response.json::<Value>().await.ok().is_some_and(|v| {
                                v["code"] == 0
                                    && v["data"]["nonce"] == nonce
                                    && v["data"]["verified"] == true
                            })
                        } else {
                            false
                        };
                        if !valid {
                            tokio::time::sleep(Duration::from_millis(100)).await;
                            continue;
                        }
                        if let Err(message) = app.state::<DataDirectory>().commit_server_port(port) {
                            update_status(&app, RuntimeStatus { phase: "failed".into(), message: Some(message), ..Default::default() });
                            break;
                        }
                        if std::env::var("TS_DESKTOP_VERIFY").as_deref() == Ok("1") {
                            if let Some(root) = &app.state::<DataDirectory>().instance_root {
                                let _ = portable::write_json(
                                    &root.join("maintenance/validated.json"),
                                    &json!({"nonce":nonce,"verified":true}),
                                );
                            }
                        }
                        let _ = fs::remove_file(secret_path);
                        if std::env::var("TS_DESKTOP_VERIFY").as_deref() != Ok("1") {
                            if let Some(root) = &app.state::<DataDirectory>().instance_root {
                                let _ = portable::write_json(&root.join("maintenance/runtime-ready.json"),
                                    &json!({"pid": std::process::id(), "verified": true}));
                            }
                        }
                        // Old stable launchers can apply the full update but do not know
                        // how to retire extension files. Finish that migration only after
                        // normal readiness and an actual bundled-AI startup proof.
                        if std::env::var("TS_DESKTOP_VERIFY").as_deref() != Ok("1")
                            && std::env::var("TS_LAUNCHER_BUNDLED_AI").as_deref() != Ok("1") {
                            let data = app.state::<DataDirectory>().root();
                            if data.join("ai-extensions/core-ai").exists() {
                                let gateway = app.state::<AIGateway>().inner().clone();
                                tauri::async_runtime::spawn(async move {
                                    if gateway.verify_runtime().await.is_ok() {
                                        let _ = tauri::async_runtime::spawn_blocking(move || legacy_ai::cleanup_legacy_ai(&data)).await;
                                    }
                                });
                            }
                        }
                        update_status(
                            &app,
                            RuntimeStatus {
                                api_url,
                                session_secret,
                                phase: "ready".into(),
                                message: None,
                                ready: true,
                                ..Default::default()
                            },
                        );
                        break;
                    }
                }
            }
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    });
    Ok(())
}

fn stop_server(app: &tauri::AppHandle) {
    let state = app.state::<DesktopState>();
    let Some(mut child) = state.child.lock().expect("desktop child poisoned").take() else {
        return;
    };
    stop_child_process_tree(&mut child);
}

fn stop_child_process_tree(child: &mut Child) {
    #[cfg(windows)]
    {
        let result = Command::new("taskkill")
            .args(["/pid", &child.id().to_string(), "/t", "/f"])
            .creation_flags(0x08000000)
            .output();
        match result {
            Ok(output) if output.status.success() => {}
            result => {
                match result {
                    Ok(output) => eprintln!(
                        "Failed to stop child process tree (PID {}): {} {}",
                        child.id(), output.status, String::from_utf8_lossy(&output.stderr)
                    ),
                    Err(error) => eprintln!(
                        "Failed to run taskkill for child PID {}: {error}", child.id()
                    ),
                }
                // For the backend, its Job Object also reaps descendants.
                if let Err(error) = child.kill() {
                    eprintln!("Failed to kill child PID {}: {error}", child.id());
                    return;
                }
            }
        }
    }
    #[cfg(not(windows))]
    {
        if let Err(error) = child.kill() {
            eprintln!("Failed to kill child PID {}: {error}", child.id());
            return;
        }
    }
    if let Err(error) = child.wait() {
        eprintln!("Failed to reap child PID {}: {error}", child.id());
    }
}

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    if std::env::var("TS_DESKTOP_TEST_READONLY").as_deref() == Ok("1") {
        std::env::set_var("TS_DESKTOP_VERIFY", "1");
    }
    // Derive the installation from the actual binary, never TS_INSTANCE_ROOT.
    if let Ok(executable) = std::env::current_exe() {
        if let Ok(root) = portable::instance_root_for_executable(&executable) {
            if root.join("TrailSnap.exe").is_file() {
                if std::env::var_os("TS_LAUNCHER_LEASE_TOKEN").is_none() {
                    let mut command = Command::new(root.join("TrailSnap.exe"));
                    #[cfg(windows)]
                    command.creation_flags(0x08000000);
                    let _ = command.spawn();
                    return;
                }
                std::env::set_var("TS_INSTANCE_ROOT", &root);
            } else {
                std::env::remove_var("TS_INSTANCE_ROOT");
                std::env::remove_var("TS_DESKTOP_PORTABLE");
            }
        }
    }
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(DesktopState::default())
        .manage(update_manager::UpdateState::default())
        .manage(installed_updates::InstalledUpdateState::default())
        .manage(ai_runtime::RuntimeState::default())
        .invoke_handler(tauri::generate_handler![
            desktop_runtime_status,
            ai_runtime::desktop_ai_runtime_status,
            ai_runtime::desktop_ai_runtime_download,
            ai_runtime::desktop_ai_runtime_auto,
            ai_runtime::desktop_ai_runtime_select,
            data_directory::desktop_port_config,
            data_directory::desktop_set_port,
            desktop_restart_for_port,
            desktop_data_directory,
            desktop_set_data_directory,
            desktop_open_data_directory,
            desktop_open_instance_directory,
            desktop_migration_preview,
            import_flow::desktop_legacy_discovery,
            import_flow::desktop_dismiss_legacy,
            import_flow::desktop_import_space,
            import_flow::desktop_resume_import,
            import_flow::desktop_cleanup_import,
            import_flow::desktop_open_previous_library,
            import_flow::desktop_open_linked_library,
            desktop_convert_portable,
            desktop_prepare_migration,
            desktop_cancel_migration,
            desktop_safe_exit,
            desktop_wait_for_drain,
            desktop_prepare_update,
            desktop_restart,
            update_manager::desktop_update_check,
            update_manager::desktop_update_download,
            update_manager::desktop_update_status,
            update_manager::desktop_update_apply,
            installed_updates::desktop_installed_update_check,
            installed_updates::desktop_installed_update_download,
            installed_updates::desktop_installed_update_install,
            desktop_reveal_photo,
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            let directory = DataDirectory::load(&handle).map_err(std::io::Error::other)?;
            app.manage(directory);
            if let Some(root) = &app.state::<DataDirectory>().instance_root {
                let instance = portable::load_instance(root).map_err(std::io::Error::other)?;
                std::env::set_var("TS_DESKTOP_PORTABLE", "1");
                std::env::set_var("TS_DESKTOP_INSTANCE_ID", &instance.instance_id);
                std::env::set_var("TRAILSNAP_INSTANCE_NAME", &instance.display_name);
            }
            let directory_root = app.state::<DataDirectory>().root();
            if let Some(initial_app_root) = directory_root.parent() {
                std::env::set_var("TS_DESKTOP_ROOT", initial_app_root);
            }
            #[cfg(windows)] {
                let runtime = app.path().resource_dir()?.join("webview-runtime");
                if runtime.join("msedgewebview2.exe").is_file() {
                    std::env::set_var("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", runtime);
                }
            }
            let mut window = tauri::WebviewWindowBuilder::from_config(app.handle(), &app.config().app.windows[0])?;
            #[cfg(windows)] { window = window.data_directory(portable::webview_directory(&directory_root).map_err(std::io::Error::other)?); }
            if std::env::var("TS_DESKTOP_VERIFY").as_deref() == Ok("1") || std::env::var("TS_DESKTOP_TEST_HEADLESS").as_deref() == Ok("1") { window = window.visible(false); }
            // Launch AIGateway and the Python API sidecar in parallel BEFORE
            // blocking the main thread on cold WebView2 controller creation.
            tauri::async_runtime::spawn(async move {
                let result = async {
                    if let Some(target) = handle.state::<DataDirectory>().pending() {
                        let authorized = handle.state::<DataDirectory>().consume_migration_authorization()?;
                        if !authorized {
                            handle.state::<DataDirectory>().finish_migration(Err("上次退出未完成安全准备。请重新保存目录，并使用“安全重启并迁移”等待上传和任务结束。".into()))?;
                        } else {
                            let state = handle.state::<DesktopState>();
                            state.migration_cancelled.store(false, Ordering::SeqCst);
                            let cancelled_flag = state.migration_cancelled.clone();
                            let migration_slot = state.migration_child.clone();
                            update_status(
                                &handle,
                                RuntimeStatus {
                                    phase: "migrating".into(),
                                    message: Some("正在迁移数据目录，请勿关闭行影集".into()),
                                    cancellable: true,
                                    ..Default::default()
                                },
                            );
                            let source = handle.state::<DataDirectory>().root();
                            let resource_dir = handle
                                .path()
                                .resource_dir()
                                .map_err(|err| err.to_string())?;
                            let executable = server_executable(&resource_dir);
                            let progress_handle = handle.clone();
                            let migrated = tauri::async_runtime::spawn_blocking(move || {
                                let mut command = Command::new(executable);
                                command
                                    .arg("--migrate-data")
                                    .arg(source)
                                    .arg(target)
                                    .arg("--parent-pid")
                                    .arg(std::process::id().to_string())
                                    .env("PYTHONIOENCODING", "utf-8")
                                    .env("TS_MIGRATION_PROGRESS", "1")
                                    .stdin(Stdio::null())
                                    .stdout(Stdio::null())
                                    .stderr(Stdio::piped());
                                #[cfg(windows)]
                                command.creation_flags(0x08000000);
                                let mut child = command
                                    .spawn()
                                    .map_err(|err| format!("无法启动数据迁移：{err}"))?;
                                let stderr = child
                                    .stderr
                                    .take()
                                    .ok_or_else(|| "无法读取数据迁移进度流".to_string())?;
                                *migration_slot.lock().expect("migration child poisoned") =
                                    Some(child);
                                let mut error_lines = String::new();
                                let mut owned_staging: Option<PathBuf> = None;
                                for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                                    if let Ok(payload) = serde_json::from_str::<Value>(&line) {
                                        if payload["migrationProgress"] == true {
                                            if let Some(dir) = payload["staging"].as_str() {
                                                owned_staging = Some(PathBuf::from(dir));
                                            }
                                            let stage = payload["stage"]
                                                .as_str()
                                                .unwrap_or("copying")
                                                .to_string();
                                            let progress = MigrationProgress {
                                                stage: stage.clone(),
                                                completed: payload["completed"]
                                                    .as_u64()
                                                    .unwrap_or(0),
                                                total: payload["total"].as_u64().unwrap_or(0),
                                                bytes_done: payload["bytesDone"]
                                                    .as_u64()
                                                    .unwrap_or(0),
                                                bytes_total: payload["bytesTotal"]
                                                    .as_u64()
                                                    .unwrap_or(0),
                                            };
                                            let is_cancelled =
                                                cancelled_flag.load(Ordering::SeqCst);
                                            update_status(
                                                &progress_handle,
                                                RuntimeStatus {
                                                    phase: "migrating".into(),
                                                    message: Some(if is_cancelled {
                                                        "正在取消搬迁并清理临时文件…".into()
                                                    } else {
                                                        migration_stage_message(&stage).into()
                                                    }),
                                                    migration_progress: Some(progress),
                                                    cancellable: !is_cancelled,
                                                    ..Default::default()
                                                },
                                            );
                                            continue;
                                        }
                                    }
                                    if !error_lines.is_empty() {
                                        error_lines.push('\n');
                                    }
                                    error_lines.push_str(&line);
                                }
                                let mut child = migration_slot
                                    .lock()
                                    .expect("migration child poisoned")
                                    .take()
                                    .ok_or_else(|| "数据迁移子进程状态丢失".to_string())?;
                                let status =
                                    child.wait().map_err(|err| format!("等待数据迁移结束失败：{err}"))?;
                                let cancelled = cancelled_flag.load(Ordering::SeqCst);
                                if (!status.success() || cancelled) && owned_staging.is_some() {
                                    if let Some(staging) = &owned_staging {
                                        cleanup_owned_staging(staging);
                                    }
                                }
                                Ok::<Result<(), String>, String>(resolve_migration_outcome(
                                    status.success(),
                                    &status.to_string(),
                                    &error_lines,
                                    cancelled,
                                ))
                            })
                            .await
                            .map_err(|err| err.to_string())??;
                            handle.state::<DataDirectory>().finish_migration(migrated)?;
                        }
                    }
                    let data_dir = prepare_data_dir(&handle)?;
                    let app_root = data_dir
                        .parent()
                        .expect("data directory has parent")
                        .to_path_buf();
                    let resource_dir = handle.path().resource_dir().map_err(|e| e.to_string())?;
                    let gateway = AIGateway::new(resource_dir, app_root, std::process::id());
                    handle.manage(gateway.clone());
                    let gateway_port = gateway.listen().await?;
                    if std::env::var("TS_DESKTOP_VERIFY").as_deref() == Ok("1") {
                        gateway.verify_runtime().await?;
                        gateway.stop_sidecar();
                    }
                    spawn_server(handle.clone(), gateway_port)
                }
                .await;
                if let Err(message) = result {
                    update_status(
                        &handle,
                        RuntimeStatus {
                            api_url: String::new(),
                            session_secret: String::new(),
                            phase: "failed".into(),
                            message: Some(message),
                            ready: false,
                            ..Default::default()
                        },
                    );
                }
            });
            window.build()?;
            Ok(())
        })
        .build(tauri::generate_context!());
    let app = match app {
        Ok(app) => app,
        Err(error) => {
            eprintln!("行影集启动失败：{error}");
            #[cfg(windows)]
            unsafe {
                #[link(name = "user32")]
                unsafe extern "system" {
                    fn MessageBoxW(
                        h: *mut std::ffi::c_void,
                        text: *const u16,
                        title: *const u16,
                        flags: u32,
                    ) -> i32;
                }
                let text: Vec<u16> = format!("行影集启动失败：{error}")
                    .encode_utf16()
                    .chain(Some(0))
                    .collect();
                let title: Vec<u16> = "行影集".encode_utf16().chain(Some(0)).collect();
                MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), 0x10);
            }
            return;
        }
    };

    app.run(|app, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            let _ = desktop_cancel_migration(app.clone());
            if let Some(gateway) = app.try_state::<AIGateway>() {
                gateway.stop_sidecar();
            }
            stop_server(app);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolve_migration_outcome_never_returns_empty_error_on_signal_or_cancel() {
        assert!(resolve_migration_outcome(true, "exit status: 0", "", false).is_ok());
        let cancelled = resolve_migration_outcome(false, "signal: 15", "", true).unwrap_err();
        assert!(cancelled.contains("已取消"));
        let killed = resolve_migration_outcome(false, "signal: 15", "   ", false).unwrap_err();
        assert!(!killed.is_empty());
        assert!(killed.contains("logs/migration.log"));
        let explicit =
            resolve_migration_outcome(false, "exit status: 1", "数据迁移失败：空间不足\n", false)
                .unwrap_err();
        assert_eq!(explicit, "数据迁移失败：空间不足");
    }

    #[test]
    fn cleanup_owned_staging_removes_only_migration_temp_dir() {
        let root = std::env::temp_dir().join(format!("trailsnap-staging-{}", uuid::Uuid::new_v4()));
        let staging = root.join(".trailsnap-migration-abc123");
        let keep = root.join("TrailSnap库");
        fs::create_dir_all(&staging).unwrap();
        fs::write(staging.join("partial.bin"), b"123").unwrap();
        fs::create_dir_all(&keep).unwrap();
        fs::write(keep.join("keep.txt"), b"keep").unwrap();

        cleanup_owned_staging(&keep);
        assert!(keep.join("keep.txt").is_file());

        cleanup_owned_staging(&staging);
        assert!(!staging.exists());
        fs::remove_dir_all(root).unwrap();
    }
}
