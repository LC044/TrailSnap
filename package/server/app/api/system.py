import re
import random
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import aiohttp
from yarl import URL
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session
from app.core.system_config import system_config
from app.core.config_manager import config_manager
from app.api.deps import get_current_user
from app.dependencies import get_db
from app.db.models.user import User
from app.service import map_providers
from app.service.update_checker import fetch_remote_update_info
import logging
import asyncio
import os
import secrets
from typing import Literal
from pydantic import BaseModel
from fastapi import Header
from app.dependencies import BaseResponse

router = APIRouter()
logger = logging.getLogger(__name__)
def _require_desktop_secret(secret: str | None) -> None:
    expected = os.environ.get("TS_DESKTOP_SESSION_SECRET", "")
    if (
        os.environ.get("TS_DESKTOP") != "1" or not expected or not secret
        or not secrets.compare_digest(secret, expected)
    ):
        raise HTTPException(status_code=404, detail="Not found")


@router.get("/desktop/runtime", response_model=BaseResponse[dict])
def desktop_runtime_identity(secret: str | None = Header(default=None, alias="X-TrailSnap-Desktop-Secret")):
    _require_desktop_secret(secret)
    import json
    from pathlib import Path
    from app.db.session import SessionLocal
    from app.db.models import Photo
    root = Path(os.environ["TS_DATA_DIR"]).parent
    metadata_path = root / "library.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
    baseline = os.getenv('TS_UPDATE_BASELINE')
    if os.getenv('TS_DESKTOP_VERIFY') == '1' and baseline:
        from app.utils.desktop_verification import verify_runtime_media
        try:
            verify_runtime_media(root.resolve(), Path(baseline), os.getenv('TS_DESKTOP_START_NONCE', ''))
        except (ValueError, OSError) as error:
            from app.utils.portable_library import write_json
            instance = Path(os.environ['TS_INSTANCE_ROOT'])
            write_json(instance / 'maintenance/validation-error.json', {
                'nonce': os.getenv('TS_DESKTOP_START_NONCE'), 'error': str(error),
            })
            return BaseResponse.fail(code=500, msg=str(error))
    resolved_root = root.resolve()
    with SessionLocal() as db:
        available = 0
        for photo in db.query(Photo).limit(8).all():
            raw_path = photo.file_path
            # Avoid calling Path.resolve() (GetFinalPathNameByHandleW) on external
            # drives / sleeping HDDs or NAS mounts outside the portable library root.
            if not Path(os.path.abspath(raw_path)).is_relative_to(resolved_root):
                continue
            path = Path(raw_path)
            if not path.resolve().is_relative_to(resolved_root):
                continue
            if path.is_file():
                with path.open("rb") as stream:
                    stream.read(1)
                available += 1
    return BaseResponse.success(data={"nonce": os.getenv("TS_DESKTOP_START_NONCE", ""),
        "libraryId": metadata.get("libraryId"), "pathFormat": metadata.get("pathFormat", 0),
        "verified": True, "sampleAvailable": available})


@router.post("/desktop/prepare-migration", response_model=BaseResponse[dict])
async def prepare_desktop_migration(
    request: Request,
    secret: str | None = Header(default=None, alias="X-TrailSnap-Desktop-Secret"),
):
    _require_desktop_secret(secret)
    from app.service.desktop_maintenance import maintenance
    from app.service.task_manager import TaskManager
    if maintenance.draining:
        return BaseResponse.fail(code=409, msg="已经在等待任务结束，请勿重复重启")
    try:
        await maintenance.prepare(request.app.state.job_scheduler, TaskManager.get_instance())
    except Exception as error:
        # Keep admission closed after a failed drain. No snapshot is authorized.
        return BaseResponse.fail(msg=str(error))

    async def shutdown():
        await asyncio.sleep(0.3)
        request.app.state.desktop_server.should_exit = True
    asyncio.create_task(shutdown())
    return BaseResponse.success(data={"ready": True})


@router.get("/desktop/network", response_model=BaseResponse[dict])
def desktop_network(
    current_user: User = Depends(get_current_user),
):
    if os.environ.get("TS_DESKTOP") != "1":
        raise HTTPException(status_code=404, detail="Not found")
    from app.utils.desktop_network import lan_urls
    port = int(os.environ["TS_DESKTOP_PORT"])
    return BaseResponse.success(data={"port": port, "urls": lan_urls(port)})


