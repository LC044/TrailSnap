"""Lightweight thread-safe short-TTL cache for expensive read-only aggregate endpoints.

Automatically bypassed during pytest runs or with mock sessions so unit tests
always hit the underlying query logic directly. Idle entries are automatically
purged after 30 minutes of inactivity so memory returns to zero when unused.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, TypeVar

from sqlalchemy.orm import Session

T = TypeVar("T")

_LOCK = threading.Lock()
# Maps full_key -> (expires_at, owner_id_str | None, namespace, value)
_CACHE: dict[tuple[Any, ...], tuple[float, str | None, str, Any]] = {}
_MAX_ENTRIES = 512

IDLE_CLEANUP_SECONDS = 30 * 60.0  # 30 minutes
_IDLE_CALLBACKS: list[Callable[[], None]] = []
_IDLE_TIMER: threading.Timer | None = None
_LAST_ACTIVITY_AT: float = 0.0
_TIMER_SCHEDULED_FOR: float = 0.0


def register_idle_cleanup(callback: Callable[[], None]) -> None:
    """Register an auxiliary cache-clearing callback invoked after idle timeout."""
    with _LOCK:
        if callback not in _IDLE_CALLBACKS:
            _IDLE_CALLBACKS.append(callback)


def _schedule_idle_timer_locked(now: float, idle_seconds: float | None = None) -> None:
    """Ensure a daemon Timer is scheduled to purge caches after idle inactivity."""
    global _IDLE_TIMER, _LAST_ACTIVITY_AT, _TIMER_SCHEDULED_FOR
    timeout = IDLE_CLEANUP_SECONDS if idle_seconds is None else idle_seconds
    _LAST_ACTIVITY_AT = now
    # Throttle timer re-arming to avoid recreating Timer objects on every request.
    if _IDLE_TIMER is not None and _IDLE_TIMER.is_alive():
        if _TIMER_SCHEDULED_FOR >= now + timeout * 0.5:
            return
        _IDLE_TIMER.cancel()

    timer = threading.Timer(timeout, _run_idle_cleanup, args=(timeout,))
    timer.daemon = True
    timer.name = "read-cache-idle-cleanup"
    _IDLE_TIMER = timer
    _TIMER_SCHEDULED_FOR = now + timeout
    timer.start()


def _run_idle_cleanup(timeout: float) -> None:
    global _IDLE_TIMER, _TIMER_SCHEDULED_FOR
    callbacks: list[Callable[[], None]] = []
    with _LOCK:
        now = time.monotonic()
        elapsed = now - _LAST_ACTIVITY_AT
        if elapsed < timeout - 0.05:
            # Activity occurred since this timer was armed; reschedule for remaining idle time.
            remaining = max(0.05, timeout - elapsed)
            timer = threading.Timer(remaining, _run_idle_cleanup, args=(timeout,))
            timer.daemon = True
            timer.name = "read-cache-idle-cleanup"
            _IDLE_TIMER = timer
            _TIMER_SCHEDULED_FOR = now + remaining
            timer.start()
            return
        _CACHE.clear()
        _IDLE_TIMER = None
        _TIMER_SCHEDULED_FOR = 0.0
        callbacks = list(_IDLE_CALLBACKS)

    for cb in callbacks:
        try:
            cb()
        except Exception:
            pass


def touch_cache_activity(idle_seconds: float | None = None) -> None:
    """Mark cache activity so auxiliary caches also participate in idle cleanup."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    with _LOCK:
        _schedule_idle_timer_locked(time.monotonic(), idle_seconds=idle_seconds)


def cached_read(
    db: Any,
    key: tuple[Any, ...],
    builder: Callable[[], T],
    ttl_seconds: float = 30.0,
    *,
    owner_id: Any = None,
    namespace: str = "default",
) -> T:
    """Return a cached value for ``key`` if fresh, otherwise compute and store it."""
    if os.environ.get("PYTEST_CURRENT_TEST") or not isinstance(db, Session) or ttl_seconds <= 0:
        return builder()

    owner_str = str(owner_id) if owner_id is not None else (str(key[1]) if len(key) > 1 else None)
    now = time.monotonic()
    full_key = (
        key,
        bool(db.info.get("public_gallery")),
        bool(db.info.get("public_gallery_read")),
    )
    with _LOCK:
        entry = _CACHE.get(full_key)
        if entry is not None and entry[0] > now:
            _schedule_idle_timer_locked(now)
            return entry[3]

    value = builder()

    with _LOCK:
        now = time.monotonic()
        if len(_CACHE) >= _MAX_ENTRIES:
            expired = [k for k, v in _CACHE.items() if v[0] <= now]
            for k in expired:
                _CACHE.pop(k, None)
            if len(_CACHE) >= _MAX_ENTRIES:
                _CACHE.clear()
        _CACHE[full_key] = (now + ttl_seconds, owner_str, namespace, value)
        _schedule_idle_timer_locked(now)
    return value


def invalidate_user_cache(owner_id: Any, namespaces: set[str] | None = None) -> None:
    """Invalidate cached entries belonging to ``owner_id`` (optionally filtered by namespace)."""
    if owner_id is None:
        return
    owner_str = str(owner_id)
    with _LOCK:
        to_delete = [
            k
            for k, (_, entry_owner, entry_ns, _) in _CACHE.items()
            if entry_owner == owner_str and (namespaces is None or entry_ns in namespaces)
        ]
        for k in to_delete:
            _CACHE.pop(k, None)


def clear_read_cache() -> None:
    global _IDLE_TIMER, _TIMER_SCHEDULED_FOR
    with _LOCK:
        _CACHE.clear()
        if _IDLE_TIMER is not None:
            _IDLE_TIMER.cancel()
            _IDLE_TIMER = None
            _TIMER_SCHEDULED_FOR = 0.0
