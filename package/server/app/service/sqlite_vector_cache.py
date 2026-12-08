"""In-process NumPy vector search cache for SQLite with incremental sync and idle eviction.

SQLite lacks a native vector index, so decoding 100k vectors on every query is
prohibitively slow. This module keeps a normalized contiguous ``float32`` matrix
per ``(database, user_scope)`` in process memory, syncs incrementally across
connections and worker processes using SQLite's ``PRAGMA data_version`` +
``total_changes`` + ``image_vectors.content_revision``, and automatically evicts
idle matrices via both lazy TTL checks and a self-stopping background reaper
thread.

Important: ``numpy`` is imported lazily inside methods so desktop startup
(``import main``) never eagerly loads NumPy.
"""

from __future__ import annotations

from collections import OrderedDict
import json
import os
import threading
import time
from typing import Any, Callable, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session


DEFAULT_IDLE_SECONDS = 600.0
DEFAULT_MAX_MEMORY_MB = 512.0
FETCH_CHUNK_SIZE = 4096
SQLITE_IN_BATCH = 500


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _decode_single_vector(raw: Any, dim: int, np):
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        view = memoryview(raw)
        if view.nbytes == dim * 8:
            return np.frombuffer(view, dtype="<f8").astype(np.float32)
        if view.nbytes == dim * 4:
            return np.frombuffer(view, dtype="<f4").copy()
        return None
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            return None
        arr = np.asarray(parsed, dtype=np.float32)
        return arr if arr.shape == (dim,) else None
    try:
        arr = np.asarray(raw, dtype=np.float32)
    except (TypeError, ValueError):
        return None
    return arr if arr.shape == (dim,) else None


def _normalize_rows_inplace(block, np) -> None:
    if block.shape[0] == 0:
        return
    norms = np.linalg.norm(block, axis=1, keepdims=True)
    finite_rows = np.isfinite(block).all(axis=1, keepdims=True)
    valid = finite_rows & np.isfinite(norms) & (norms > 0)
    np.divide(block, norms, out=block, where=valid)
    invalid_mask = ~valid.squeeze(-1)
    if invalid_mask.any():
        block[invalid_mask] = 0.0


def _decode_vectors_into(rows: list[tuple[Any, Any, Any]], out_matrix, start_offset: int, dim: int, np) -> None:
    count = len(rows)
    if count == 0:
        return
    f64_bytes = dim * 8
    f32_bytes = dim * 4

    first = rows[0][2]
    if type(first) is bytes and len(first) == f64_bytes and all(
        type(r[2]) is bytes and len(r[2]) == f64_bytes for r in rows
    ):
        block = np.frombuffer(b"".join(r[2] for r in rows), dtype="<f8").reshape(count, dim).astype(np.float32)
    elif type(first) is bytes and len(first) == f32_bytes and all(
        type(r[2]) is bytes and len(r[2]) == f32_bytes for r in rows
    ):
        block = np.frombuffer(b"".join(r[2] for r in rows), dtype="<f4").reshape(count, dim).copy()
    else:
        block = np.zeros((count, dim), dtype=np.float32)
        for idx, (_, _, raw) in enumerate(rows):
            vec = _decode_single_vector(raw, dim, np)
            if vec is not None:
                block[idx] = vec

    _normalize_rows_inplace(block, np)
    out_matrix[start_offset : start_offset + count] = block


class _CacheEntry:
    __slots__ = (
        "lock",
        "photo_ids",
        "id_to_index",
        "revisions",
        "matrix",
        "conn_tokens",
        "last_accessed",
    )

    def __init__(self, now: float) -> None:
        self.lock = threading.RLock()
        self.photo_ids: tuple[str, ...] = ()
        self.id_to_index: dict[str, int] = {}
        self.revisions: dict[str, str] = {}
        self.matrix: Any = None
        self.conn_tokens: dict[int, tuple[int, int, int]] = {}
        self.last_accessed: float = now

    @property
    def nbytes(self) -> int:
        return int(self.matrix.nbytes) if self.matrix is not None else 0

    def release(self) -> None:
        self.photo_ids = ()
        self.id_to_index.clear()
        self.revisions.clear()
        self.matrix = None
        self.conn_tokens.clear()


