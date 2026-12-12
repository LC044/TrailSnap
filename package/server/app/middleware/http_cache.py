"""HTTP response compression, field-projection, and conditional Weak ETag / 304 middlewares."""

from __future__ import annotations

import hashlib
import json

from fastapi import Request
from starlette.datastructures import Headers
from starlette.middleware.gzip import GZipMiddleware, GZipResponder
from starlette.types import Receive, Scope, Send


class CustomGZipMiddleware(GZipMiddleware):
    def __init__(
        self,
        app,
        minimum_size: int = 500,
        compresslevel: int = 9,
        exclude_paths=None,
        exclude_exact=None,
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
                        for buf in chunks:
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

        async def custom_send(message: dict) -> None:
            if message["type"] == "http.response.start":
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
