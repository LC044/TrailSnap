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
_INFLIGHT: dict[tuple[Any, ...], threading.Event] = {}
# Maps (owner_id_str, namespace) -> last immediate eviction monotonic timestamp
_LAST_EVICTED_AT: dict[tuple[str, str], float] = {}
_MAX_ENTRIES = 512
_FORCE_ENABLE_IN_TESTS = False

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
        _LAST_EVICTED_AT.clear()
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
    if (os.environ.get("PYTEST_CURRENT_TEST") and not _FORCE_ENABLE_IN_TESTS) or not isinstance(db, Session) or ttl_seconds <= 0:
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
        inflight = _INFLIGHT.get(full_key)
        is_leader = inflight is None
        if is_leader:
            inflight = threading.Event()
            _INFLIGHT[full_key] = inflight

    if not is_leader:
        inflight.wait(timeout=30.0)
        with _LOCK:
            now = time.monotonic()
            entry = _CACHE.get(full_key)
            if entry is not None and entry[0] > now:
                _schedule_idle_timer_locked(now)
                return entry[3]

    try:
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
    finally:
        if is_leader:
            with _LOCK:
                ev = _INFLIGHT.pop(full_key, None)
            if ev is not None:
                ev.set()


def active_cached_owners() -> set[str]:
    """Return the set of distinct non-null owner IDs currently holding cache entries."""
    with _LOCK:
        return {
            entry_owner
            for (_, entry_owner, _, _) in _CACHE.values()
            if entry_owner is not None
        }


def invalidate_user_cache(
    owner_id: Any,
    namespaces: set[str] | frozenset[str] | None = None,
    *,
    coalesce_window: float = 0.0,
) -> None:
    """Invalidate cached entries belonging to ``owner_id`` (optionally filtered by namespace).

    When ``coalesce_window > 0`` (used for high-frequency background worker completions
    such as folder scans), the first invalidation evicts immediately while subsequent
    invalidations inside the window cap matching entries' TTL to ``last_evict + coalesce_window``.
    This absorbs scan bursts without stale-tail leakage once the scan stops.
    """
    if owner_id is None:
        return
    owner_str = str(owner_id)
    now = time.monotonic()
    with _LOCK:
        if coalesce_window <= 0.0:
            to_delete: list[tuple[Any, ...]] = []
            touched_ns: set[str] = set()
            for k, (_, entry_owner, entry_ns, _) in _CACHE.items():
                if entry_owner == owner_str and (namespaces is None or entry_ns in namespaces):
                    to_delete.append(k)
                    touched_ns.add(entry_ns)
            for k in to_delete:
                _CACHE.pop(k, None)
            target_ns = touched_ns | (set(namespaces) if namespaces else set())
            for ns in target_ns:
                _LAST_EVICTED_AT[(owner_str, ns)] = now
            return

        to_delete = []
        to_cap: list[tuple[tuple[Any, ...], float, str | None, str, Any]] = []
        evicted_now_ns: set[str] = set()
        for k, (expires_at, entry_owner, entry_ns, val) in _CACHE.items():
            if entry_owner != owner_str or (namespaces is not None and entry_ns not in namespaces):
                continue
            last_evict = _LAST_EVICTED_AT.get((owner_str, entry_ns))
            if last_evict is None or (now - last_evict) >= coalesce_window:
                to_delete.append(k)
                evicted_now_ns.add(entry_ns)
            else:
                capped_exp = min(expires_at, last_evict + coalesce_window)
                if capped_exp <= now:
                    to_delete.append(k)
                    evicted_now_ns.add(entry_ns)
                elif capped_exp < expires_at:
                    to_cap.append((k, capped_exp, entry_owner, entry_ns, val))

        for k in to_delete:
            _CACHE.pop(k, None)
        for k, capped_exp, entry_owner, entry_ns, val in to_cap:
            _CACHE[k] = (capped_exp, entry_owner, entry_ns, val)
        for ns in evicted_now_ns:
            _LAST_EVICTED_AT[(owner_str, ns)] = now


def clear_read_cache() -> None:
    global _IDLE_TIMER, _TIMER_SCHEDULED_FOR
    with _LOCK:
        _CACHE.clear()
        _LAST_EVICTED_AT.clear()
        if _IDLE_TIMER is not None:
            _IDLE_TIMER.cancel()
            _IDLE_TIMER = None
            _TIMER_SCHEDULED_FOR = 0.0