_TIANDITU_HOST = re.compile(
    r"^(?:api|location|t[0-7])\.tianditu\.(?:gov\.cn|com)$",
    re.IGNORECASE,
)


def _rewrite_tianditu_text(
    value: str,
    proxy_prefix: str = "/api/system/map-proxy",
    map_key: str | None = None,
) -> str:
    """Route URLs constructed inside the Tianditu SDK back through TrailSnap.

    The SDK builds most endpoints by concatenating protocol, host and path, so
    replacing only literal absolute URLs is insufficient.  These source
    expressions cover the API/service bundles and the runtime-concatenated WMTS
    tile getters; client-created tile layers already use the proxy directly.

    ``proxy_prefix`` may be absolute (``https://host/api/system/map-proxy/...``).
    The packaged mobile App serves the page from ``http://localhost``, so a
    relative prefix would resolve SDK subrequests (qv, components.js, tiles)
    against the wrong origin and 404. Callers therefore pass an absolute
    prefix derived from the incoming request whenever one is available.
    """
    proxy_api = f'"{proxy_prefix}/api.tianditu.gov.cn"'
    value = value.replace('T.Protocol.value+"api.tianditu."+T.Domain', proxy_api)
    # The geocoder endpoint is built as T.Protocol.value+"location.tianditu.gov.cn/data/getCityName"
    # (path suffix inside the string literal), so the needle must not include the closing quote.
    value = value.replace(
        'T.Protocol.value+"location.tianditu.gov.cn',
        f'"{proxy_prefix}/location.tianditu.gov.cn',
    )
    # Default base layers (TMAP_NORMAL_MAP & friends) build their WMTS URLs at
    # runtime as T.Protocol.value+"t"+<random 0-7>+".tianditu."+T.Domain+"/<layer>/wmts?..."+T.tk.
    # Rewrite the shared prefix so those tiles also flow through the proxy; the
    # proxy drops the redacted ``tk=server`` parameter and injects the real key.
    value = value.replace(
        'T.Protocol.value+"t"+T.q.W(0,7)+".tianditu."+T.Domain+"/',
        f'"{proxy_prefix}/t0.tianditu.gov.cn/',
    )
    # The SDK caches submodules (components.js, service.js, styles) in
    # localStorage under TDT_* keys and compares T.lR.ZR against TDT_version.
    # Sessions served by older TrailSnap builds may have cached a copy whose
    # embedded URLs point at the wrong origin. Bump the marker so every client
    # discards stale entries and refetches through this proxy.
    value = re.sub(
        r'(T\.lR=\{ZR:")[0-9]+(")',
        r"\g<1>trailsnap2\g<2>",
        value,
        count=1,
    )
    value = re.sub(
        r"https?:\/\/((?:api|location|t[0-7])\.tianditu\.(?:gov\.cn|com))",
        rf"{proxy_prefix}/\1",
        value,
        flags=re.IGNORECASE,
    )
    if map_key:
        value = value.replace(
            f'window.TMAP_AUTHKEY="{map_key}"',
            'window.TMAP_AUTHKEY="server"',
        )
    return value


def _public_origin(request: Request) -> str:
    """Best-effort origin of the TrailSnap entry point as seen by this client.

    The mobile App loads the SDK from the configured server origin, but the
    request may traverse a reverse proxy (nginx) or the Vite dev proxy, both of
    which can rewrite the Host header. Trust forwarded headers first, then the
    Host header, so rewritten SDK URLs stay usable from the original client.
    """
    host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    if not host:
        host = request.headers.get("host", "").strip()
    if not host:
        return ""
    scheme = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    if not scheme:
        scheme = request.url.scheme
    return f"{scheme}://{host}"


def _map_user_id(map_token: str) -> str:
    try:
        payload = jwt.decode(
            map_token,
            system_config.config.security.secret_key,
            algorithms=[system_config.config.security.algorithm],
        )
    except JWTError as error:
        raise HTTPException(status_code=403, detail="Invalid map access token") from error
    if payload.get("scope") != "map_proxy" or not payload.get("sub"):
        raise HTTPException(status_code=403, detail="Invalid map access token")
    return str(payload["sub"])


