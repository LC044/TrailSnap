"""REST authorization policy for scoped TrailSnap Agent Tokens."""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import HTTPException, status


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ALWAYS_ALLOWED_SAFE_PATHS = frozenset({"/users/me", "/health-check", "/discovery"})

HARD_DENIED_PREFIXES: tuple[str, ...] = (
    "/privacy",
    "/auth",
    "/tokens",
    "/login",
    "/system",
    "/notifications",
    "/photos/recycle-bin/permanent",
    "/photos/recycle-bin/purge",
)

# Ordered from more specific to less specific so nested routes override broader domains.
SAFE_EXACT_SCOPES: dict[str, tuple[str, ...]] = {
    "/settings/directories": ("tasks:read",),
    "/settings/directories/tree": ("tasks:read",),
    "/index/status": ("tasks:read",),
    "/index/logs": ("tasks:read",),
    "/medias/folders": ("photos:upload", "photos:read"),
}

SAFE_PREFIX_SCOPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("/tasks", ("tasks:read",)),
    ("/medias/upload", ("photos:upload",)),
    ("/toolbox", ("toolbox:execute", "tasks:read")),
    ("/albums", ("albums:read",)),
    ("/faces", ("people:read",)),
    ("/agent/actions", ("albums:propose",)),
    ("/photos", ("photos:read",)),
    ("/medias", ("photos:read",)),
    ("/metadata", ("photos:read",)),
    ("/search", ("photos:read",)),
    ("/locations", ("photos:read",)),
    ("/location-stats", ("photos:read",)),
    ("/tags", ("photos:read",)),
    ("/ocr", ("photos:read",)),
    ("/stats", ("photos:read",)),
    ("/annual-report", ("photos:read",)),
    ("/moments", ("photos:read",)),
    ("/memories", ("photos:read",)),
    ("/chapters", ("photos:read",)),
    ("/ticket-wallet", ("photos:read",)),
    ("/train-ticket", ("photos:read",)),
    ("/flight-ticket", ("photos:read",)),
    ("/daily-frame", ("photos:read",)),
    ("/relations", ("photos:read",)),
    ("/storage", ("photos:read",)),
    ("/agent/artifacts", ("photos:read",)),
)

WRITE_EXACT_SCOPES: dict[tuple[str, str], tuple[str, ...]] = {
    ("POST", "/photos/batch-download"): ("photos:read",),
    # Upload
    ("POST", "/medias"): ("photos:upload",),
    ("POST", "/medias/folders"): ("photos:upload",),
    ("POST", "/medias/backup/check"): ("photos:upload",),
    ("POST", "/medias/backup/live/check"): ("photos:upload",),
    ("POST", "/medias/backup/live"): ("photos:upload",),
    ("POST", "/medias/upload/init"): ("photos:upload",),
    ("POST", "/medias/upload/chunk"): ("photos:upload",),
    ("POST", "/medias/upload/finish"): ("photos:upload",),
    # Delete / recycle bin
    ("POST", "/photos/recycle-bin/restore"): ("photos:delete",),
    ("POST", "/photos/recycle-bin/restore-all"): ("photos:delete",),
    ("DELETE", "/photos/batch"): ("photos:delete",),
    ("POST", "/photos/batch"): ("photos:delete",),
    # Physical file transfer (toolbox-level disk move/copy)
    ("POST", "/photos/batch/transfer"): ("toolbox:execute",),
    # Photos metadata & tags write
    ("POST", "/photos/batch/create"): ("photos:write",),
    ("POST", "/photos/batch/update"): ("photos:write",),
    ("POST", "/photos/batch/tags"): ("photos:write",),
    ("PUT", "/metadata"): ("photos:write",),
    ("POST", "/metadata/batch-location"): ("photos:write",),
    # Tasks & scan scheduling
    ("DELETE", "/tasks/failed"): ("tasks:write",),
    ("POST", "/index/rebuild"): ("tasks:write",),
    ("POST", "/settings/directories/scan-all"): ("tasks:write",),
}

