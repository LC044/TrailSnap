"""Unit tests for SQLite in-process vector cache, incremental sync, idle eviction, and BLOB migration."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sqlite3
import struct
import time
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

import app.db.models  # noqa: F401
from app.crud.crud_vector import create_or_update_vector
from app.db.base import Base
from app.db.models.album import Album
from app.db.models.face import Face
from app.db.models.image_vector import ImageVector
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User
from app.service.sqlite_vector_cache import SqliteVectorSearchCache


pytestmark = [pytest.mark.smoke, pytest.mark.module_search]
SERVER_ROOT = Path(__file__).parents[2]


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture()
def sqlite_db(tmp_path):
    db_path = tmp_path / "vector_cache.sqlite"
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _configure(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    session = Session()
    try:
        yield session, db_path, Session
    finally:
        session.close()
        engine.dispose()


def _make_user(session, name: str = "u1") -> User:
    user = User(
        username=name,
        email=f"{name}@example.com",
        hashed_password="unused",
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def _make_photo_vec(
    session,
    owner_id,
    embedding: list[float],
    *,
    is_deleted: bool = False,
    is_hidden: bool = False,
    vault_id=None,
) -> Photo:
    pid = uuid4()
    photo = Photo(
        id=pid,
        filename=f"{pid.hex[:8]}.jpg",
        file_path=f"/photos/{pid.hex[:8]}.jpg",
        file_type=FileType.image,
        owner_id=owner_id,
        is_deleted=is_deleted,
        is_hidden=is_hidden,
        vault_id=vault_id,
    )
    session.add(photo)
    session.flush()
    session.add(ImageVector(photo_id=pid, embedding=embedding))
    return photo


def _basis(dim_index: int, value: float = 1.0) -> list[float]:
    vec = [0.0] * 512
    vec[dim_index] = value
    return vec


def test_vector_cache_ranking_pagination_threshold_and_mixed_legacy_json(sqlite_db):
    session, db_path, _ = sqlite_db
    user = _make_user(session, "ranker")
    p_exact = _make_photo_vec(session, user.id, _basis(0))
    p_half = _make_photo_vec(session, user.id, [0.6, 0.8] + [0.0] * 510)
    p_zero = _make_photo_vec(session, user.id, [0.0] * 512)
    session.commit()

    # Insert one legacy JSON-string vector directly via raw SQLite to verify mixed decoding.
    legacy_pid = uuid4()
    with sqlite3.connect(db_path) as raw:
        raw.execute(
            "INSERT INTO photos (id, filename, file_path, file_type, owner_id, is_hidden, is_deleted) "
            "VALUES (?, 'legacy.jpg', '/photos/legacy.jpg', 'image', ?, 0, 0)",
            (str(legacy_pid), str(user.id)),
        )
        raw.execute(
            "INSERT INTO image_vectors (photo_id, embedding, model_name, content_revision) "
            "VALUES (?, ?, 'legacy', 'rev-legacy')",
            (str(legacy_pid), json.dumps([0.8, 0.6] + [0.0] * 510)),
        )
        raw.commit()

    cache = SqliteVectorSearchCache(idle_seconds=60.0)
    try:
        res = cache.search(session, _basis(0), limit=10, offset=0, user_id=user.id)
        assert [obj.photo_id for obj, _ in res] == [p_exact.id, legacy_pid, p_half.id, p_zero.id]
        assert res[0][1] == pytest.approx(0.0, abs=1e-5)
        assert res[1][1] == pytest.approx(0.2, abs=1e-5)
        assert res[2][1] == pytest.approx(0.4, abs=1e-5)
        assert res[3][1] == pytest.approx(1.0, abs=1e-5)

        # Pagination (offset + limit)
        page2 = cache.search(session, _basis(0), limit=2, offset=1, user_id=user.id)
        assert [obj.photo_id for obj, _ in page2] == [legacy_pid, p_half.id]

        # Distance threshold filter
        close = cache.search(session, _basis(0), limit=10, threshold=0.25, user_id=user.id)
        assert [obj.photo_id for obj, _ in close] == [p_exact.id, legacy_pid]

        # Zero-norm query vector gives distance 1.0 for every row
        zero_res = cache.search(session, [0.0] * 512, limit=4, user_id=user.id)
        assert len(zero_res) == 4
        assert all(dist == pytest.approx(1.0) for _, dist in zero_res)
    finally:
        cache.clear()


def test_vector_cache_respects_visibility_and_incremental_sync_including_external_writes(sqlite_db):
    session, db_path, SessionFactory = sqlite_db
    user = _make_user(session, "syncer")
    other = _make_user(session, "other")
    vault = PrivacyVault(owner_id=user.id, password_hash=None)
    session.add(vault)
    session.flush()

    p1 = _make_photo_vec(session, user.id, _basis(0))
    _make_photo_vec(session, user.id, _basis(0), is_deleted=True)
    _make_photo_vec(session, user.id, _basis(0), is_hidden=True)
    _make_photo_vec(session, user.id, _basis(0), vault_id=vault.id)
    _make_photo_vec(session, other.id, _basis(0))
    session.commit()

    cache = SqliteVectorSearchCache(idle_seconds=60.0)
    try:
        # Initial cold load: only p1 is visible to user
        r1 = cache.search(session, _basis(0), limit=10, user_id=user.id)
        assert [obj.photo_id for obj, _ in r1] == [p1.id]
        assert cache.stats()["total_vectors"] == 1

        # Update p1's vector via create_or_update_vector (changes content_revision)
        create_or_update_vector(session, p1.id, _basis(1), model_name="clip-new")
        r2 = cache.search(session, _basis(1), limit=10, user_id=user.id)
        assert r2[0][0].photo_id == p1.id
        assert r2[0][1] == pytest.approx(0.0, abs=1e-5)

        # Simulate external worker process inserting a new photo & binary BLOB vector via separate connection
        ext_pid = uuid4()
        with sqlite3.connect(db_path) as ext_conn:
            ext_conn.execute(
                "INSERT INTO photos (id, filename, file_path, file_type, owner_id, is_hidden, is_deleted) "
                "VALUES (?, 'ext.jpg', '/photos/ext.jpg', 'image', ?, 0, 0)",
                (str(ext_pid), str(user.id)),
            )
            ext_conn.execute(
                "INSERT INTO image_vectors (photo_id, embedding, model_name, content_revision) "
                "VALUES (?, ?, 'clip-new', 'rev-ext-1')",
                (str(ext_pid), struct.pack("<512d", *_basis(0))),
            )
            ext_conn.commit()

        # Next query on a fresh session sees PRAGMA data_version change and incrementally adds ext_pid
        with SessionFactory() as s2:
            r3 = cache.search(s2, _basis(0), limit=10, user_id=user.id)
            assert [obj.photo_id for obj, _ in r3] == [ext_pid, p1.id]
            assert r3[0][1] == pytest.approx(0.0, abs=1e-5)
            assert cache.stats()["total_vectors"] == 2

        # Soft-delete p1 -> disappears on next query
        p1.is_deleted = True
        session.commit()
        r4 = cache.search(session, _basis(0), limit=10, user_id=user.id)
        assert [obj.photo_id for obj, _ in r4] == [ext_pid]
        assert cache.stats()["total_vectors"] == 1
    finally:
        cache.clear()


def test_vector_cache_handles_uncommitted_flush_and_rollback_without_pollution(sqlite_db):
    session, _, _ = sqlite_db
    user = _make_user(session, "txuser")
    p_committed = _make_photo_vec(session, user.id, _basis(1))
    session.commit()

    cache = SqliteVectorSearchCache(idle_seconds=60.0)
    try:
        assert [o.photo_id for o, _ in cache.search(session, _basis(0), limit=5, user_id=user.id)] == [p_committed.id]

        # Add uncommitted photo + vector and flush without committing
        p_temp = _make_photo_vec(session, user.id, _basis(0))
        session.flush()
        in_tx_res = cache.search(session, _basis(0), limit=5, user_id=user.id)
        assert [o.photo_id for o, _ in in_tx_res] == [p_temp.id, p_committed.id]

        # Rollback: p_temp must NOT linger in cache
        session.rollback()
        after_rb = cache.search(session, _basis(0), limit=5, user_id=user.id)
        assert [o.photo_id for o, _ in after_rb] == [p_committed.id]
    finally:
        cache.clear()


def test_vector_cache_idle_eviction_deterministic_clock_and_reload(sqlite_db):
    session, _, _ = sqlite_db
    user = _make_user(session, "idleclock")
    p1 = _make_photo_vec(session, user.id, _basis(0))
    session.commit()

    clock = _FakeClock(start=1000.0)
    cache = SqliteVectorSearchCache(idle_seconds=600.0, clock=clock, sweep_interval=3600.0)
    try:
        res = cache.search(session, _basis(0), limit=5, user_id=user.id)
        assert [o.photo_id for o, _ in res] == [p1.id]
        assert cache.stats()["entries"] == 1
        assert cache.stats()["total_bytes"] == 512 * 4

        # Access at t=1500 refreshes last_accessed; not expired at t=1700 (200s since last access)
        clock.advance(500.0)
        cache.search(session, _basis(0), limit=5, user_id=user.id)
        clock.advance(200.0)
        assert cache.evict_expired() == 0
        assert cache.stats()["entries"] == 1

        # Advance 401s more (total 601s idle) -> evicted and memory released
        clock.advance(401.0)
        assert cache.evict_expired() == 1
        assert cache.stats()["entries"] == 0
        assert cache.stats()["total_bytes"] == 0

        # Subsequent search transparently reloads from SQLite
        reloaded = cache.search(session, _basis(0), limit=5, user_id=user.id)
        assert [o.photo_id for o, _ in reloaded] == [p1.id]
        assert cache.stats()["entries"] == 1
    finally:
        cache.clear()


def test_vector_cache_background_reaper_evicts_and_stops_when_empty(sqlite_db):
    session, _, _ = sqlite_db
    user = _make_user(session, "reaper")
    _make_photo_vec(session, user.id, _basis(0))
    session.commit()

    cache = SqliteVectorSearchCache(idle_seconds=0.15, sweep_interval=0.05)
    try:
        cache.search(session, _basis(0), limit=5, user_id=user.id)
        assert cache.stats()["entries"] == 1
        assert cache.stats()["sweeper_alive"] is True

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            st = cache.stats()
            if st["entries"] == 0 and not st["sweeper_alive"]:
                break
            time.sleep(0.05)

        final_stats = cache.stats()
        assert final_stats["entries"] == 0
        assert final_stats["total_bytes"] == 0
        assert final_stats["sweeper_alive"] is False
    finally:
        cache.clear()


def test_vector_cache_lru_memory_budget_evicts_oldest_scope(sqlite_db):
    session, _, _ = sqlite_db
    u1 = _make_user(session, "lru1")
    u2 = _make_user(session, "lru2")
    _make_photo_vec(session, u1.id, _basis(0))
    _make_photo_vec(session, u2.id, _basis(1))
    session.commit()

    # Budget allows ~1 vector (2048 bytes), smaller than 2 entries (4096 bytes)
    cache = SqliteVectorSearchCache(idle_seconds=60.0, max_memory_mb=0.0025)
    try:
        cache.search(session, _basis(0), limit=5, user_id=u1.id)
        assert cache.stats()["entries"] == 1
        cache.search(session, _basis(1), limit=5, user_id=u2.id)
        assert cache.stats()["entries"] == 1
        assert cache.stats()["total_bytes"] == 512 * 4
    finally:
        cache.clear()


def test_sqlite_0032_migration_packs_legacy_json_to_blob_and_downgrades(tmp_path):
    db_path = tmp_path / "mig0032.sqlite"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)

    user_id = str(uuid4())
    photo_id = str(uuid4())
    album_id = str(uuid4())
    vec_values = [round(i / 512.0, 4) for i in range(512)]
    vec_json = json.dumps(vec_values)

    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO users (id, username, email, hashed_password, is_active, is_superuser, settings) "
            "VALUES (?, 'mig', 'mig@example.com', 'x', 1, 0, '{}')",
            (user_id,),
        )
        conn.exec_driver_sql(
            "INSERT INTO photos (id, filename, file_path, file_type, owner_id, is_hidden, is_deleted) "
            "VALUES (?, 'a.jpg', '/a.jpg', 'image', ?, 0, 0)",
            (photo_id, user_id),
        )
        conn.exec_driver_sql(
            "INSERT INTO image_vectors (photo_id, embedding, model_name, content_revision) "
            "VALUES (?, ?, 'clip', 'rev1')",
            (photo_id, vec_json),
        )
        conn.exec_driver_sql(
            "INSERT INTO albums (id, name, type, owner_id, query_embedding) "
            "VALUES (?, 'smart', 'smart', ?, ?)",
            (album_id, user_id, vec_json),
        )
        conn.exec_driver_sql(
            "INSERT INTO faces (photo_id, face_feature, is_deleted) VALUES (?, ?, 0)",
            (photo_id, vec_json),
        )

    mig_path = SERVER_ROOT / "alembic_sqlite/versions/vector_blob_sqlite_0032_store_vectors_as_binary_blob.py"
    spec = importlib.util.spec_from_file_location("vector_blob_sqlite_0032", mig_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            module.upgrade()
            # Idempotent second pass
            module.upgrade()

        for table, col in (("image_vectors", "embedding"), ("albums", "query_embedding"), ("faces", "face_feature")):
            typ, length = conn.exec_driver_sql(f"SELECT typeof({col}), length({col}) FROM {table}").fetchone()
            assert (typ, length) == ("blob", 512 * 8)

    # ORM reads back bit-exact float64 values
    Session = sessionmaker(bind=engine)
    with Session() as session:
        assert session.query(ImageVector).one().embedding == vec_values
        assert session.query(Album).one().query_embedding == vec_values
        assert session.query(Face).one().face_feature == vec_values

    # Downgrade restores JSON text
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            module.downgrade()
        typ = conn.exec_driver_sql("SELECT typeof(embedding) FROM image_vectors").scalar_one()
        raw_text = conn.exec_driver_sql("SELECT embedding FROM image_vectors").scalar_one()
        assert typ == "text"
        assert json.loads(raw_text) == vec_values

    engine.dispose()