class SqliteVectorSearchCache:
    """Thread-safe in-process vector cache for SQLite with idle & LRU eviction."""

    def __init__(
        self,
        *,
        idle_seconds: float | None = None,
        max_memory_mb: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sweep_interval: float | None = None,
    ) -> None:
        self._idle_seconds = idle_seconds
        self._max_memory_mb = max_memory_mb
        self._clock = clock
        self._sweep_interval = sweep_interval
        self._global_lock = threading.Lock()
        self._entries: OrderedDict[tuple[Any, str], _CacheEntry] = OrderedDict()
        self._stop_event = threading.Event()
        self._sweeper_thread: threading.Thread | None = None

    @property
    def idle_seconds(self) -> float:
        if self._idle_seconds is not None:
            return self._idle_seconds
        return _env_float("TS_VECTOR_CACHE_IDLE_SECONDS", DEFAULT_IDLE_SECONDS)

    @property
    def max_memory_mb(self) -> float:
        if self._max_memory_mb is not None:
            return self._max_memory_mb
        return _env_float("TS_VECTOR_CACHE_MAX_MB", DEFAULT_MAX_MEMORY_MB)

    def _resolve_key(self, db: Session, user_id: UUID | str | None) -> tuple[tuple[Any, str], str | None]:
        bind = db.get_bind()
        url = getattr(bind, "url", None)
        db_file = getattr(url, "database", None) if url is not None else None
        if db_file and db_file != ":memory:":
            abs_path = os.path.normcase(os.path.abspath(db_file))
            try:
                ctime = os.stat(abs_path).st_ctime_ns
            except OSError:
                ctime = 0
            db_key: Any = ("file", abs_path, ctime)
        else:
            db_key = ("mem", id(bind))
        user_str = str(UUID(str(user_id))) if user_id is not None else None
        return (db_key, user_str or "__all__"), user_str

    def evict_expired(self, now: float | None = None) -> int:
        idle = self.idle_seconds
        if idle <= 0:
            return self._evict_all()
        current = self._clock() if now is None else now
        evicted = 0
        with self._global_lock:
            expired_keys = [
                key
                for key, entry in self._entries.items()
                if (current - entry.last_accessed) >= idle
            ]
            for key in expired_keys:
                entry = self._entries.pop(key, None)
                if entry is not None:
                    entry.release()
                    evicted += 1
        return evicted

    def _evict_all(self) -> int:
        with self._global_lock:
            count = len(self._entries)
            for entry in self._entries.values():
                entry.release()
            self._entries.clear()
            return count

    def clear(self) -> None:
        with self._global_lock:
            for entry in self._entries.values():
                entry.release()
            self._entries.clear()
            self._stop_event.set()

    def stats(self) -> dict[str, Any]:
        with self._global_lock:
            return {
                "entries": len(self._entries),
                "total_vectors": sum(len(e.photo_ids) for e in self._entries.values()),
                "total_bytes": sum(e.nbytes for e in self._entries.values()),
                "idle_seconds": self.idle_seconds,
                "max_memory_mb": self.max_memory_mb,
                "sweeper_alive": bool(self._sweeper_thread and self._sweeper_thread.is_alive()),
            }

    def _enforce_memory_budget_locked(self, protected_key: tuple[Any, str] | None = None) -> None:
        max_bytes = int(max(0.0, self.max_memory_mb) * 1024 * 1024)
        total = sum(entry.nbytes for entry in self._entries.values())
        if total <= max_bytes:
            return
        for key in list(self._entries.keys()):
            if total <= max_bytes or len(self._entries) <= 1:
                break
            if key == protected_key:
                continue
            entry = self._entries.pop(key, None)
            if entry is not None:
                total -= entry.nbytes
                entry.release()

    def _ensure_sweeper_locked(self) -> None:
        if not self._entries or self.idle_seconds <= 0:
            return
        if self._sweeper_thread is not None and self._sweeper_thread.is_alive():
            return
        self._stop_event.clear()
        thread = threading.Thread(
            target=self._sweeper_loop,
            name="SqliteVectorCacheReaper",
            daemon=True,
        )
        self._sweeper_thread = thread
        thread.start()

    def _sweeper_loop(self) -> None:
        while True:
            idle = self.idle_seconds
            if idle <= 0:
                self._evict_all()
                with self._global_lock:
                    self._sweeper_thread = None
                return
            interval = (
                self._sweep_interval
                if self._sweep_interval is not None
                else min(30.0, max(0.5, idle / 4.0))
            )
            if self._stop_event.wait(timeout=interval):
                with self._global_lock:
                    if not self._entries:
                        self._sweeper_thread = None
                        return
                    self._stop_event.clear()
                continue
            self.evict_expired()
            with self._global_lock:
                if not self._entries:
                    self._sweeper_thread = None
                    return

    @staticmethod
    def _scope_sql(user_str: str | None) -> tuple[str, str, str, tuple[Any, ...]]:
        if user_str is not None:
            where = (
                "FROM image_vectors iv "
                "JOIN photos p ON iv.photo_id = p.id "
                "WHERE p.owner_id = ? AND p.is_deleted = 0 AND p.is_public = 1"
            )
            params: tuple[Any, ...] = (user_str,)
        else:
            where = "FROM image_vectors iv"
            params = ()
        count_sql = f"SELECT COUNT(*) {where}"
        meta_sql = f"SELECT iv.photo_id, iv.content_revision {where}"
        full_sql = f"SELECT iv.photo_id, iv.content_revision, iv.embedding {where}"
        return count_sql, meta_sql, full_sql, params

    def _full_load(self, raw_conn, user_str: str | None, dim: int, np):
        count_sql, _, full_sql, params = self._scope_sql(user_str)
        total = int(raw_conn.execute(count_sql, params).fetchone()[0])
        if total == 0:
            return (), {}, {}, np.empty((0, dim), dtype=np.float32)

        matrix = np.empty((total, dim), dtype=np.float32)
        photo_ids: list[str] = []
        id_to_index: dict[str, int] = {}
        revisions: dict[str, str] = {}

        cursor = raw_conn.execute(full_sql, params)
        offset = 0
        while True:
            chunk = cursor.fetchmany(FETCH_CHUNK_SIZE)
            if not chunk:
                break
            chunk_len = len(chunk)
            if offset + chunk_len > matrix.shape[0]:
                grown = np.empty((offset + chunk_len, dim), dtype=np.float32)
                grown[:offset] = matrix[:offset]
                matrix = grown
            _decode_vectors_into(chunk, matrix, offset, dim, np)
            for local_i, (pid, rev, _) in enumerate(chunk):
                pid_str = str(pid)
                row_idx = offset + local_i
                photo_ids.append(pid_str)
                id_to_index[pid_str] = row_idx
                revisions[pid_str] = "" if rev is None else str(rev)
            offset += chunk_len

        if offset < matrix.shape[0]:
            matrix = matrix[:offset].copy()
        return tuple(photo_ids), id_to_index, revisions, matrix

    def _incremental_build(
        self,
        raw_conn,
        current_meta: list[tuple[Any, Any]],
        entry: _CacheEntry,
        dim: int,
        np,
    ):
        total = len(current_meta)
        if total == 0:
            return (), {}, {}, np.empty((0, dim), dtype=np.float32)

        old_revs = entry.revisions
        old_idx_map = entry.id_to_index
        old_mat = entry.matrix

        photo_ids: list[str] = []
        id_to_index: dict[str, int] = {}
        revisions: dict[str, str] = {}
        keep_old_indices: list[int] = []
        keep_new_indices: list[int] = []
        changed_targets: dict[str, int] = {}

        for new_idx, (pid, rev) in enumerate(current_meta):
            pid_str = str(pid)
            rev_str = "" if rev is None else str(rev)
            photo_ids.append(pid_str)
            id_to_index[pid_str] = new_idx
            revisions[pid_str] = rev_str
            if (
                old_mat is not None
                and old_mat.shape[1] == dim
                and old_revs.get(pid_str) == rev_str
                and pid_str in old_idx_map
            ):
                keep_old_indices.append(old_idx_map[pid_str])
                keep_new_indices.append(new_idx)
            else:
                changed_targets[pid_str] = new_idx

        new_mat = np.zeros((total, dim), dtype=np.float32)
        if keep_old_indices and old_mat is not None:
            new_mat[np.asarray(keep_new_indices, dtype=np.intp)] = old_mat[
                np.asarray(keep_old_indices, dtype=np.intp)
            ]

        if changed_targets:
            changed_pids = list(changed_targets.keys())
            for start in range(0, len(changed_pids), SQLITE_IN_BATCH):
                batch_pids = changed_pids[start : start + SQLITE_IN_BATCH]
                placeholders = ",".join("?" for _ in batch_pids)
                rows = raw_conn.execute(
                    f"SELECT photo_id, content_revision, embedding "
                    f"FROM image_vectors WHERE photo_id IN ({placeholders})",
                    batch_pids,
                ).fetchall()
                if not rows:
                    continue
                decoded = np.empty((len(rows), dim), dtype=np.float32)
                _decode_vectors_into(rows, decoded, 0, dim, np)
                for row_i, (pid, _, _) in enumerate(rows):
                    target_pos = changed_targets.get(str(pid))
                    if target_pos is not None:
                        new_mat[target_pos] = decoded[row_i]

        return tuple(photo_ids), id_to_index, revisions, new_mat

    def _get_snapshot(self, db: Session, user_id: UUID | str | None, dim: int, np):
        now = self._clock()
        self.evict_expired(now)

        key, user_str = self._resolve_key(db, user_id)
        idle_s = self.idle_seconds
        conn = db.connection()
        raw_conn = conn.connection.dbapi_connection
        bind_id = id(db.get_bind())
        raw_id = id(raw_conn)

        with self._global_lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = _CacheEntry(now)
                self._entries[key] = entry
            else:
                self._entries.move_to_end(key)
            entry.last_accessed = now

        with entry.lock:
            data_version = int(raw_conn.execute("PRAGMA data_version").fetchone()[0])
            total_changes = int(raw_conn.total_changes)
            in_tx = bool(raw_conn.in_transaction)
            tok = (bind_id, total_changes, data_version)

            if (
                not in_tx
                and entry.matrix is not None
                and entry.matrix.shape[1] == dim
                and entry.conn_tokens.get(raw_id) == tok
            ):
                entry.last_accessed = self._clock()
                photo_ids_snap = entry.photo_ids
                matrix_snap = entry.matrix
            elif in_tx:
                # Uncommitted transaction on caller's Session: never pollute shared cache
                # in case the caller rolls back later, but still reuse unchanged rows.
                entry.conn_tokens.clear()
                _, meta_sql, _, params = self._scope_sql(user_str)
                current_meta = raw_conn.execute(meta_sql, params).fetchall()
                photo_ids_snap, _, _, matrix_snap = self._incremental_build(
                    raw_conn, current_meta, entry, dim, np
                )
            else:
                if entry.matrix is None or entry.matrix.shape[1] != dim:
                    photo_ids_snap, id_map, revs, matrix_snap = self._full_load(
                        raw_conn, user_str, dim, np
                    )
                    entry.photo_ids = photo_ids_snap
                    entry.id_to_index = id_map
                    entry.revisions = revs
                    entry.matrix = matrix_snap
                    entry.conn_tokens = {raw_id: tok}
                else:
                    _, meta_sql, _, params = self._scope_sql(user_str)
                    current_meta = raw_conn.execute(meta_sql, params).fetchall()
                    old_revs = entry.revisions
                    changed_count = sum(
                        1
                        for pid, rev in current_meta
                        if old_revs.get(str(pid)) != ("" if rev is None else str(rev))
                    )
                    if changed_count == 0 and len(current_meta) == len(entry.photo_ids):
                        entry.conn_tokens[raw_id] = tok
                        photo_ids_snap = entry.photo_ids
                        matrix_snap = entry.matrix
                    elif changed_count > max(1024, len(current_meta) // 2):
                        photo_ids_snap, id_map, revs, matrix_snap = self._full_load(
                            raw_conn, user_str, dim, np
                        )
                        entry.photo_ids = photo_ids_snap
                        entry.id_to_index = id_map
                        entry.revisions = revs
                        entry.matrix = matrix_snap
                        entry.conn_tokens = {raw_id: tok}
                    else:
                        photo_ids_snap, id_map, revs, matrix_snap = self._incremental_build(
                            raw_conn, current_meta, entry, dim, np
                        )
                        entry.photo_ids = photo_ids_snap
                        entry.id_to_index = id_map
                        entry.revisions = revs
                        entry.matrix = matrix_snap
                        entry.conn_tokens = {raw_id: tok}
                entry.last_accessed = self._clock()

        with self._global_lock:
            if idle_s <= 0:
                removed = self._entries.pop(key, None)
                if removed is not None:
                    removed.release()
            elif key in self._entries:
                self._entries.move_to_end(key)
                self._enforce_memory_budget_locked(protected_key=key)
                self._ensure_sweeper_locked()

        return photo_ids_snap, matrix_snap

    def search(
        self,
        db: Session,
        embedding: List[float],
        limit: int = 10,
        offset: int = 0,
        threshold: Optional[float] = None,
        user_id: Optional[UUID] = None,
    ):
        import numpy as np
        from app.db.models.image_vector import ImageVector

        if limit <= 0:
            return []
        offset = max(0, int(offset))

        target = np.asarray(embedding, dtype=np.float32)
        if target.ndim != 1 or target.shape[0] == 0:
            return []
        dim = int(target.shape[0])

        photo_ids, matrix = self._get_snapshot(db, user_id, dim, np)
        total = len(photo_ids)
        if total == 0 or offset >= total:
            return []

        target_norm = float(np.linalg.norm(target))
        if not np.isfinite(target_norm) or target_norm <= 0.0:
            distances = np.ones(total, dtype=np.float64)
        else:
            query_unit = target / np.float32(target_norm)
            scores = matrix @ query_unit
            distances = 1.0 - scores.astype(np.float64)
            np.maximum(distances, 0.0, out=distances)

        if threshold is not None:
            cand_idx = np.flatnonzero(distances <= float(threshold))
            if len(cand_idx) <= offset:
                return []
            cand_dists = distances[cand_idx]
            k = min(len(cand_dists), offset + limit)
            if k < len(cand_dists):
                part = np.argpartition(cand_dists, k - 1)[:k]
                order = part[np.argsort(cand_dists[part], kind="stable")]
            else:
                order = np.argsort(cand_dists, kind="stable")
            chosen = order[offset:k]
            win_indices = cand_idx[chosen]
            win_dists = cand_dists[chosen]
        else:
            k = min(total, offset + limit)
            if k < total:
                part = np.argpartition(distances, k - 1)[:k]
                order = part[np.argsort(distances[part], kind="stable")]
            else:
                order = np.argsort(distances, kind="stable")
            win_indices = order[offset:k]
            win_dists = distances[win_indices]

        win_uuids = [UUID(photo_ids[int(idx)]) for idx in win_indices]
        if not win_uuids:
            return []

        vec_map = {}
        for start in range(0, len(win_uuids), SQLITE_IN_BATCH):
            chunk = win_uuids[start : start + SQLITE_IN_BATCH]
            for obj in db.query(ImageVector).filter(ImageVector.photo_id.in_(chunk)).all():
                vec_map[obj.photo_id] = obj

        return [
            (vec_map[uid], float(dist))
            for uid, dist in zip(win_uuids, win_dists)
            if uid in vec_map
        ]


sqlite_vector_cache = SqliteVectorSearchCache()