def _rewrite_ajaxproxy_target(target: str, request: Request, map_token: str, map_key: str) -> str:
    """Keep SDK ajaxproxy requests on Tianditu, never on the client's private origin."""
    parsed = urlsplit(unquote(target))
    origin = urlsplit(_public_origin(request))
    expected_path = f"/api/system/map-proxy/{map_token}/api.tianditu.gov.cn/geocoder"
    if (parsed.scheme != origin.scheme or parsed.netloc != origin.netloc
            or parsed.path != expected_path or parsed.fragment):
        raise HTTPException(status_code=400, detail="Unsupported map proxy target")
    params = [(name, value) for name, value in parse_qsl(parsed.query, keep_blank_values=True)
              if name.lower() != "tk"]
    params.append(("tk", map_key))
    return urlunsplit(("https", "api.tianditu.gov.cn", "/geocoder", urlencode(params), ""))


async def _proxy_tianditu_resource(
    host: str,
    path: str,
    request: Request,
    *,
    map_token: str | None = None,
    db: Session | None = None,
):
    """Strict reverse proxy used by the mobile app for Tianditu resources.

    ``host`` is allow-listed to avoid turning a self-hosted TrailSnap instance
    into an open proxy or SSRF primitive.  The phone therefore talks only to
    TrailSnap; all third-party traffic originates from the server.
    """
    if not _TIANDITU_HOST.fullmatch(host):
        raise HTTPException(status_code=404, detail="Unsupported map host")
    upstream_hosts = [host]
    tile_match = re.fullmatch(r"t([0-7])\.tianditu\.(gov\.cn|com)", host, re.IGNORECASE)
    if tile_match and path.lower().startswith("dataserver"):
        start = int(tile_match.group(1))
        domain = tile_match.group(2)
        # A single Tianditu tile shard can occasionally return 5xx while the
        # other official shards remain healthy. Rotate through three shards so
        # a transient upstream failure does not leave holes in the globe.
        upstream_hosts.extend(
            f"t{(start + offset) % 8}.tianditu.{domain}" for offset in (1, 2)
        )
    map_key = None
    proxy_prefix = "/api/system/map-proxy"
    params = list(request.query_params.multi_items())
    if map_token:
        if db is None:
            raise HTTPException(status_code=500, detail="Map configuration is unavailable")
        user_id = _map_user_id(map_token)
        config = config_manager.get_user_config(user_id, db)
        keys = [key.strip() for key in config.map.api_keys if key.strip()]
        if not keys:
            raise HTTPException(status_code=400, detail="Map API Key is missing")
        map_key = random.choice(keys)
        params = [(name, value) for name, value in params if name.lower() != "tk"]
        if host.lower() == "api.tianditu.gov.cn" and path.lower() == "apiserver/ajaxproxy":
            targets = [value for name, value in params if name == "proxyReqUrl"]
            if len(targets) != 1:
                raise HTTPException(status_code=400, detail="Invalid map proxy target")
            target = _rewrite_ajaxproxy_target(targets[0], request, map_token, map_key)
            params = [(name, value) for name, value in params if name != "proxyReqUrl"]
            params.append(("proxyReqUrl", target))
        params.append(("tk", map_key))
        # The SDK response embeds this prefix into runtime-concatenated URLs
        # (qv/components submodules, WMTS tile getters). The mobile App serves
        # its page from http://localhost, so it must be absolute.
        proxy_prefix = f"{_public_origin(request)}/api/system/map-proxy/{map_token}"
    timeout = aiohttp.ClientTimeout(total=30, connect=8)
    headers = {"Accept": request.headers.get("accept", "*/*")}
    if map_token:
        # This route uses a Tianditu server-side key, so it must look like a
        # server call and must not inherit browser Origin/Referer headers.
        headers["User-Agent"] = "TrailSnap-Map-Proxy/1.0"
    else:
        # Backward compatibility for old clients that still carry a browser key.
        headers["User-Agent"] = request.headers.get("user-agent") or (
            "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126 Mobile Safari/537.36"
        )
    # Server-side keys must not inherit the browser/WebView origin. Browser
    # keys may be domain-bound, while server keys are validated as server calls.
    last_error: Exception | None = None
    try:
        session_context = aiohttp.ClientSession(timeout=timeout)
    except aiohttp.ClientError as error:
        logger.warning("Tianditu proxy session failed: %s", error)
        raise HTTPException(status_code=502, detail="Map service is unavailable") from error
    async with session_context as session:
        for index, upstream_host in enumerate(upstream_hosts):
            upstream = f"https://{upstream_host}/{path}"
            try:
                async with session.get(upstream, params=params, headers=headers) as response:
                    if response.status >= 500 and index < len(upstream_hosts) - 1:
                        await response.read()
                        continue
                    body = await response.read()
                    content_type = response.headers.get("Content-Type", "application/octet-stream")
                    if "javascript" in content_type or "text/" in content_type:
                        charset = response.charset or "utf-8"
                        body = _rewrite_tianditu_text(
                            body.decode(charset, errors="replace"),
                            proxy_prefix=proxy_prefix,
                            map_key=map_key,
                        ).encode("utf-8")
                        content_type = content_type.split(";", 1)[0] + "; charset=utf-8"
                    # Only success responses are cacheable: an upstream 403/502
                    # would otherwise poison the WebView cache for a full day.
                    cache_control = "no-store"
                    if response.status == 200:
                        cache_control = (
                            "private, max-age=3600"
                            if map_token
                            else "public, max-age=86400"
                        )
                    return Response(
                        content=body,
                        status_code=response.status,
                        media_type=None,
                        headers={
                            "Content-Type": content_type,
                            "Cache-Control": cache_control,
                            "X-Content-Type-Options": "nosniff",
                        },
                    )
            except aiohttp.ClientError as error:
                last_error = error
                if index < len(upstream_hosts) - 1:
                    continue
                break
    logger.warning("Tianditu proxy failed for %s: %s", upstream, last_error)
    raise HTTPException(status_code=502, detail="Map service is unavailable") from last_error