WRITE_PREFIX_SCOPES: tuple[tuple[frozenset[str], str, tuple[str, ...]], ...] = (
    (frozenset({"DELETE"}), "/medias/upload", ("photos:upload",)),
    (frozenset({"PUT", "DELETE"}), "/photos/swipe-filter/decisions", ("photos:delete",)),
    (frozenset({"POST", "DELETE"}), "/toolbox", ("toolbox:execute",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/locations/scenes", ("photos:write",)),
    (frozenset({"POST"}), "/tags", ("photos:write",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/albums", ("albums:write",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/faces", ("people:write",)),
    (frozenset({"POST", "PATCH", "DELETE"}), "/memories", ("stories:write",)),
    (frozenset({"POST", "PATCH", "DELETE"}), "/chapters", ("stories:write",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/moments/day-captions", ("stories:write",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/agent/artifacts", ("stories:write",)),
    (frozenset({"POST", "DELETE"}), "/ticket-wallet", ("stories:write",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/train-ticket", ("stories:write",)),
    (frozenset({"POST", "PUT", "DELETE"}), "/flight-ticket", ("stories:write",)),
    (frozenset({"POST"}), "/tasks", ("tasks:write",)),
)


def _normalize_path(path: str) -> str:
    stripped = path.strip().strip("/")
    return f"/{stripped}" if stripped else "/"


def _matches_prefix(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(f"{prefix}/")


def _match_photo_write_scopes(method: str, path: str) -> tuple[str, ...] | None:
    parts = [part for part in path.split("/") if part]
    if not parts or parts[0] != "photos":
        return None
    if len(parts) == 2 and parts[1] not in {"recycle-bin", "swipe-filter", "batch"}:
        if method == "PUT":
            return ("photos:write",)
        if method == "DELETE":
            return ("photos:delete",)
    if len(parts) == 3 and parts[2] == "tags" and method == "POST":
        return ("photos:write",)
    if len(parts) == 4 and parts[2] == "tags" and method == "DELETE":
        return ("photos:write",)
    return None


def accepted_rest_scopes(path: str, method: str = "GET") -> tuple[str, ...] | None:
    """Return accepted scopes for an Agent-Token REST path/method, or None if denied."""
    normalized_path = _normalize_path(path)
    normalized_method = method.upper()

    if any(_matches_prefix(normalized_path, prefix) for prefix in HARD_DENIED_PREFIXES):
        return None

    if normalized_method in SAFE_METHODS:
        exact = SAFE_EXACT_SCOPES.get(normalized_path)
        if exact is not None:
            return exact
        for prefix, scopes in SAFE_PREFIX_SCOPES:
            if _matches_prefix(normalized_path, prefix):
                return scopes
        return None

    if normalized_method not in WRITE_METHODS:
        return None

    # External tokens may read pending plans (with albums:propose), never execute/reject/undo them.
    if _matches_prefix(normalized_path, "/agent/actions"):
        return None

    # Never allow overwriting original photo binaries on disk.
    if normalized_path.startswith("/photos/") and normalized_path.endswith("/file"):
        return None

    exact = WRITE_EXACT_SCOPES.get((normalized_method, normalized_path))
    if exact is not None:
        return exact

    photo_scopes = _match_photo_write_scopes(normalized_method, normalized_path)
    if photo_scopes is not None:
        return photo_scopes

    for methods, prefix, scopes in WRITE_PREFIX_SCOPES:
        if normalized_method in methods and _matches_prefix(normalized_path, prefix):
            return scopes

    return None


def required_rest_scope(path: str, method: str = "GET") -> str | None:
    """Return the primary scope for an Agent-Token REST path/method, or None if denied."""
    scopes = accepted_rest_scopes(path, method)
    return scopes[0] if scopes else None


def enforce_agent_token_rest_access(method: str, path: str, scopes: Iterable[str]) -> None:
    """Restrict Agent Tokens to explicitly scoped REST endpoints.

    User JWTs do not call this function and retain the application's normal
    permissions. ``/users/me`` is allowed so CLI ``config whoami`` can verify
    which user owns a token without exposing another domain.
    """
    normalized_method = method.upper()
    normalized_path = _normalize_path(path)

    if normalized_method not in SAFE_METHODS and normalized_method not in WRITE_METHODS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent Token 无权使用此请求方法",
        )

    if normalized_method in SAFE_METHODS and normalized_path in ALWAYS_ALLOWED_SAFE_PATHS:
        return

    accepted = accepted_rest_scopes(normalized_path, normalized_method)
    if accepted is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent Token 无权访问此接口",
        )

    granted = set(scopes)
    if not (granted & set(accepted)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Agent Token 缺少权限: {accepted[0]}",
        )
