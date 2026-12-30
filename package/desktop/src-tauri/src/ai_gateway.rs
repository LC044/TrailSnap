use crate::{llama_runtime, ai_runtime};
use axum::{
    body::{to_bytes, Body},
    extract::State,
    http::{HeaderMap, Method, StatusCode, Uri},
    response::Response,
    routing::any,
    Router,
};
use futures_util::StreamExt;
use serde_json::{json, Value};
use std::{
    fs::{self, OpenOptions},
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use tokio::sync::Mutex as AsyncMutex;

#[derive(Debug)]
struct RequestGuard(Arc<Mutex<(bool, usize)>>);
impl Drop for RequestGuard {
    fn drop(&mut self) {
        self.0.lock().expect("AI admission poisoned").1 -= 1;
    }
}

struct SwitchGuard(Arc<AtomicBool>);
impl Drop for SwitchGuard {
    fn drop(&mut self) { self.0.store(false, Ordering::SeqCst); }
}

struct SidecarProcess {
    child: Child,
    port: u16,
}

#[derive(Clone)]
pub struct AIGateway {
    resource_dir: PathBuf,
    app_root: PathBuf,
    parent_pid: u32,
    sidecar: Arc<Mutex<Option<SidecarProcess>>>,
    start_lock: Arc<AsyncMutex<()>>,
    gateway_port: Arc<Mutex<Option<u16>>>,
    last_request_at: Arc<Mutex<Option<u64>>>,
    migrating: Arc<AtomicBool>,
    admission: Arc<Mutex<(bool, usize)>>,
    switching: Arc<AtomicBool>,
}

impl AIGateway {
    pub fn runtime_root(&self) -> PathBuf { self.app_root.clone() }

    pub async fn device_status(&self) -> Result<Value, String> {
        let Some(port) = self.running_port() else {
            return Ok(json!({"backend": null, "deviceName": "尚未加载", "models": {}}));
        };
        let response: Value = reqwest::Client::builder().no_proxy().build().map_err(|e| e.to_string())?
            .get(format!("http://127.0.0.1:{port}/runtime-device"))
            .timeout(Duration::from_secs(5)).send().await.map_err(|e| e.to_string())?
            .error_for_status().map_err(|e| e.to_string())?.json().await.map_err(|e| e.to_string())?;
        if response["code"] != 0 || !response["data"].is_object() { return Err("无法读取推理设备状态".into()); }
        Ok(response["data"].clone())
    }

    pub async fn switch_runtime(&self, selection: ai_runtime::Selection) -> Result<(), String> {
        if self.switching.swap(true, Ordering::SeqCst) { return Err("正在切换 AI 设备".into()); }
        let _switch = SwitchGuard(self.switching.clone());
        {
            let mut admission = self.admission.lock().expect("AI admission poisoned");
            if admission.0 || self.migrating.load(Ordering::SeqCst) { return Err("正在准备更新或迁移，请稍后重试".into()); }
            admission.0 = true;
        }
        if let Err(error) = self.drain_for_update().await {
            self.finish_maintenance(false);
            return Err(error);
        }
        let saved = ai_runtime::save(&self.app_root, &selection);
        self.finish_maintenance(false);
        saved?;
        self.ensure_sidecar().await?;
        let actual = self.device_status().await?;
        if actual["backend"] != selection.backend {
            return Err(ai_runtime::load(&self.app_root)?.error.unwrap_or_else(|| "设备不可用，已恢复 CPU".into()));
        }
        Ok(())
    }

    pub fn new(resource_dir: PathBuf, app_root: PathBuf, parent_pid: u32) -> Self {
        Self {
            resource_dir,
            app_root,
            parent_pid,
            sidecar: Arc::new(Mutex::new(None)),
            start_lock: Arc::new(AsyncMutex::new(())),
            gateway_port: Arc::new(Mutex::new(None)),
            last_request_at: Arc::new(Mutex::new(None)),
            migrating: Arc::new(AtomicBool::new(false)),
            admission: Arc::new(Mutex::new((false, 0))),
            switching: Arc::new(AtomicBool::new(false)),
        }
    }

    pub async fn listen(&self) -> Result<u16, String> {
        let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0))
            .await
            .map_err(|error| format!("无法启动 AI Gateway：{error}"))?;
        let port = listener
            .local_addr()
            .map_err(|error| format!("无法读取 AI Gateway 端口：{error}"))?
            .port();
        *self.gateway_port.lock().expect("AI gateway port poisoned") = Some(port);
        let router = Router::new()
            .fallback(any(proxy))
            .with_state(self.clone());
        tauri::async_runtime::spawn(async move {
            if let Err(error) = axum::serve(listener, router).await {
                eprintln!("AI Gateway stopped: {error}");
            }
        });
        let idle_gateway = self.clone();
        tauri::async_runtime::spawn(async move {
            let mut timer = tokio::time::interval(Duration::from_secs(60));
            loop {
                timer.tick().await;
                if !idle_gateway.migrating.load(Ordering::SeqCst)
                    && !idle_gateway.switching.load(Ordering::SeqCst)
                    && *idle_gateway
                        .admission
                        .lock()
                        .expect("AI admission poisoned")
                        == (false, 0)
                    && idle_gateway.is_idle(Duration::from_secs(10 * 60))
                {
                    if idle_gateway.wait_for_model_downloads().await.is_ok() {
                        let admission = idle_gateway
                            .admission
                            .lock()
                            .expect("AI admission poisoned");
                        if *admission == (false, 0)
                            && idle_gateway.is_idle(Duration::from_secs(10 * 60))
                        {
                            idle_gateway.stop_sidecar();
                        }
                    }
                }
            }
        });
        Ok(port)
    }

    pub fn status(&self) -> Value {
        let mut sidecar = self.sidecar.lock().expect("AI sidecar poisoned");
        let running = sidecar
            .as_mut()
            .map(|item| item.child.try_wait().ok().flatten().is_none())
            .unwrap_or(false);
        if !running {
            *sidecar = None;
        }
        json!({
            "port": *self.gateway_port.lock().expect("AI gateway port poisoned"),
            "running": running,
            "pid": sidecar.as_ref().map(|item| item.child.id()),
            "lastRequestAt": *self.last_request_at.lock().expect("AI last request poisoned"),
        })
    }

    pub async fn verify_runtime(&self) -> Result<(), String> {
        self.ensure_sidecar().await?;
        Ok(())
    }

    pub fn stop_sidecar(&self) {
        let Some(mut sidecar) = self.sidecar.lock().expect("AI sidecar poisoned").take() else {
            return;
        };
        terminate_process_tree(&mut sidecar.child);
    }

    fn begin_request(&self) -> Result<RequestGuard, String> {
        if self.switching.load(Ordering::SeqCst) { return Err("正在切换 AI 设备，请稍后重试".into()); }
        let mut admission = self.admission.lock().expect("AI admission poisoned");
        if admission.0 {
            return Err("正在准备更新或退出，请稍后重试".into());
        }
        admission.1 += 1;
        Ok(RequestGuard(self.admission.clone()))
    }

    pub fn finish_maintenance(&self, blocked: bool) {
        self.admission.lock().expect("AI admission poisoned").0 = blocked;
    }

    pub async fn drain_for_update(&self) -> Result<(), String> {
        self.finish_maintenance(true);
        self.record_maintenance("waiting_ai_requests", None);
        loop {
            if self.admission.lock().expect("AI admission poisoned").1 == 0 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
        let _start_guard = self.start_lock.lock().await;
        self.record_maintenance("waiting_model_downloads", None);
        self.wait_for_model_downloads().await?;
        self.record_maintenance("stopping_ai_process", None);
        // Keep synchronous process waits off the async executor. Preserve
        // ownership on failure rather than treating a lost handle as stopped.
        let gateway = self.clone();
        let result = tauri::async_runtime::spawn_blocking(move || {
            gateway.stop_sidecar_checked(crate::process_shutdown::stop)
        })
        .await
        .map_err(|e| format!("停止 AI 进程失败：{e}"))?;
        if let Err(error) = result {
            self.record_maintenance("failed", Some(&error));
            return Err(format!("停止 AI 进程失败，未开始升级：{error}。请退出后使用完整安装包覆盖安装到原目录"));
        }
        self.record_maintenance("stopped", None);
        Ok(())
    }

    fn stop_sidecar_checked(
        &self,
        stop: impl FnOnce(&mut Child) -> Result<(), String>,
    ) -> Result<(), String> {
        let sidecar = self.sidecar.lock().expect("AI sidecar poisoned").take();
        if let Some(mut sidecar) = sidecar {
            if let Err(error) = stop(&mut sidecar.child) {
                *self.sidecar.lock().expect("AI sidecar poisoned") = Some(sidecar);
                return Err(error);
            }
        }
        Ok(())
    }

    pub(crate) fn record_maintenance(&self, phase: &str, error: Option<&str>) {
        let _ = crate::portable::write_json(
            &self.app_root.join("logs/desktop-maintenance.json"),
            &json!({"phase": phase, "error": error, "time": now_seconds(),
                "activeRequests": self.admission.lock().expect("AI admission poisoned").1}),
        );
    }

    async fn wait_for_model_downloads(&self) -> Result<(), String> {
        let client = reqwest::Client::builder()
            .no_proxy()
            .build()
            .map_err(|e| e.to_string())?;
        while let Some(port) = self.running_port() {
            let response: Value = client
                .get(format!("http://127.0.0.1:{port}/ai/models"))
                .timeout(Duration::from_secs(5))
                .send()
                .await
                .map_err(|e| format!("无法确认 AI 模型下载状态：{e}"))?
                .error_for_status()
                .map_err(|e| e.to_string())?
                .json()
                .await
                .map_err(|e| e.to_string())?;
            let models = response["models"]
                .as_array()
                .ok_or("无法确认 AI 模型状态，已停止应用维护")?;
            if !models.iter().any(|m| m["status"] == "downloading") {
                break;
            }
            tokio::time::sleep(Duration::from_secs(1)).await;
        }
        Ok(())
    }

    pub async fn drain_for_migration(&self) -> Result<(), String> {
        self.migrating.store(true, Ordering::SeqCst);
        self.finish_maintenance(true);
        self.record_maintenance("waiting_ai_requests", None);
        loop {
            if self.admission.lock().expect("AI admission poisoned").1 == 0 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
        let _start_guard = self.start_lock.lock().await;
        if let Some(port) = self.running_port() {
            if let Ok(client) = reqwest::Client::builder().no_proxy().build() {
                let _ = client
                    .post(format!("http://127.0.0.1:{port}/ai/models/cancel-downloads"))
                    .timeout(Duration::from_secs(2))
                    .send()
                    .await;
            }
        }
        self.record_maintenance("stopping_ai_process", None);
        let gateway = self.clone();
        let result = tauri::async_runtime::spawn_blocking(move || {
            gateway.stop_sidecar_checked(crate::process_shutdown::stop)
        })
        .await
        .map_err(|e| format!("停止 AI 进程失败：{e}"))?;
        if let Err(error) = result {
            self.record_maintenance("failed", Some(&error));
            return Err(format!("停止 AI 进程失败，未开始迁移：{error}。请完全退出后重试"));
        }
        self.record_maintenance("stopped", None);
        Ok(())
    }

    pub fn prepare_migration(&self) {
        self.migrating.store(true, Ordering::SeqCst);
    }

    async fn ensure_sidecar(&self) -> Result<u16, String> {
        if let Some(port) = self.running_port() {
            return Ok(port);
        }
        let _guard = self.start_lock.lock().await;
        if let Some(port) = self.running_port() {
            return Ok(port);
        }
        if self.admission.lock().expect("AI admission poisoned").0 {
            return Err("正在准备更新或退出，请稍后重试".into());
        }
        let cpu_executable = self.resource_dir.join("ai").join(if cfg!(windows) { "trailsnap-ai.exe" } else { "trailsnap-ai" });
        if !cpu_executable.is_file() {
            return Err("行影集程序文件不完整，请重新安装当前版本".into());
        }
        let mut selection = ai_runtime::load(&self.app_root)?;
        let mut backend = selection.backend.clone();
        let mut executable = cpu_executable.clone();
        if backend != "cpu" {
            let path = ai_runtime::installed_path(&self.app_root, &backend);
            if let Err(error) = ai_runtime::validate_runtime(&path, &backend) {
                selection.error = Some(error);
                ai_runtime::save(&self.app_root, &selection)?;
            }
            if selection.error.is_none() { executable = path.join("trailsnap-ai.exe"); }
            else { backend = "cpu".into(); }
        }
        let log_dir = self.app_root.join("logs");
        let model_dir = self.app_root.join("models");
        fs::create_dir_all(&log_dir).map_err(|error| error.to_string())?;
        fs::create_dir_all(&model_dir).map_err(|error| error.to_string())?;
        let client = reqwest::Client::builder()
            .no_proxy()
            .build()
            .map_err(|error| error.to_string())?;
        let mut last_exit = None;
        for attempt in 1..=3 {
            let port = reserve_port()?;
            let stdout = open_log(log_dir.join("ai.log"))?;
            let stderr = open_log(log_dir.join("ai.err.log"))?;
            let mut command = Command::new(&executable);
            command
                .args([
                    "--port",
                    &port.to_string(),
                    "--parent-pid",
                    &self.parent_pid.to_string(),
                ])
                .current_dir(&self.app_root)
                .env("MODEL_PATH", &model_dir)
                .env("AI_CONFIG_PATH", self.app_root.join("ai-config.json"))
                .env("TS_AI_LOG_DIR", &log_dir)
                .env("TS_AI_BACKEND", &backend)
                .env("OPENVINO_DEVICE", &selection.device)
                .stdin(Stdio::null())
                .stdout(Stdio::from(stdout))
                .stderr(Stdio::from(stderr));
            if std::env::var("TS_DESKTOP_VERIFY").as_deref() == Ok("1") {
                command.env("TS_AI_SKIP_AUTO_DOWNLOAD", "1");
            }
            if let Some(directory) = llama_runtime::managed_runtime_dir() {
                command.env("TS_LLAMA_RUNTIME_DIR", directory);
            }
            if let Some(llama_server) = llama_runtime::find_llama_server() {
                command.env("LLAMA_SERVER_PATH", llama_server);
            }
            #[cfg(windows)]
            command.creation_flags(0x08000000);
            let mut child = match command.spawn() {
                Ok(child) => child,
                Err(error) if backend != "cpu" => {
                    selection.error = Some(format!("启动加速运行时失败，已恢复 CPU：{error}"));
                    ai_runtime::save(&self.app_root, &selection)?;
                    backend = "cpu".into(); executable = cpu_executable.clone();
                    continue;
                },
                Err(error) => return Err(format!("启动 AI Sidecar 失败：{error}")),
            };
            let health_url = format!("http://127.0.0.1:{port}/health-check");
            let started = std::time::Instant::now();
            loop {
                if let Some(status) = child.try_wait().map_err(|error| error.to_string())? {
                    last_exit = Some(status);
                    break;
                }
                if started.elapsed() > Duration::from_secs(90) {
                    terminate_process_tree(&mut child);
                    if backend != "cpu" { break; }
                    return Err("等待 AI Sidecar 启动超时，请检查 ai.err.log".into());
                }
                if let Ok(response) = client
                    .get(&health_url)
                    .timeout(Duration::from_millis(1500))
                    .send()
                    .await
                {
                    if response.status().is_success() {
                        if backend != "cpu" {
                            let probe = client.get(format!("http://127.0.0.1:{port}/runtime-device"))
                                .timeout(Duration::from_secs(5)).send().await;
                            let envelope = match probe {
                                Ok(response) => response.json::<Value>().await.unwrap_or(Value::Null),
                                Err(_) => Value::Null,
                            };
                            let actual = &envelope["data"];
                            if actual["backend"] != backend {
                                selection.error = Some(format!("加速设备验证失败，已恢复 CPU：{}", actual["error"].as_str().unwrap_or("无法读取设备状态")));
                                terminate_process_tree(&mut child);
                                break;
                            }
                        }
                        *self.sidecar.lock().expect("AI sidecar poisoned") = Some(SidecarProcess {
                            child,
                            port,
                        });
                        *self
                            .last_request_at
                            .lock()
                            .expect("AI last request poisoned") = Some(now_seconds());
                        return Ok(port);
                    }
                }
                tokio::time::sleep(Duration::from_millis(400)).await;
            }
            if backend != "cpu" {
                selection.error.get_or_insert_with(|| "加速运行时启动失败，已恢复 CPU，请检查 ai.err.log".into());
                ai_runtime::save(&self.app_root, &selection)?;
                backend = "cpu".into(); executable = cpu_executable.clone();
            }
            if attempt < 3 {
                tokio::time::sleep(Duration::from_millis(250)).await;
            }
        }
        Err(format!(
            "AI Sidecar 提前退出（已重试）：{}，请检查 ai.err.log",
            last_exit
                .map(|status| status.to_string())
                .unwrap_or_else(|| "未知状态".into())
        ))
    }

    fn running_port(&self) -> Option<u16> {
        let mut sidecar = self.sidecar.lock().expect("AI sidecar poisoned");
        let running = sidecar
            .as_mut()
            .map(|item| item.child.try_wait().ok().flatten().is_none())
            .unwrap_or(false);
        if running {
            sidecar.as_ref().map(|item| item.port)
        } else {
            *sidecar = None;
            None
        }
    }

    fn is_idle(&self, timeout: Duration) -> bool {
        let last = *self
            .last_request_at
            .lock()
            .expect("AI last request poisoned");
        self.running_port().is_some()
            && last
                .map(|value| now_seconds().saturating_sub(value) >= timeout.as_secs())
                .unwrap_or(false)
    }
}

#[derive(Debug)]
struct GatewayError {
    status: StatusCode,
    message: String,
}

impl GatewayError {
    fn unavailable(message: impl Into<String>) -> Self {
        Self {
            status: StatusCode::SERVICE_UNAVAILABLE,
            message: message.into(),
        }
    }

    fn body_read(error: axum::Error) -> Self {
        let detail = error.to_string();
        let status = if detail.to_ascii_lowercase().contains("length limit exceeded") {
            StatusCode::PAYLOAD_TOO_LARGE
        } else {
            StatusCode::BAD_REQUEST
        };
        Self {
            status,
            message: format!("读取 AI 请求失败：{detail}"),
        }
    }
}

impl From<String> for GatewayError {
    fn from(message: String) -> Self {
        Self::unavailable(message)
    }
}

async fn proxy(
    State(gateway): State<AIGateway>,
    method: Method,
    uri: Uri,
    headers: HeaderMap,
    body: Body,
) -> Response {
    match proxy_inner(&gateway, method, uri, headers, body).await {
        Ok(response) => response,
        Err(error) => json_error(error.status, &error.message),
    }
}

async fn proxy_inner(
    gateway: &AIGateway,
    method: Method,
    uri: Uri,
    headers: HeaderMap,
    body: Body,
) -> Result<Response, GatewayError> {
    // Observing maintenance must not start a sidecar or join the requests being
    // drained. Only this exact read-only endpoint may bypass admission.
    let maintenance = gateway.admission.lock().expect("AI admission poisoned").0;
    if method == Method::GET && uri.path() == "/ai/models" && maintenance {
        let mut snapshot = json!({ "models": [], "tasks": {} });
        if let Some(port) = gateway.running_port() {
            let response = reqwest::Client::builder()
                .no_proxy()
                .build()
                .map_err(|e| GatewayError::unavailable(e.to_string()))?
                .get(format!("http://127.0.0.1:{port}/ai/models"))
                .timeout(Duration::from_secs(5))
                .send()
                .await;
            if let Ok(response) = response {
                if response.status().is_success() {
                    if let Ok(value) = response.json::<Value>().await {
                        if value.is_object() {
                            snapshot = value;
                        }
                    }
                }
            }
        }
        snapshot["maintenance"] = json!(true);
        return Ok(Response::builder()
            .header("content-type", "application/json")
            .body(Body::from(snapshot.to_string()))
            .expect("valid model status response"));
    }
    let guard = gateway.begin_request()?;
    let photo_request = uri.path() == "/photo/analyze";
    let model_download = uri.path().ends_with("/download")
        && (uri.path().starts_with("/ai/models/llm-") || uri.path().starts_with("/ai/models/vision-"));
    if method == Method::POST && (photo_request || uri.path().starts_with("/v1/") || model_download) {
        let _lock = gateway.start_lock.lock().await;
        let selection = ai_runtime::load(&gateway.app_root)?;
        let text_model = if photo_request {
            false
        } else if model_download {
            uri.path() == "/ai/models/llm-minicpm-1b-q4/download"
        } else {
            fs::read(gateway.app_root.join("ai-config.json")).ok()
                .and_then(|data| serde_json::from_slice::<Value>(&data).ok())
                .is_some_and(|config| {
                    config.pointer("/selections/llm").and_then(Value::as_str) == Some("llm-minicpm-1b-q4")
                })
        };
        let npu = cfg!(all(target_os = "windows", target_arch = "x86_64"))
            && text_model
            && selection.backend == "openvino"
            && selection.device.split('.').next() == Some("NPU")
            && selection.error.is_none();
        llama_runtime::install(npu).await?;
    }
    let port = gateway.ensure_sidecar().await?;
    *gateway
        .last_request_at
        .lock()
        .expect("AI last request poisoned") = Some(now_seconds());
    let url = format!(
        "http://127.0.0.1:{port}{}",
        uri.path_and_query()
            .map(|value| value.as_str())
            .unwrap_or("/")
    );
    let bytes = to_bytes(body, 128 * 1024 * 1024)
        .await
        .map_err(GatewayError::body_read)?;
    let client = reqwest::Client::builder()
        .no_proxy()
        .build()
        .map_err(|error| GatewayError::unavailable(error.to_string()))?;
    let mut request = client.request(
        reqwest::Method::from_bytes(method.as_str().as_bytes())
            .map_err(|error| GatewayError::unavailable(error.to_string()))?,
        url,
    );
    for (name, value) in headers.iter() {
        if name != "host" && !is_hop_by_hop(name.as_str(), &headers) {
            request = request.header(name, value);
        }
    }
    let upstream = request
        .body(bytes)
        .send()
        .await
        .map_err(|error| GatewayError::unavailable(format!("AI Sidecar 请求失败：{error}")))?;
    forward_response_tracked(upstream, Some(guard)).map_err(GatewayError::unavailable)
}

fn is_hop_by_hop(name: &str, headers: &HeaderMap) -> bool {
    matches!(
        name,
        "connection"
            | "keep-alive"
            | "proxy-authenticate"
            | "proxy-authorization"
            | "te"
            | "trailer"
            | "transfer-encoding"
            | "upgrade"
            | "content-length"
    ) || headers.get_all("connection").iter().any(|value| {
        value
            .to_str()
            .map(|value| {
                value
                    .split(',')
                    .any(|token| token.trim().eq_ignore_ascii_case(name))
            })
            .unwrap_or(false)
    })
}

#[cfg(test)]
fn forward_response(upstream: reqwest::Response) -> Result<Response, String> {
    forward_response_tracked(upstream, None)
}

fn forward_response_tracked(
    upstream: reqwest::Response,
    guard: Option<RequestGuard>,
) -> Result<Response, String> {
    let status = upstream.status();
    let upstream_headers = upstream.headers().clone();
    let mut response = Response::builder().status(status.as_u16());
    for (name, value) in upstream_headers.iter() {
        if !is_hop_by_hop(name.as_str(), &upstream_headers) {
            response = response.header(name, value);
        }
    }
    response
        // SSE must reach the caller as it arrives. Hyper generates framing for
        // this connection; forwarding upstream Transfer-Encoding breaks it.
        .body(Body::from_stream(futures_util::stream::unfold(
            (Box::pin(upstream.bytes_stream()), guard),
            |(mut stream, guard)| async move {
                stream.next().await.map(|chunk| (chunk, (stream, guard)))
            },
        )))
        .map_err(|error| error.to_string())
}

fn json_error(status: StatusCode, message: &str) -> Response {
    Response::builder()
        .status(status)
        .header("content-type", "application/json; charset=utf-8")
        .body(Body::from(
            json!({ "detail": message }).to_string(),
        ))
        .expect("valid AI gateway error response")
}

fn open_log(path: PathBuf) -> Result<std::fs::File, String> {
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|error| format!("无法打开 AI 日志：{error}"))
}

