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


def _normalize_rows_inplace(block, np):
    if block.shape[0] == 0:
        return np.empty(0, dtype=np.bool_)
    norms = np.linalg.norm(block, axis=1, keepdims=True)
    finite_rows = np.isfinite(block).all(axis=1, keepdims=True)
    valid = finite_rows & np.isfinite(norms) & (norms > 0)
    np.divide(block, norms, out=block, where=valid)
    valid_1d = valid.squeeze(-1)
    invalid_mask = ~valid_1d
    if invalid_mask.any():
        block[invalid_mask] = 0.0
    return valid_1d


def _decode_vectors_into(
    rows: list[tuple[Any, ...]],
    out_matrix,
    out_valid,
    start_offset: int,
    dim: int,
    np,
) -> None:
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
        for idx, row in enumerate(rows):
            vec = _decode_single_vector(row[2], dim, np)
            if vec is not None:
                block[idx] = vec

    valid_1d = _normalize_rows_inplace(block, np)
    out_matrix[start_offset : start_offset + count] = block
    out_valid[start_offset : start_offset + count] = valid_1d


class _CacheEntry:
    __slots__ = (
        "lock",
        "photo_ids",
        "id_to_index",
        "revisions",
        "matrix",
        "public_mask",
        "valid_mask",
        "conn_tokens",
        "last_accessed",
    )

    def __init__(self, now: float) -> None:
        self.lock = threading.RLock()
        self.photo_ids: tuple[str, ...] = ()
        self.id_to_index: dict[str, int] = {}
        self.revisions: dict[str, str] = {}
        self.matrix: Any = None
        self.public_mask: Any = None
        self.valid_mask: Any = None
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
        self.public_mask = None
        self.valid_mask = None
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

    def _resolve_key(
        self,
        db: Session,
        user_id: UUID | str | None,
        *,
        public_only: bool = True,
    ) -> tuple[tuple[Any, str, bool], str | None]:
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
        return (db_key, user_str or "__all__", bool(public_only)), user_str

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
    def _scope_sql(user_str: str | None, *, public_only: bool = True) -> tuple[str, str, str, tuple[Any, ...]]:
        if user_str is not None:
            # Use base columns (is_hidden = 0 AND vault_id IS NULL) instead of virtual column
            # p.is_public = 1 so SQLite satisfies count_sql and meta_sql 100% from covering index
            # ix_photos_owner_visible_id without 78k+ base-table heap page reads.
            pub_clause = " AND p.is_hidden = 0 AND p.vault_id IS NULL" if public_only else ""
            pub_select = "1" if public_only else "(CASE WHEN p.vault_id IS NULL AND p.is_hidden = 0 THEN 1 ELSE 0 END)"
            where = (
                "FROM image_vectors iv "
                "JOIN photos p ON iv.photo_id = p.id "
                f"WHERE p.owner_id = ? AND p.is_deleted = 0{pub_clause}"
            )
            params: tuple[Any, ...] = (user_str,)
            count_sql = f"SELECT COUNT(*) {where}"
            meta_sql = f"SELECT iv.photo_id, iv.content_revision, {pub_select} {where}"
            full_sql = f"SELECT iv.photo_id, iv.content_revision, iv.embedding, {pub_select} {where}"
        else:
            where = "FROM image_vectors iv"
            params = ()
            count_sql = f"SELECT COUNT(*) {where}"
            meta_sql = f"SELECT iv.photo_id, iv.content_revision, 1 {where}"
            full_sql = f"SELECT iv.photo_id, iv.content_revision, iv.embedding, 1 {where}"
        return count_sql, meta_sql, full_sql, params

    def _full_load(self, raw_conn, user_str: str | None, dim: int, np, *, public_only: bool = True):
        count_sql, _, full_sql, params = self._scope_sql(user_str, public_only=public_only)
        total = int(raw_conn.execute(count_sql, params).fetchone()[0])
        if total == 0:
            return (
                (),
                {},
                {},
                np.empty((0, dim), dtype=np.float32),
                np.empty(0, dtype=np.bool_),
                np.empty(0, dtype=np.bool_),
            )

        matrix = np.empty((total, dim), dtype=np.float32)
        public_mask = np.ones(total, dtype=np.bool_)
        valid_mask = np.zeros(total, dtype=np.bool_)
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
                new_size = offset + chunk_len
                grown = np.empty((new_size, dim), dtype=np.float32)
                grown[:offset] = matrix[:offset]
                matrix = grown
                grown_pub = np.ones(new_size, dtype=np.bool_)
                grown_pub[:offset] = public_mask[:offset]
                public_mask = grown_pub
                grown_val = np.zeros(new_size, dtype=np.bool_)
                grown_val[:offset] = valid_mask[:offset]
                valid_mask = grown_val
            _decode_vectors_into(chunk, matrix, valid_mask, offset, dim, np)
            for local_i, (pid, rev, _, is_pub) in enumerate(chunk):
                pid_str = str(pid)
                row_idx = offset + local_i
                photo_ids.append(pid_str)
                id_to_index[pid_str] = row_idx
                revisions[pid_str] = "" if rev is None else str(rev)
                public_mask[row_idx] = bool(is_pub)
            offset += chunk_len

        if offset < matrix.shape[0]:
            matrix = matrix[:offset].copy()
            public_mask = public_mask[:offset].copy()
            valid_mask = valid_mask[:offset].copy()
        return tuple(photo_ids), id_to_index, revisions, matrix, public_mask, valid_mask

    def _incremental_build(
        self,
        raw_conn,
        current_meta: list[tuple[Any, Any, Any]],
        entry: _CacheEntry,
        dim: int,
        np,
    ):
        total = len(current_meta)
        if total == 0:
            return (
                (),
                {},
                {},
                np.empty((0, dim), dtype=np.float32),
                np.empty(0, dtype=np.bool_),
                np.empty(0, dtype=np.bool_),
            )

        old_revs = entry.revisions
        old_idx_map = entry.id_to_index
        old_mat = entry.matrix
        old_valid = entry.valid_mask

        photo_ids: list[str] = []
        id_to_index: dict[str, int] = {}
        revisions: dict[str, str] = {}
        public_mask = np.ones(total, dtype=np.bool_)
        valid_mask = np.zeros(total, dtype=np.bool_)
        keep_old_indices: list[int] = []
        keep_new_indices: list[int] = []
        changed_targets: dict[str, int] = {}

        for new_idx, (pid, rev, is_pub) in enumerate(current_meta):
            pid_str = str(pid)
            rev_str = "" if rev is None else str(rev)
            photo_ids.append(pid_str)
            id_to_index[pid_str] = new_idx
            revisions[pid_str] = rev_str
            public_mask[new_idx] = bool(is_pub)
            if (
                old_mat is not None
                and old_mat.shape[1] == dim
                and old_valid is not None
                and old_revs.get(pid_str) == rev_str
                and pid_str in old_idx_map
            ):
                keep_old_indices.append(old_idx_map[pid_str])
                keep_new_indices.append(new_idx)
            else:
                changed_targets[pid_str] = new_idx

        new_mat = np.zeros((total, dim), dtype=np.float32)
        if keep_old_indices and old_mat is not None and old_valid is not None:
            new_arr = np.asarray(keep_new_indices, dtype=np.intp)
            old_arr = np.asarray(keep_old_indices, dtype=np.intp)
            new_mat[new_arr] = old_mat[old_arr]
            valid_mask[new_arr] = old_valid[old_arr]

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
                decoded_valid = np.zeros(len(rows), dtype=np.bool_)
                _decode_vectors_into(rows, decoded, decoded_valid, 0, dim, np)
                for row_i, (pid, _, _) in enumerate(rows):
                    target_pos = changed_targets.get(str(pid))
                    if target_pos is not None:
                        new_mat[target_pos] = decoded[row_i]
                        valid_mask[target_pos] = decoded_valid[row_i]

        return tuple(photo_ids), id_to_index, revisions, new_mat, public_mask, valid_mask

    def _get_snapshot(self, db: Session, user_id: UUID | str | None, dim: int, np, *, public_only: bool = True):
        now = self._clock()
        self.evict_expired(now)

        key, user_str = self._resolve_key(db, user_id, public_only=public_only)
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
                and entry.public_mask is not None
                and entry.valid_mask is not None
                and entry.conn_tokens.get(raw_id) == tok
            ):
                entry.last_accessed = self._clock()
                photo_ids_snap = entry.photo_ids
                id_map_snap = entry.id_to_index
                matrix_snap = entry.matrix
                public_snap = entry.public_mask
                valid_snap = entry.valid_mask
            elif in_tx:
                # Uncommitted transaction on caller's Session: never pollute shared cache
                # in case the caller rolls back later, but still reuse unchanged rows.
                entry.conn_tokens.clear()
                _, meta_sql, _, params = self._scope_sql(user_str, public_only=public_only)
                current_meta = raw_conn.execute(meta_sql, params).fetchall()
                (
                    photo_ids_snap,
                    id_map_snap,
                    _,
                    matrix_snap,
                    public_snap,
                    valid_snap,
                ) = self._incremental_build(raw_conn, current_meta, entry, dim, np)
            else:
                if entry.matrix is None or entry.matrix.shape[1] != dim:
                    (
                        photo_ids_snap,
                        id_map_snap,
                        revs,
                        matrix_snap,
                        public_snap,
                        valid_snap,
                    ) = self._full_load(raw_conn, user_str, dim, np, public_only=public_only)
                    entry.photo_ids = photo_ids_snap
                    entry.id_to_index = id_map_snap
                    entry.revisions = revs
                    entry.matrix = matrix_snap
                    entry.public_mask = public_snap
                    entry.valid_mask = valid_snap
                    entry.conn_tokens = {raw_id: tok}
                else:
                    _, meta_sql, _, params = self._scope_sql(user_str, public_only=public_only)
                    current_meta = raw_conn.execute(meta_sql, params).fetchall()
                    old_revs = entry.revisions
                    changed_count = sum(
                        1
                        for pid, rev, _ in current_meta
                        if old_revs.get(str(pid)) != ("" if rev is None else str(rev))
                    )
                    if changed_count == 0 and len(current_meta) == len(entry.photo_ids):
                        # Refresh public_mask without decoding any vectors.
                        pub = np.empty(len(current_meta), dtype=np.bool_)
                        old_idx = entry.id_to_index
                        same_order = True
                        for idx, (pid, _, is_pub) in enumerate(current_meta):
                            if old_idx.get(str(pid)) != idx:
                                same_order = False
                                break
                            pub[idx] = bool(is_pub)
                        if same_order:
                            entry.public_mask = pub
                            entry.conn_tokens[raw_id] = tok
                            photo_ids_snap = entry.photo_ids
                            id_map_snap = entry.id_to_index
                            matrix_snap = entry.matrix
                            public_snap = entry.public_mask
                            valid_snap = entry.valid_mask
                        else:
                            (
                                photo_ids_snap,
                                id_map_snap,
                                revs,
                                matrix_snap,
                                public_snap,
                                valid_snap,
                            ) = self._incremental_build(raw_conn, current_meta, entry, dim, np)
                            entry.photo_ids = photo_ids_snap
                            entry.id_to_index = id_map_snap
                            entry.revisions = revs
                            entry.matrix = matrix_snap
                            entry.public_mask = public_snap
                            entry.valid_mask = valid_snap
                            entry.conn_tokens = {raw_id: tok}
                    elif changed_count > max(1024, len(current_meta) // 2):
                        (
                            photo_ids_snap,
                            id_map_snap,
                            revs,
                            matrix_snap,
                            public_snap,
                            valid_snap,
                        ) = self._full_load(raw_conn, user_str, dim, np, public_only=public_only)
                        entry.photo_ids = photo_ids_snap
                        entry.id_to_index = id_map_snap
                        entry.revisions = revs
                        entry.matrix = matrix_snap
                        entry.public_mask = public_snap
                        entry.valid_mask = valid_snap
                        entry.conn_tokens = {raw_id: tok}
                    else:
                        (
                            photo_ids_snap,
                            id_map_snap,
                            revs,
                            matrix_snap,
                            public_snap,
                            valid_snap,
                        ) = self._incremental_build(raw_conn, current_meta, entry, dim, np)
                        entry.photo_ids = photo_ids_snap
                        entry.id_to_index = id_map_snap
                        entry.revisions = revs
                        entry.matrix = matrix_snap
                        entry.public_mask = public_snap
                        entry.valid_mask = valid_snap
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

        return photo_ids_snap, id_map_snap, matrix_snap, public_snap, valid_snap

    def _score_small_cold_candidates(
        self,
        db: Session,
        target,
        dim: int,
        user_str: str | None,
        public_only: bool,
        candidate_ids: set[str],
        max_distance: Optional[float],
        strict_less: bool,
        zero_distance: float,
        limit: Optional[int],
        offset: int,
        tie_break_photo_id_asc: bool,
        np,
    ) -> list[tuple[UUID, float]]:
        cand_list = list(candidate_ids)
        if not cand_list:
            return []
        conn = db.connection()
        raw_conn = conn.connection.dbapi_connection
        placeholders = ",".join("?" for _ in cand_list)
        if user_str is not None:
            pub_clause = " AND p.is_public = 1" if public_only else ""
            sql = (
                "SELECT iv.photo_id, iv.content_revision, iv.embedding "
                "FROM image_vectors iv "
                "JOIN photos p ON iv.photo_id = p.id "
                f"WHERE p.owner_id = ? AND p.is_deleted = 0{pub_clause} "
                f"AND iv.photo_id IN ({placeholders})"
            )
            params: list[Any] = [user_str, *cand_list]
        else:
            sql = (
                "SELECT iv.photo_id, iv.content_revision, iv.embedding "
                f"FROM image_vectors iv WHERE iv.photo_id IN ({placeholders})"
            )
            params = cand_list

        rows = raw_conn.execute(sql, params).fetchall()
        if not rows:
            return []

        mat = np.empty((len(rows), dim), dtype=np.float32)
        valid = np.zeros(len(rows), dtype=np.bool_)
        _decode_vectors_into(rows, mat, valid, 0, dim, np)
        pids = [str(r[0]) for r in rows]
        return self._rank_from_arrays(
            pids,
            mat,
            valid,
            target,
            max_distance=max_distance,
            strict_less=strict_less,
            zero_distance=zero_distance,
            limit=limit,
            offset=offset,
            tie_break_photo_id_asc=tie_break_photo_id_asc,
            np=np,
        )

    @staticmethod
    def _rank_from_arrays(
        photo_ids,
        matrix,
        valid_mask,
        target,
        *,
        max_distance: Optional[float],
        strict_less: bool,
        zero_distance: float,
        limit: Optional[int],
        offset: int,
        tie_break_photo_id_asc: bool,
        np,
    ) -> list[tuple[UUID, float]]:
        total = len(photo_ids)
        if total == 0 or offset >= total:
            return []

        target_norm = float(np.linalg.norm(target))
        if not np.isfinite(target_norm) or target_norm <= 0.0:
            distances = np.full(total, float(zero_distance), dtype=np.float64)
        else:
            query_unit = target / np.float32(target_norm)
            scores = matrix @ query_unit
            distances = 1.0 - scores.astype(np.float64)
            if not valid_mask.all():
                distances[~valid_mask] = float(zero_distance)
            if zero_distance <= 1.0:
                np.maximum(distances, 0.0, out=distances)

        if max_distance is not None:
            thresh = float(max_distance)
            if strict_less:
                cand_idx = np.flatnonzero(distances < thresh)
            else:
                cand_idx = np.flatnonzero(distances <= thresh)
            if len(cand_idx) <= offset:
                return []
            cand_dists = distances[cand_idx]
            if tie_break_photo_id_asc:
                pairs = [(float(cand_dists[i]), photo_ids[int(cand_idx[i])]) for i in range(len(cand_idx))]
                pairs.sort(key=lambda item: (item[0], item[1]))
                sliced = pairs[offset:] if limit is None else pairs[offset : offset + limit]
                return [(UUID(pid), dist) for dist, pid in sliced]
            if limit is not None:
                k = min(len(cand_dists), offset + limit)
                if k < len(cand_dists):
                    part = np.argpartition(cand_dists, k - 1)[:k]
                    order = part[np.argsort(cand_dists[part], kind="stable")]
                else:
                    order = np.argsort(cand_dists, kind="stable")
                chosen = order[offset:k]
            else:
                order = np.argsort(cand_dists, kind="stable")
                chosen = order[offset:]
            win_indices = cand_idx[chosen]
            win_dists = cand_dists[chosen]
        else:
            if tie_break_photo_id_asc:
                pairs = [(float(distances[i]), photo_ids[i]) for i in range(total)]
                pairs.sort(key=lambda item: (item[0], item[1]))
                sliced = pairs[offset:] if limit is None else pairs[offset : offset + limit]
                return [(UUID(pid), dist) for dist, pid in sliced]
            if limit is not None:
                k = min(total, offset + limit)
                if k < total:
                    part = np.argpartition(distances, k - 1)[:k]
                    order = part[np.argsort(distances[part], kind="stable")]
                else:
                    order = np.argsort(distances, kind="stable")
                win_indices = order[offset:k]
            else:
                order = np.argsort(distances, kind="stable")
                win_indices = order[offset:]
            win_dists = distances[win_indices]

        return [
            (UUID(photo_ids[int(idx)]), float(dist))
            for idx, dist in zip(win_indices, win_dists)
        ]

    def rank_ids(
        self,
        db: Session,
        embedding: List[float],
        *,
        user_id: Optional[UUID] = None,
        public_only: bool = True,
        max_distance: Optional[float] = None,
        strict_less: bool = False,
        zero_distance: float = 1.0,
        candidate_ids: Optional[set[str]] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        tie_break_photo_id_asc: bool = False,
    ) -> list[tuple[UUID, float]]:
        """Rank matching photo UUIDs by cosine distance without hydrating ORM rows."""
        import numpy as np

        if limit is not None and limit <= 0:
            return []
        if candidate_ids is not None and len(candidate_ids) == 0:
            return []
        offset = max(0, int(offset))

        target = np.asarray(embedding, dtype=np.float32)
        if target.ndim != 1 or target.shape[0] == 0:
            return []
        dim = int(target.shape[0])

        # Fast path: when evaluating a tiny candidate set (e.g., 1-64 photos on
        # upload/metadata write) while the cache is cold, fetch just those rows
        # by PK instead of warming a 100k-row matrix into memory.
        if candidate_ids is not None and len(candidate_ids) <= 64:
            key, user_str = self._resolve_key(db, user_id, public_only=public_only)
            with self._global_lock:
                warm_entry = self._entries.get(key)
                is_warm = warm_entry is not None and warm_entry.matrix is not None
            if not is_warm:
                return self._score_small_cold_candidates(
                    db,
                    target,
                    dim,
                    user_str,
                    public_only,
                    candidate_ids,
                    max_distance,
                    strict_less,
                    zero_distance,
                    limit,
                    offset,
                    tie_break_photo_id_asc,
                    np,
                )

        photo_ids, id_map, matrix, public_mask, valid_mask = self._get_snapshot(
            db, user_id, dim, np, public_only=public_only
        )
        total = len(photo_ids)
        if total == 0:
            return []

        if candidate_ids is not None:
            sub_indices = [
                idx
                for pid in candidate_ids
                if (idx := id_map.get(pid)) is not None
                and (not public_only or user_id is None or bool(public_mask[idx]))
            ]
            if not sub_indices:
                return []
            idx_arr = np.asarray(sub_indices, dtype=np.intp)
            sub_pids = [photo_ids[i] for i in sub_indices]
            return self._rank_from_arrays(
                sub_pids,
                matrix[idx_arr],
                valid_mask[idx_arr],
                target,
                max_distance=max_distance,
                strict_less=strict_less,
                zero_distance=zero_distance,
                limit=limit,
                offset=offset,
                tie_break_photo_id_asc=tie_break_photo_id_asc,
                np=np,
            )

        if public_only and user_id is not None and not public_mask.all():
            pub_indices = np.flatnonzero(public_mask)
            if len(pub_indices) == 0:
                return []
            sub_pids = [photo_ids[int(i)] for i in pub_indices]
            return self._rank_from_arrays(
                sub_pids,
                matrix[pub_indices],
                valid_mask[pub_indices],
                target,
                max_distance=max_distance,
                strict_less=strict_less,
                zero_distance=zero_distance,
                limit=limit,
                offset=offset,
                tie_break_photo_id_asc=tie_break_photo_id_asc,
                np=np,
            )

        return self._rank_from_arrays(
            photo_ids,
            matrix,
            valid_mask,
            target,
            max_distance=max_distance,
            strict_less=strict_less,
            zero_distance=zero_distance,
            limit=limit,
            offset=offset,
            tie_break_photo_id_asc=tie_break_photo_id_asc,
            np=np,
        )

    def search(
        self,
        db: Session,
        embedding: List[float],
        limit: int = 10,
        offset: int = 0,
        threshold: Optional[float] = None,
        user_id: Optional[UUID] = None,
    ):
        from app.db.models.image_vector import ImageVector

        ranked = self.rank_ids(
            db,
            embedding,
            user_id=user_id,
            public_only=True,
            max_distance=threshold,
            strict_less=False,
            zero_distance=1.0,
            limit=limit,
            offset=offset,
        )
        if not ranked:
            return []

        from sqlalchemy.orm import defer
        win_uuids = [uid for uid, _ in ranked]
        vec_map = {}
        for start in range(0, len(win_uuids), SQLITE_IN_BATCH):
            chunk = win_uuids[start : start + SQLITE_IN_BATCH]
            for obj in db.query(ImageVector).options(defer(ImageVector.embedding)).filter(ImageVector.photo_id.in_(chunk)).all():
                vec_map[obj.photo_id] = obj

        return [
            (vec_map[uid], float(dist))
            for uid, dist in ranked
            if uid in vec_map
        ]


sqlite_vector_cache = SqliteVectorSearchCache()
