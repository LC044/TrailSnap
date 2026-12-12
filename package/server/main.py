#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
@Time        : 2025/10/14 20:38
@Author      : SiYuan
@Email       : sixyuan044@gmail.com
@File        : TrailSnapAPI-main.py
@Description :
"""
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware, GZipResponder
from fastapi import FastAPI, Request
from contextlib import AsyncExitStack, asynccontextmanager
import asyncio
import os
import logging
import threading
import time
from dotenv import load_dotenv
from starlette.datastructures import Headers
from starlette.types import Receive, Scope, Send

from app.core.paths import DATA_DIR, ensure_rg_seed

if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR, exist_ok=True)
load_dotenv(os.path.join(DATA_DIR, '.env'))
# 数据目录就绪后播种默认离线反向编码数据（CN.csv），需在任何 API 模块导入前完成
ensure_rg_seed()

from app.api import (
    user, train_ticket, flight_ticket, album, index, settings, face, ocr,
    location, location_stats, search, classification, system, media, stats, photo, tasks,
    annual_report, auth, deps, agent, agent_token, toolbox, metadata, nav, guess_city, storage,
    notification, moment, swipe_filter, ai_artifact, agent_action, memory, relations, chapter, daily_frame
)
from railway.api import router as railway_router
from app.core.logger import setup_logging
from app.core.config_manager import VERSION
from app.dependencies import BaseResponse
from app.service.task_manager import TaskManager
from app.service.discovery import DiscoveryService

# MCP endpoint. mcp_server 的导入链（mcp 包 + 全部工具模型）重达秒级；改为
# 惰性 ASGI 包装：首次命中 /mcp 才构建，冷启动完全跳过。桌面端同样受益。
# lifespan 创建的 _McpSessionHolder 会被 LazyMcpApp 在首次解析时读取，
# 负责在应用退出时停掉 MCP session manager。


class LazyMcpApp:
    """首次请求时才导入 mcp_server 并委托给真正的 Streamable HTTP app。

    ASGI ``__call__`` 始终在事件循环线程上被调用，因此用 ``asyncio.Lock``
    串行化首次构建，并直接 await session manager 启动完成，避免首个请求
    在会话管理器就绪前被委托。
    """

    def __init__(self) -> None:
        self._app = None
        self._lock = asyncio.Lock()

    async def _resolve(self):
        async with self._lock:
            if self._app is None:
                from app.service.mcp_server import mcp, mcp_http_app
                self._app = mcp_http_app
                # The FastAPI lifespan cannot pre-mount into a not-yet-created
                # MCP app, so start the session manager here on first use.
                holder = _app_state.get("mcp_session_holder")
                if holder is not None:
                    await holder.enter(mcp)
            return self._app

    async def __call__(self, scope, receive, send):
        await (await self._resolve())(scope, receive, send)


class _McpSessionHolder:
    """Owns the MCP session manager lifecycle across requests and shutdown.

    ``session_manager.run()`` 是异步上下文管理器，而 LazyMcpApp 在事件循环
    线程上被调用，所以这里用 ``AsyncExitStack``；shutdown 同样在循环线程上
    由 lifespan 收尾时调用。
    """

    def __init__(self) -> None:
        self._stack = None
        self._lock = asyncio.Lock()

    async def enter(self, mcp):
        async with self._lock:
            if self._stack is None:
                self._stack = AsyncExitStack()
                await self._stack.enter_async_context(mcp.session_manager.run())

    async def shutdown(self):
        async with self._lock:
            if self._stack is not None:
                await self._stack.aclose()
                self._stack = None


# Lifespan 会在启动时写入 mcp_session_holder；LazyMcpApp 首次请求时读取。
_app_state = {}
mcp_http_app_lazy = LazyMcpApp()

@asynccontextmanager
async def lifespan(app: FastAPI):
    global log_listener
    log_listener = setup_logging('api')

    if os.getenv("TS_DESKTOP") == "1" and os.getenv("TS_DESKTOP_VERIFY") == "1":
        # No scheduler, worker, discovery or seed job may write before commit.
        try:
            yield
        finally:
            if log_listener:
                log_listener.stop()
        return

    # Thumbnail URLs contain the owner id, so requests can resolve files from
    # this startup cache without holding a DB connection while FileResponse is
    # streamed. This is especially important during rapid virtual-list scrolls.
    from app.db.session import SessionLocal
    from app.service.user_storage import warm_storage_base_cache
    with SessionLocal() as db:
        warm_storage_base_cache(db)

    mgr = TaskManager.get_instance()
    # Attach the running loop so cross-thread SSE publishes can be scheduled
    # onto the loop thread via call_soon_threadsafe (asyncio.Queue is not
    # thread-safe).
    mgr.attach_loop(asyncio.get_running_loop())
    await asyncio.to_thread(mgr.recover_bundled_ai_tasks)
    # The worker is a second full Python process. Start it only when a task
    # survived a previous shutdown; normal task creation starts it lazily.
    mgr.start_worker_for_pending_tasks()
    # Watchdog restarts the worker if it dies with unfinished work left.
    mgr.start_watchdog()

    # 通用通知通道：task.* 事件会桥接到此，前端一条 SSE 收两类事件。
    from app.service.notification_manager import NotificationManager
    NotificationManager.get_instance().attach_loop(asyncio.get_running_loop())

    # 统一后台任务调度：扫描 / 回收站清理 / 版本更新检查
    # 全部交给 APScheduler 单线程按 cron / interval 触发，替代原先
    # TaskManager._scheduler_loop 和 UpdateCheckScheduler 各自的守护线程。
    from app.core.system_config import system_config
    from app.service.scheduler import JobScheduler
    from app.service.jobs.scan_folder import scan_folder_job, schedule_startup_scan
    from app.service.jobs.recycle_bin_cleanup import recycle_bin_cleanup_job
    from app.service.jobs.update_check import update_check_job
    from app.service.jobs.moment_caption import moment_caption_job
    from app.service.jobs.proactive_memory import proactive_memory_job
    from app.service.jobs.color_reanalysis import (
        has_pending_color_reanalysis, reanalyze_pending_colors,
    )

    job_scheduler = JobScheduler()
    job_scheduler.register_cron_job(
        "scan_folder",
        system_config.config.scan_schedule.to_cron_expression(),
        scan_folder_job,
    )
    # recycle_bin.cleanup_time "HH:MM" -> cron "M H * * *"
    cleanup_cron = None
    try:
        hh, mm = system_config.config.recycle_bin.cleanup_time.split(":")
        cleanup_cron = f"{int(mm)} {int(hh)} * * *"
    except Exception:
        pass
    job_scheduler.register_cron_job("recycle_bin_cleanup", cleanup_cron, recycle_bin_cleanup_job)
    # 朋友圈日文案定时批量生成：遍历所有用户 × 所有缺失 caption 的天。
    job_scheduler.register_cron_job(
        "moment_caption",
        system_config.config.moment_caption_schedule.to_cron_expression(),
        moment_caption_job,
    )
    # 主动式记忆：每天为用户生成"那年今日"主动关怀消息。
    job_scheduler.register_cron_job(
        "proactive_memory",
        system_config.config.proactive_memory_schedule.to_cron_expression(),
        proactive_memory_job,
    )
    # 服务启动后立即跑一次版本检查（去重键保证同一版本不会重复推送），
    # 之后每 6 小时再触发一次。
    from datetime import datetime, timedelta
    gallery_watcher = None
    if os.getenv("TS_DESKTOP_VERIFY") != "1":
        from app.service.gallery_watch import ExternalGalleryWatcher, WATCH_INTERVAL
        gallery_watcher = ExternalGalleryWatcher()
        if system_config.config.watch_external_galleries:
            job_scheduler.register_interval_job("external_gallery_watch", WATCH_INTERVAL, gallery_watcher.tick)
    job_scheduler.register_interval_job("update_check", 6 * 3600, update_check_job, next_run_time=datetime.now())
    # Refresh legacy colors once in the background; each batch commits before
    # the next one, and completed upgrades create no scheduler job on restart.
    if has_pending_color_reanalysis():
        job_scheduler.register_once_job(
            "color_reanalysis", datetime.now() + timedelta(seconds=10), reanalyze_pending_colors,
        )
    from railway.history_sync import register_history_sync
    register_history_sync(job_scheduler)
    job_scheduler.start()
    app.state.job_scheduler = job_scheduler
    app.state.gallery_watcher = gallery_watcher

    # mDNS registration must never delay API readiness. zeroconf's
    # register_service blocks up to ~10s (EventLoopBlocked) when its internal
    # loop is starved — exactly what happens during startup while heavy
    # imports and DB warmup compete for the GIL. Run it in a background
    # thread and wait for the app to settle first; the service still gets
    # advertised so mobile Apps can auto-discover the instance on the LAN.
    discovery_service = DiscoveryService()

    def _start_discovery_later():
        # Give uvicorn a moment to accept traffic before registering mDNS;
        # zeroconf needs a healthy GIL to finish within its own timeouts.
        time.sleep(1.0)
        discovery_service.start()

    discovery_thread = threading.Thread(
        target=_start_discovery_later,
        name="LanDiscovery",
        daemon=True,
    )
    discovery_thread.start()

    # Mounted ASGI applications do not receive lifespan events from FastAPI.
    # MCP 的会话管理器推迟到首个 /mcp 请求（LazyMcpApp → _McpSessionHolder）
    # 才启动，冷启动路径完全不触碰 mcp 导入链；应用退出时在 lifespan 收尾。
    mcp_holder = _McpSessionHolder()
    app.extra["mcp_session_holder"] = mcp_holder
    _app_state.update(app.extra)
    from app.service.reference_data import start_background_initialization
    start_background_initialization()
    schedule_startup_scan(job_scheduler)
    try:
        yield
    finally:
        job_scheduler.stop()
        if gallery_watcher is not None:
            await asyncio.to_thread(gallery_watcher.close)
        await mcp_holder.shutdown()

    discovery_service.stop()

    # Stop Worker Process
    mgr.stop_watchdog()
    mgr.stop_worker()

    if log_listener:
        log_listener.stop()

app = FastAPI(
    title="TrailSnap - 足迹相册",
    lifespan=lifespan,
    version=VERSION,
    swagger_ui_parameters={"persistAuthorization": True},
    root_path=os.getenv("TRAILSNAP_ROOT_PATH", ""),
)
# Initialize logging listener
log_listener = None

if os.environ.get("TS_DESKTOP") == "1":
    from app.service.desktop_maintenance import DesktopMaintenanceMiddleware
    app.add_middleware(DesktopMaintenanceMiddleware)

# @app.middleware("http")
async def log_requests(request: Request, call_next):
    # 2. 判断当前请求是否在排除列表中，若是则直接处理请求，不记录日志
    if request.url.path.startswith('/medias'):
        response = await call_next(request)
        return response
    start_time = time.time()
    operation = f"{request.method} {request.url.path}"
    params = dict(request.query_params)
    try:
        response = await call_next(request)
        process_time = (time.time() - start_time) * 1000
        extra = {
            "operation": operation,
            "params": params,
            "result": response.status_code,
            "duration_ms": f"{process_time:.2f}"
        }
        logging.getLogger("app.middleware").info("Request processed", extra=extra)
        return response
    except Exception as e:
        process_time = (time.time() - start_time) * 1000
        extra = {
            "operation": operation,
            "params": params,
            "result": "Error",
            "duration_ms": f"{process_time:.2f}"
        }
        logging.getLogger("app.middleware").error(f"Request failed: {str(e)}", exc_info=e, extra=extra)
        raise e

# 自定义 GZip 中间件
class CustomGZipMiddleware(GZipMiddleware):
    def __init__(
        self, app, minimum_size: int = 500, compresslevel: int = 9,
        exclude_paths=None, exclude_exact=None,
    ) -> None:
        super().__init__(app, minimum_size, compresslevel)
        self.exclude_paths = exclude_paths or []
        self.exclude_exact = set(exclude_exact or [])

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            request = Request(scope, receive)
            path = request.url.path
            if (
                "gzip" in headers.get("Accept-Encoding", "")
                and path not in self.exclude_exact
                and not any(path.endswith(suffix) for suffix in self.exclude_paths)
            ):
                responder = GZipResponder(
                    self.app, self.minimum_size, compresslevel=self.compresslevel
                )
                await responder(scope, receive, send)
                return
        await self.app(scope, receive, send)

import hashlib
import json
from starlette.responses import Response, StreamingResponse


def _etag_weak_matches(if_none_match: str, etag_str: str) -> bool:
    """RFC 9110 §8.8.3.2 weak comparison for If-None-Match."""
    target_opaque = etag_str[2:] if etag_str.startswith("W/") else etag_str
    for raw_token in if_none_match.split(","):
        token = raw_token.strip()
        if not token:
            continue
        if token == "*":
            return True
        opaque = token[2:].strip() if token.startswith(("W/", "w/")) else token
        if opaque == target_opaque:
            return True
    return False


class ConditionalETagMiddleware:
    """Attach weak ETags to GET/HEAD 200 JSON responses and short-circuit 304 Not Modified."""

    MAX_BUFFER_BYTES = 4 * 1024 * 1024
    EXCLUDED_PREFIXES = (
        "/medias/",
        "/tasks/events",
        "/notifications/events",
        "/mcp",
        "/ai_communication/",
    )

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        path = scope.get("path", "")
        if method not in ("GET", "HEAD") or path.startswith(self.EXCLUDED_PREFIXES):
            await self.app(scope, receive, send)
            return

        if_none_match: str | None = None
        for h_name, h_val in scope.get("headers", ()):
            if h_name == b"if-none-match":
                if_none_match = h_val.decode("latin-1")
                break

        start_message: dict | None = None
        chunks: list[bytes] = []
        buffered_bytes = 0
        passthrough = False
        has_cache_control = False

        async def etag_send(message: dict) -> None:
            nonlocal start_message, buffered_bytes, passthrough, has_cache_control
            msg_type = message["type"]

            if msg_type == "http.response.start":
                status = message.get("status", 200)
                if status != 200:
                    passthrough = True
                    await send(message)
                    return

                content_type = b""
                has_etag = False
                no_store = False
                for h_name, h_val in message.get("headers", ()):
                    lower = h_name.lower()
                    if lower == b"content-type":
                        content_type = h_val.lower()
                    elif lower == b"etag":
                        has_etag = True
                    elif lower == b"cache-control":
                        has_cache_control = True
                        if b"no-store" in h_val.lower():
                            no_store = True

                if has_etag or no_store or not content_type.startswith(b"application/json"):
                    passthrough = True
                    await send(message)
                    return

                start_message = message
                return

            if msg_type == "http.response.body":
                if passthrough or start_message is None:
                    await send(message)
                    return

                chunk = message.get("body", b"")
                more_body = bool(message.get("more_body", False))
                if chunk:
                    chunks.append(chunk)
                    buffered_bytes += len(chunk)

                if more_body:
                    if buffered_bytes > self.MAX_BUFFER_BYTES:
                        passthrough = True
                        await send(start_message)
                        for idx, buf in enumerate(chunks):
                            await send({
                                "type": "http.response.body",
                                "body": buf,
                                "more_body": True,
                            })
                        chunks.clear()
                    return

                full_body = chunks[0] if len(chunks) == 1 else b"".join(chunks)
                chunks.clear()
                digest = hashlib.blake2b(full_body, digest_size=8).hexdigest()
                etag_str = f'W/"{digest}"'
                etag_bytes = etag_str.encode("latin-1")

                if if_none_match and _etag_weak_matches(if_none_match, etag_str):
                    headers_304: list[tuple[bytes, bytes]] = []
                    for h_name, h_val in start_message.get("headers", ()):
                        lower = h_name.lower()
                        if lower not in (b"content-type", b"content-length", b"content-encoding"):
                            headers_304.append((h_name, h_val))
                    headers_304.append((b"etag", etag_bytes))
                    if not has_cache_control:
                        headers_304.append((b"cache-control", b"private, no-cache"))
                    await send({
                        "type": "http.response.start",
                        "status": 304,
                        "headers": headers_304,
                    })
                    await send({
                        "type": "http.response.body",
                        "body": b"",
                        "more_body": False,
                    })
                    return

                out_headers: list[tuple[bytes, bytes]] = []
                for h_name, h_val in start_message.get("headers", ()):
                    if h_name.lower() != b"content-length":
                        out_headers.append((h_name, h_val))
                out_headers.append((b"content-length", str(len(full_body)).encode("latin-1")))
                out_headers.append((b"etag", etag_bytes))
                if not has_cache_control:
                    out_headers.append((b"cache-control", b"private, no-cache"))
                start_message["headers"] = out_headers
                await send(start_message)
                await send({
                    "type": "http.response.body",
                    "body": b"" if method == "HEAD" else full_body,
                    "more_body": False,
                })
                return

            await send(message)

        await self.app(scope, receive, etag_send)

class FieldsFilterMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        fields_query = request.query_params.get("fields")
        
        if not fields_query or request.method != "GET":
            await self.app(scope, receive, send)
            return
            
        fields = set(f.strip() for f in fields_query.split(",") if f.strip())
        if not fields:
            await self.app(scope, receive, send)
            return

        # Intercept send to modify the response body
        async def custom_send(message: dict) -> None:
            if message["type"] == "http.response.start":
                # Remove content-length as we will modify the body
                headers = []
                for name, value in message.get("headers", []):
                    if name.lower() != b"content-length":
                        headers.append((name, value))
                message["headers"] = headers
                await send(message)
            elif message["type"] == "http.response.body":
                body = message.get("body", b"")
                if body:
                    try:
                        data = json.loads(body.decode("utf-8"))
                        if isinstance(data, dict) and "data" in data:
                            target = data["data"]
                            if isinstance(target, list):
                                for item in target:
                                    if isinstance(item, dict):
                                        keys_to_remove = set(item.keys()) - fields
                                        for k in keys_to_remove:
                                            item.pop(k, None)
                            elif isinstance(target, dict):
                                keys_to_remove = set(target.keys()) - fields
                                for k in keys_to_remove:
                                    target.pop(k, None)
                        body = json.dumps(data).encode("utf-8")
                    except Exception:
                        pass
                message["body"] = body
                await send(message)
            else:
                await send(message)

        await self.app(scope, receive, custom_send)

# 演示模式中间件（最内层）：DEMO_MODE=true 时拦截写操作 + 脱敏敏感配置。
# 放在最内层的原因：CORS 在最外层，保证 403 响应也带 CORS 头；
# GZip 在外层，保证脱敏时拿到的是未压缩 JSON。
from app.middleware.demo_mode import DemoModeMiddleware
app.add_middleware(DemoModeMiddleware)

app.add_middleware(FieldsFilterMiddleware)
app.add_middleware(ConditionalETagMiddleware)

# 添加 GZip 中间件
exclude_paths = ['/ai_communication/AiCommunicationThemesRecord/chat']
app.add_middleware(
    CustomGZipMiddleware,
    minimum_size=1000,
    compresslevel=3,
    exclude_paths=exclude_paths,
    exclude_exact={'/tasks/events', '/notifications/events', '/mcp', '/mcp/'},
)

# 配置允许跨域的源（生产环境建议指定具体域名，不要用 "*"）
origins = [
    "*"
]

# 添加CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,  # 允许的源
    allow_credentials=True,  # 允许携带Cookie
    allow_methods=["*"],     # 允许所有HTTP方法
    allow_headers=["*"],     # 允许所有请求头
    expose_headers=["ETag", "X-Domain-Revisions"],
)

# 示例接口
@app.get("/")
def root():
    return {"message": "Image Manager Backend Ready"}

@app.get("/health-check", tags=["System"])
def health_check():
    """
    健康检测接口
    """
    return {"status": "ok", "message": "Service is running"}


@app.get("/discovery", response_model=BaseResponse[dict], include_in_schema=False)
def discovery_info():
    """Unauthenticated, non-sensitive marker used by LAN discovery clients."""
    return BaseResponse.success(data={
        "service": "trailsnap",
        "instance_name": os.getenv("TRAILSNAP_INSTANCE_NAME", "TrailSnap").strip() or "TrailSnap",
        **({"instance_id": os.getenv("TS_DESKTOP_INSTANCE_ID")} if os.getenv("TS_DESKTOP_INSTANCE_ID") else {}),
        "version": VERSION,
        "api_path": "/api",
    })

app.include_router(auth.router, prefix="/auth", tags=["Auth"])
app.include_router(agent_token.router, prefix="/tokens", tags=["Tokens"])
app.include_router(user.router, prefix="/users", tags=["Users"])
app.include_router(train_ticket.router, prefix="/train-ticket", tags=["train-ticket"])
from app.api import ticket_wallet
app.include_router(ticket_wallet.router, prefix="/ticket-wallet", tags=["Ticket wallet"])
app.include_router(flight_ticket.router, prefix="/flight-ticket", tags=["flight-ticket"])
app.include_router(railway_router, prefix="/railway", tags=["railway"])
app.include_router(swipe_filter.router, prefix="/photos/swipe-filter", tags=["SwipeFilter"])
from app.api import panorama, privacy
app.include_router(privacy.router, prefix="/privacy", tags=["Privacy"])
app.include_router(panorama.router, prefix="/photos", tags=["Panorama"])
app.include_router(photo.router, prefix="/photos", tags=["Photos"])
app.include_router(metadata.router, prefix="/metadata", tags=["Metadata"])
app.include_router(album.router,prefix="/albums", tags=["Albums"])
app.include_router(settings.router, prefix="/settings", tags=["Settings"])
app.include_router(index.router, prefix="/index", tags=["Index"])
app.include_router(media.router, prefix="/medias", tags=["Media"])
app.include_router(stats.router, prefix="/stats", tags=["Stats"])
app.include_router(tasks.router, prefix="/tasks", tags=["Tasks"])
app.include_router(notification.router, prefix="/notifications", tags=["Notifications"])
app.include_router(toolbox.router, prefix="/toolbox", tags=["Toolbox"])
app.include_router(face.router, prefix="/faces", tags=["Faces"])
app.include_router(ocr.router, prefix="/ocr", tags=["OCR"])
app.include_router(location.router, prefix="/locations", tags=["Locations"])
app.include_router(location_stats.router, prefix="/location-stats", tags=["LocationStats"])
app.include_router(search.router, prefix="/search", tags=["Search"])
app.include_router(classification.router, prefix="/tags", tags=["Classification"])
app.include_router(annual_report.router, prefix="/annual-report", tags=["AnnualReport"])
app.include_router(system.router, prefix="/system", tags=["System"])
app.include_router(agent.router, prefix="/agent", tags=["Agent"])
app.include_router(ai_artifact.router, prefix="/agent/artifacts", tags=["Agent Artifacts"])
app.include_router(agent_action.router, prefix="/agent/actions", tags=["Agent Actions"])
app.include_router(nav.router, prefix="/nav", tags=["Nav"])
app.include_router(guess_city.router, prefix="/guess-city", tags=["GuessCity"])
app.include_router(storage.router, prefix="/storage", tags=["Storage"])
app.include_router(moment.router, prefix="/moments", tags=["Moments"])
app.include_router(memory.router, prefix="/memories", tags=["Memories"])
app.include_router(relations.router, prefix="/relations", tags=["Relations"])
app.include_router(chapter.router, prefix="/chapters", tags=["Life Chapters"])
app.include_router(daily_frame.router, prefix="/daily-frame", tags=["Daily Frame"])

# Streamable HTTP MCP endpoint. It intentionally sits outside OpenAPI because
# MCP has its own discovery and tool schemas. mcp_server（含 mcp 包）在首次
# 请求 /mcp 时才导入，冷启动不为其付出导入时间。
app.mount("/mcp", mcp_http_app_lazy, name="mcp")

from fastapi.openapi.utils import get_openapi

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title="TrailSnap - 足迹相册",
        version=VERSION,
        description="Image Manager Backend API",
        routes=app.routes,
    )
    # Define the security scheme
    openapi_schema["components"]["securitySchemes"] = {
        "OAuth2PasswordBearer": {
            "type": "oauth2",
            "flows": {
                "password": {
                    "scopes": {},
                    "tokenUrl": f"{app.root_path}/auth/login",
                }
            }
        }
    }
    # Apply it globally
    openapi_schema["security"] = [{"OAuth2PasswordBearer": []}]
    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi

if __name__ == "__main__":
    import uvicorn
    # http://127.0.0.1:8000/docs
    uvicorn.run(app, host="0.0.0.0", port=8000, timeout_keep_alive=60, timeout_graceful_shutdown=15)