async def _proxy_provider_resource(
    host: str,
    path: str,
    request: Request,
    *,
    map_token: str,
    db: Session | None,
):
    """Strict reverse proxy for MapTiler and OpenStreetMap resources (REQ-286).

    Only the hosts and path shapes allow-listed in ``map_providers`` are
    forwarded, and only for the provider the user has selected.  MapTiler keys
    are injected here and stripped from style/TileJSON documents, so they never
    reach the browser.
    """
    provider = map_providers.provider_for_host(host)
    if provider is None or not map_providers.is_allowed_path(host, path):
        raise HTTPException(status_code=404, detail="Unsupported map host")
    if db is None:
        raise HTTPException(status_code=500, detail="Map configuration is unavailable")
    user_id = _map_user_id(map_token)
    config = config_manager.get_user_config(user_id, db)
    if map_providers.normalize_provider(config.map.provider) != provider:
        raise HTTPException(status_code=403, detail="Map provider is not enabled")
    params = [(name, value) for name, value in request.query_params.multi_items()
              if name.lower() != "key"]
    map_key = None
    if provider == "maptiler":
        keys = map_providers.provider_keys(config.map, provider)
        if not keys:
            raise HTTPException(status_code=400, detail="Map API Key is missing")
        map_key = random.choice(keys)
        params.append(("key", map_key))
    proxy_prefix = f"{_public_origin(request)}/api/system/map-proxy/{map_token}"
    headers = {
        "Accept": request.headers.get("accept", "*/*"),
        "User-Agent": map_providers.PROXY_USER_AGENT,
    }
    language = request.headers.get("accept-language")
    if language:
        headers["Accept-Language"] = language
    # Starlette has already decoded %23/%3F in {path}; encode the path again so a
    # search such as "Cafe #1" stays in the path instead of becoming a fragment.
    upstream = str(URL.build(scheme="https", host=host.lower(), path=f"/{path}"))
    timeout = aiohttp.ClientTimeout(total=30, connect=8)
    try:
        async with (
            aiohttp.ClientSession(timeout=timeout) as session,
            session.get(upstream, params=params, headers=headers) as response,
        ):
            body = await response.read()
            content_type = response.headers.get("Content-Type", "application/octet-stream")
            if provider == "maptiler" and "json" in content_type:
                body = map_providers.rewrite_maptiler_json(
                    body.decode(response.charset or "utf-8", errors="replace"),
                    proxy_prefix=proxy_prefix,
                    map_key=map_key,
                ).encode("utf-8")
                content_type = content_type.split(";", 1)[0] + "; charset=utf-8"
            cache_control = "private, max-age=86400" if response.status == 200 else "no-store"
            return Response(
                content=body,
                status_code=response.status,
                media_type=None,
                headers={
                    "Content-Type": content_type,
                    "Cache-Control": cache_control,
                    "X-Content-Type-Options": "nosniff",
                },
            )
    except aiohttp.ClientError as error:
        logger.warning("Map proxy failed for %s/%s: %s", host, path.split("/", 1)[0], error)
        raise HTTPException(status_code=502, detail="Map service is unavailable") from error