fn reserve_port() -> Result<u16, String> {
    std::net::TcpListener::bind(("127.0.0.1", 0))
        .and_then(|listener| listener.local_addr())
        .map(|address| address.port())
        .map_err(|error| format!("无法分配 AI Sidecar 端口：{error}"))
}

fn terminate_process_tree(child: &mut Child) {
    crate::stop_child_process_tree(child);
}

fn now_seconds() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(test)]
mod tests {
    use super::*;
    use axum::routing::get;
    use futures_util::StreamExt;

    #[test]
    fn switching_blocks_requests_until_new_device_is_validated() {
        let gateway = AIGateway::new(PathBuf::new(), PathBuf::new(), std::process::id());
        assert!(gateway.begin_request().is_ok());
        gateway.switching.store(true, Ordering::SeqCst);
        let switch = SwitchGuard(gateway.switching.clone());
        assert!(gateway.begin_request().unwrap_err().contains("切换 AI 设备"));
        drop(switch);
        assert!(gateway.begin_request().is_ok());
    }

    #[tokio::test]
    async fn rejected_switch_during_maintenance_keeps_admission_closed() {
        let gateway = AIGateway::new(PathBuf::new(), PathBuf::new(), std::process::id());
        gateway.finish_maintenance(true);
        assert!(gateway.switch_runtime(ai_runtime::Selection::default()).await.is_err());
        assert!(!gateway.switching.load(Ordering::SeqCst));
        assert!(gateway.begin_request().is_err());
    }

    #[tokio::test]
    async fn forwards_sse_before_upstream_finishes_without_hop_headers() {
        let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0))
            .await
            .unwrap();
        let address = listener.local_addr().unwrap();
        let app = Router::new().fallback(any(|| async {
            let stream =
                futures_util::stream::once(async { Ok::<_, std::io::Error>("data: first\n\n") })
                    .chain(futures_util::stream::pending());
            Response::builder()
                .header("content-type", "text/event-stream")
                .header("connection", "keep-alive, x-private")
                .header("x-private", "internal")
                .body(Body::from_stream(stream))
                .unwrap()
        }));
        let server = tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
        let client = reqwest::Client::builder().no_proxy().build().unwrap();
        let upstream = client
            .get(format!("http://{address}/v1/chat/completions"))
            .send()
            .await
            .unwrap();
        assert!(upstream.headers().contains_key("transfer-encoding"));
        let ownership = Arc::new(Mutex::new((false, 1)));
        let response =
            forward_response_tracked(upstream, Some(RequestGuard(ownership.clone()))).unwrap();
        assert_eq!(response.status(), StatusCode::OK);
        assert_eq!(response.headers()["content-type"], "text/event-stream");
        for name in [
            "transfer-encoding",
            "connection",
            "x-private",
            "content-length",
        ] {
            assert!(!response.headers().contains_key(name));
        }
        let mut body = response.into_body().into_data_stream();
        let first = tokio::time::timeout(Duration::from_secs(2), body.next())
            .await
            .unwrap()
            .unwrap()
            .unwrap();
        assert_eq!(&first[..], b"data: first\n\n");
        assert_eq!(ownership.lock().unwrap().1, 1);
        drop(body);
        assert_eq!(ownership.lock().unwrap().1, 0);

        // Also serialize through Hyper: stale upstream framing used to close
        // this connection without any HTTP response, reported as 502 by callers.
        let proxy_listener = tokio::net::TcpListener::bind(("127.0.0.1", 0))
            .await
            .unwrap();
        let proxy_address = proxy_listener.local_addr().unwrap();
        let proxy = Router::new().fallback(any(move || async move {
            let client = reqwest::Client::builder().no_proxy().build().unwrap();
            let upstream = client
                .get(format!("http://{address}/v1/chat/completions"))
                .send()
                .await
                .unwrap();
            forward_response(upstream).unwrap()
        }));
        let proxy_server =
            tokio::spawn(async move { axum::serve(proxy_listener, proxy).await.unwrap() });
        let reply = tokio::time::timeout(
            Duration::from_secs(2),
            client
                .get(format!("http://{proxy_address}/v1/chat/completions"))
                .send(),
        )
        .await
        .unwrap()
        .unwrap();
        assert_eq!(reply.status(), StatusCode::OK);
        let mut stream = reply.bytes_stream();
        let first = tokio::time::timeout(Duration::from_secs(2), stream.next())
            .await
            .unwrap()
            .unwrap()
            .unwrap();
        assert_eq!(&first[..], b"data: first\n\n");
        proxy_server.abort();
        server.abort();
    }

    #[test]
    #[ignore = "subprocess fixture for drain regression"]
    fn sidecar_sleep_fixture() {
        std::thread::sleep(Duration::from_secs(30));
    }

    #[tokio::test]
    async fn maintenance_waits_for_response_ownership_and_model_download_before_stopping() {
        use std::sync::atomic::AtomicUsize;
        let root = std::env::temp_dir().join(format!("trailsnap-gateway-drain-{}", now_seconds()));
        fs::create_dir_all(&root).unwrap();
        let gateway = AIGateway::new(root.clone(), root.clone(), std::process::id());
        let polls = Arc::new(AtomicUsize::new(0));
        let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0))
            .await
            .unwrap();
        let port = listener.local_addr().unwrap().port();
        let count = polls.clone();
        let app = Router::new().route("/ai/models", get(move || {
            let count = count.clone();
            async move {
                let poll = count.fetch_add(1, Ordering::SeqCst);
                axum::Json(json!({"models":[{"status":if poll == 0 { "downloading" } else { "ready" }}]}))
            }
        }));
        let server = tokio::spawn(async move {
            axum::serve(listener, app).await.unwrap();
        });
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args([
                "--exact",
                "ai_gateway::tests::sidecar_sleep_fixture",
                "--ignored",
            ])
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        command.creation_flags(0x08000000);
        let child = command.spawn().unwrap();
        *gateway.sidecar.lock().unwrap() = Some(SidecarProcess {
            child,
            port,
        });
        // An OS/helper failure must retain ownership, not authorize a snapshot
        // by leaving sidecar=None. The subsequent real stop must still work.
        let error = gateway.stop_sidecar_checked(|_| Err("fixture: stop denied".into()));
        assert!(error.unwrap_err().contains("stop denied"));
        assert!(gateway.running_port().is_some());
        gateway.admission.lock().unwrap().1 = 1;
        let request = RequestGuard(gateway.admission.clone());
        let copy = gateway.clone();
        let draining = tokio::spawn(async move { copy.drain_for_update().await });
        tokio::time::sleep(Duration::from_millis(50)).await;
        assert!(gateway.running_port().is_some());
        assert_eq!(polls.load(Ordering::SeqCst), 0);
        assert!(gateway
            .begin_request()
            .unwrap_err()
            .contains("正在准备更新"));
        let observed = proxy_inner(
            &gateway,
            Method::GET,
            "/ai/models".parse().unwrap(),
            HeaderMap::new(),
            Body::empty(),
        )
        .await
        .unwrap();
        let observed: Value =
            serde_json::from_slice(&to_bytes(observed.into_body(), 1024 * 1024).await.unwrap())
                .unwrap();
        assert_eq!(observed["maintenance"], true);
        assert_eq!(observed["models"][0]["status"], "downloading");
        assert_eq!(gateway.admission.lock().unwrap().1, 1);
        assert!(proxy_inner(
            &gateway,
            Method::POST,
            "/ai/models/llm/download".parse().unwrap(),
            HeaderMap::new(),
            Body::empty()
        )
        .await
        .is_err());
        polls.store(0, Ordering::SeqCst);
        drop(request);
        tokio::time::timeout(Duration::from_secs(2), async {
            while polls.load(Ordering::SeqCst) == 0 {
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        })
        .await
        .unwrap();
        assert!(gateway.running_port().is_some());
        tokio::time::timeout(Duration::from_secs(3), draining)
            .await
            .unwrap()
            .unwrap()
            .unwrap();
        assert!(gateway.running_port().is_none());
        assert!(polls.load(Ordering::SeqCst) >= 2);
        let maintenance: Value =
            crate::portable::read_json(&root.join("logs/desktop-maintenance.json")).unwrap();
        assert_eq!(maintenance["phase"], "stopped");
        assert_eq!(maintenance["activeRequests"], 0);
        let observed = proxy_inner(
            &gateway,
            Method::GET,
            "/ai/models".parse().unwrap(),
            HeaderMap::new(),
            Body::empty(),
        )
        .await
        .unwrap();
        assert_eq!(observed.status(), StatusCode::OK);
        assert!(gateway.running_port().is_none());
        server.abort();
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn migration_drain_cancels_queued_downloads_and_stops_without_waiting() {
        use axum::routing::post;
        use std::sync::atomic::AtomicUsize;

        let root = std::env::temp_dir().join(format!("trailsnap-gateway-mig-{}", uuid::Uuid::new_v4()));
        fs::create_dir_all(&root).unwrap();
        let gateway = AIGateway::new(root.clone(), root.clone(), std::process::id());
        let cancel_calls = Arc::new(AtomicUsize::new(0));
        let cancel_seen = cancel_calls.clone();
        let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0))
            .await
            .unwrap();
        let port = listener.local_addr().unwrap().port();
        let app = Router::new()
            .route(
                "/ai/models",
                get(|| async {
                    axum::Json(json!({"models": [{"status": "downloading"}]}))
                }),
            )
            .route(
                "/ai/models/cancel-downloads",
                post(move || {
                    let cancel_seen = cancel_seen.clone();
                    async move {
                        cancel_seen.fetch_add(1, Ordering::SeqCst);
                        axum::Json(json!({"status": "cancelled", "cancelled": ["face-buffalo-l"]}))
                    }
                }),
            );
        let server = tokio::spawn(async move {
            axum::serve(listener, app).await.unwrap();
        });
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args([
                "--exact",
                "ai_gateway::tests::sidecar_sleep_fixture",
                "--ignored",
            ])
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        command.creation_flags(0x08000000);
        let child = command.spawn().unwrap();
        *gateway.sidecar.lock().unwrap() = Some(SidecarProcess { child, port });

        tokio::time::timeout(Duration::from_secs(3), gateway.drain_for_migration())
            .await
            .expect("drain_for_migration must not wait for 2.5GB model downloads")
            .unwrap();
        assert_eq!(cancel_calls.load(Ordering::SeqCst), 1);
        assert!(gateway.running_port().is_none());
        server.abort();
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn oversized_request_body_returns_payload_too_large_instead_of_503() {
        let root = std::env::temp_dir().join(format!("trailsnap-gateway-limit-{}", uuid::Uuid::new_v4()));
        fs::create_dir_all(&root).unwrap();
        let gateway = AIGateway::new(root.clone(), root.clone(), std::process::id());
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args([
                "--exact",
                "ai_gateway::tests::sidecar_sleep_fixture",
                "--ignored",
            ])
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        command.creation_flags(0x08000000);
        let child = command.spawn().unwrap();
        *gateway.sidecar.lock().unwrap() = Some(SidecarProcess { child, port: 9 });

        let chunk = axum::body::Bytes::from(vec![b'a'; 1024 * 1024]);
        let stream = futures_util::stream::iter((0..129).map(move |_| Ok::<_, std::io::Error>(chunk.clone())));
        let response = proxy(
            State(gateway.clone()),
            Method::POST,
            "/classification/".parse().unwrap(),
            HeaderMap::new(),
            Body::from_stream(stream),
        )
        .await;

        assert_eq!(response.status(), StatusCode::PAYLOAD_TOO_LARGE);
        let payload: Value =
            serde_json::from_slice(&to_bytes(response.into_body(), 64 * 1024).await.unwrap())
                .unwrap();
        assert!(payload["detail"]
            .as_str()
            .unwrap_or_default()
            .contains("length limit exceeded"));
        gateway.stop_sidecar();
        fs::remove_dir_all(root).unwrap();
    }
}