@router.get("/map-proxy/{map_token}/{host}/{path:path}", include_in_schema=False)
async def proxy_server_tianditu_resource(
    map_token: str,
    host: str,
    path: str,
    request: Request,
    db: Session = Depends(get_db),
):
    if map_providers.provider_for_host(host) is not None:
        return await _proxy_provider_resource(host, path, request, map_token=map_token, db=db)
    return await _proxy_tianditu_resource(
        host, path, request, map_token=map_token, db=db
    )


@router.get("/map-proxy/{host}/{path:path}", include_in_schema=False)
async def proxy_tianditu_resource(host: str, path: str, request: Request):
    """Legacy proxy retained for older App versions that still send ``tk``."""
    return await _proxy_tianditu_resource(host, path, request)

@router.get("/config")
def get_system_config(current_user: User = Depends(get_current_user)):
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")
    return system_config.config.model_dump()

@router.put("/config")
def update_system_config(
    payload: dict,
    request: Request = None,
    current_user: User = Depends(get_current_user),
):
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Update system config
    current_config = system_config.config.model_dump()
    for key, value in payload.items():
        if key in current_config and isinstance(value, dict) and isinstance(current_config[key], dict):
            current_config[key].update(value)
        else:
            current_config[key] = value

    # Re-initialize the model to validate and save
    from app.core.system_config import SystemSettings
    system_config.config = SystemSettings(**current_config)
    system_config.save()
    saved_config = system_config.config.model_dump()
    if "watch_external_galleries" in payload and request is not None:
        state = getattr(request.app, "state", None)
        scheduler = getattr(state, "job_scheduler", None)
        watcher = getattr(state, "gallery_watcher", None)
        if saved_config.get("watch_external_galleries", True):
            if scheduler is not None and watcher is not None:
                from app.service.gallery_watch import WATCH_INTERVAL
                scheduler.register_interval_job("external_gallery_watch", WATCH_INTERVAL, watcher.tick)
        else:
            if scheduler is not None:
                scheduler.remove_job("external_gallery_watch")
            if watcher is not None:
                watcher.tick()
    # Consumer semaphores and process/thread pools are created in the worker
    # process. Restart it so a changed concurrency profile takes effect now.
    apply_status = {"status": "applied"}
    if "task" in payload:
        from app.service.task_manager import TaskManager
        apply_status = TaskManager.get_instance().restart_worker(graceful=True)
    return {
        "status": "success",
        "config": saved_config,
        "apply": apply_status,
    }

# ``compare_versions`` 与 ``fetch_remote_update_info`` 都搬到
# ``app.service.update_checker`` 了，便于 ``UpdateCheckScheduler`` 共用。

@router.get("/version")
def get_version():
    from app.core.config_manager import VERSION
    return {"version": VERSION}

@router.get("/update-check")
async def check_update():
    """手动触发版本检查。实现细节统一在 ``app.service.update_checker``，
    ``UpdateCheckScheduler`` 复用同一段 fetch/parse 逻辑。"""
    from app.core.config_manager import VERSION
    current_version = VERSION
    info = await fetch_remote_update_info(current_version=current_version)
    if info is None:
        return {
            "current_version": current_version,
            "latest_version": None,
            "has_update": False,
            "error": "Failed to check for updates",
        }
    return {
        "current_version": current_version,
        "latest_version": info.get("latest_version"),
        "has_update": info.get("has_update", False),
        "update_info": info.get("update_info", ""),
        "download_url": info.get("download_url"),
    }


@router.get("/app-update-check")
async def check_app_update_endpoint(version: str, platform: str = "android"):
    """手机 App 自更新检查。

    与 ``/update-check`` 不同：这里的 ``version`` 是 App 自身安装的
    ``versionName``（由客户端传入），返回值仅携带当前 Server 的 APK
    缓存路径和文件大小，App 不接触外部发布服务器。
    """
    from app.service.app_update import check_app_update

    return await check_app_update(current_version=version, platform=platform)


@router.get("/app-update-download/{version}", include_in_schema=False)
async def download_cached_app_update(version: str):
    """Serve only APKs already downloaded and validated by this Server."""
    from app.service.app_update import cached_apk_path, normalize_version

    normalized = normalize_version(version)
    path = cached_apk_path(normalized)
    if not normalized or not path:
        raise HTTPException(status_code=404, detail="App update is not cached")
    return FileResponse(
        path,
        filename=f"TrailSnap-{normalized}.apk",
        media_type="application/vnd.android.package-archive",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
