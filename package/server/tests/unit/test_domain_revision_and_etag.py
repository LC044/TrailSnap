"""Unit tests for domain revision bus, automatic ORM/worker cache invalidation, and ConditionalETagMiddleware."""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import app.db.models  # noqa: F401
from app.core import domain_revision, read_cache
from app.db.base import Base
from app.db.models.album import Album
from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.user import User
from app.db.session import SessionLocal
from app.middleware.http_cache import (
    ConditionalETagMiddleware,
    CustomGZipMiddleware,
    FieldsFilterMiddleware,
)
from app.service.task_event_stream import task_event_stream


@pytest.fixture(autouse=True)
def _clean_cache_state():
    read_cache.clear_read_cache()
    domain_revision.clear_domain_revisions()
    prev_force = read_cache._FORCE_ENABLE_IN_TESTS
    read_cache._FORCE_ENABLE_IN_TESTS = True
    try:
        yield
    finally:
        read_cache._FORCE_ENABLE_IN_TESTS = prev_force
        read_cache.clear_read_cache()
        domain_revision.clear_domain_revisions()


@pytest.fixture()
def isolated_sqlite_session(tmp_path):
    """Bind SessionLocal (and all its commit/rollback hooks) to a temporary SQLite DB.

    Works in CI server-unit where TS_DB_URL points to an unstarted PostgreSQL host
    and RAILWAY_DB_URL is unset.
    """
    sqlite_engine = create_engine(
        f"sqlite:///{(tmp_path / 'domain_rev.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=sqlite_engine)
    db = SessionLocal(bind=sqlite_engine)
    try:
        yield db
    finally:
        db.close()
        sqlite_engine.dispose()


def _create_test_user(db) -> User:
    uid = uuid.uuid4()
    user = User(
        id=uid,
        username=f"cache_user_{uid.hex[:8]}",
        email=f"cache_{uid.hex[:8]}@example.com",
        hashed_password="x",
    )
    db.add(user)
    db.commit()
    return user


def test_orm_commit_automatically_bumps_revisions_and_evicts_read_cache_while_rollback_and_tasks_do_not(
    isolated_sqlite_session,
):
    db = isolated_sqlite_session
    user = _create_test_user(db)
    revs_before = domain_revision.get_user_revisions(user.id)

    calls = 0

    def build_albums():
        nonlocal calls
        calls += 1
        return [a.name for a in db.query(Album).filter(Album.owner_id == user.id).all()]

    assert read_cache.cached_read(
        db, ("albums_list", str(user.id)), build_albums, ttl_seconds=60.0, namespace="albums"
    ) == []
    assert calls == 1
    # Cache hit
    assert read_cache.cached_read(
        db, ("albums_list", str(user.id)), build_albums, ttl_seconds=60.0, namespace="albums"
    ) == []
    assert calls == 1

    # 1. Rolled-back write must NOT bump domain revision or evict read_cache
    rolled_back_album = Album(id=uuid.uuid4(), name="RolledBack", owner_id=user.id, type="user")
    db.add(rolled_back_album)
    db.flush()
    db.rollback()

    assert domain_revision.get_user_revisions(user.id) == revs_before
    assert read_cache.cached_read(
        db, ("albums_list", str(user.id)), build_albums, ttl_seconds=60.0, namespace="albums"
    ) == []
    assert calls == 1

    # 2. Operational table commit (Task) must NOT evict gallery read_cache
    task_row = Task(
        id=uuid.uuid4(),
        type=TaskType.OCR.value,
        status=TaskStatus.PENDING.value,
        owner_id=user.id,
    )
    db.add(task_row)
    db.commit()
    assert domain_revision.get_user_revisions(user.id) == revs_before
    assert read_cache.cached_read(
        db, ("albums_list", str(user.id)), build_albums, ttl_seconds=60.0, namespace="albums"
    ) == []
    assert calls == 1

    # 3. Real domain write commit automatically bumps albums/photos/tickets and evicts read_cache
    committed_album = Album(id=uuid.uuid4(), name="SummerTrip", owner_id=user.id, type="user")
    db.add(committed_album)
    db.commit()

    revs_after = domain_revision.get_user_revisions(user.id)
    assert revs_after["albums"] > revs_before["albums"]
    assert revs_after["photos"] > revs_before["photos"]
    assert revs_after["tickets"] > revs_before["tickets"]
    # Unrelated domains remain untouched
    assert revs_after["faces"] == revs_before["faces"]

    assert read_cache.cached_read(
        db, ("albums_list", str(user.id)), build_albums, ttl_seconds=60.0, namespace="albums"
    ) == ["SummerTrip"]
    assert calls == 2


def test_worker_coalesce_window_absorbs_scan_burst_without_stale_tail(isolated_sqlite_session):
    db = isolated_sqlite_session
    owner_id = uuid.uuid4()
    builds = 0

    def builder():
        nonlocal builds
        builds += 1
        return builds

    assert read_cache.cached_read(
        db, ("timeline", str(owner_id)), builder, ttl_seconds=60.0, namespace="photos"
    ) == 1
    assert builds == 1

    # First worker invalidation evicts immediately (0ms delay for single task)
    read_cache.invalidate_user_cache(owner_id, {"photos"}, coalesce_window=0.25)
    assert read_cache.cached_read(
        db, ("timeline", str(owner_id)), builder, ttl_seconds=60.0, namespace="photos"
    ) == 2
    assert builds == 2

    # Burst of worker completions inside the 0.25s coalesce window caps TTL instead of immediate eviction
    read_cache.invalidate_user_cache(owner_id, {"photos"}, coalesce_window=0.25)
    assert read_cache.cached_read(
        db, ("timeline", str(owner_id)), builder, ttl_seconds=60.0, namespace="photos"
    ) == 2
    assert builds == 2

    # Once the coalesce window expires, entry automatically expires with zero stale tail
    time.sleep(0.30)
    assert read_cache.cached_read(
        db, ("timeline", str(owner_id)), builder, ttl_seconds=60.0, namespace="photos"
    ) == 3
    assert builds == 3


def test_task_event_stream_batches_worker_domain_rev_while_yielding_rest_domain_rev_immediately(monkeypatch):
    monkeypatch.setattr("app.service.task_event_stream.TASK_EVENT_INTERVAL", 0.05)

    class DummyRequest:
        def __init__(self):
            self.checks = 0

        async def is_disconnected(self) -> bool:
            self.checks += 1
            return self.checks > 10

    async def run():
        q: asyncio.Queue = asyncio.Queue()
        await q.put({
            "event": "domain.rev",
            "data": {
                "owner_id": "u1",
                "domains": ["photos"],
                "revisions": {"photos": 10, "locations": 5},
                "source": "worker",
            },
        })
        await q.put({
            "event": "domain.rev",
            "data": {
                "owner_id": "u1",
                "domains": ["locations"],
                "revisions": {"photos": 11, "locations": 12},
                "source": "worker",
            },
        })
        await q.put({
            "event": "domain.rev",
            "data": {
                "owner_id": "u1",
                "domains": ["albums"],
                "revisions": {"albums": 99},
                "source": "rest",
            },
        })

        emitted = []
        gen = task_event_stream(q, DummyRequest(), batch=True)
        # First yielded event must be the immediate REST domain.rev
        first = await gen.__anext__()
        emitted.append(first)
        # Second yielded event (after 50ms flush) is the merged task.batch containing 1 coalesced worker domain.rev
        second = await gen.__anext__()
        emitted.append(second)
        await gen.aclose()
        return emitted

    emitted = asyncio.run(run())
    assert emitted[0]["event"] == "domain.rev"
    assert emitted[0]["data"]["source"] == "rest"
    assert emitted[0]["data"]["domains"] == ["albums"]

    assert emitted[1]["event"] == "task.batch"
    batch_events = emitted[1]["data"]["events"]
    assert len(batch_events) == 1
    merged = batch_events[0]
    assert merged["event"] == "domain.rev"
    assert merged["data"]["domains"] == ["locations", "photos"]
    assert merged["data"]["revisions"] == {"photos": 11, "locations": 12}


def test_conditional_etag_middleware_returns_304_until_payload_mutates():
    mini_app = FastAPI()
    mini_app.add_middleware(FieldsFilterMiddleware)
    mini_app.add_middleware(ConditionalETagMiddleware)
    mini_app.add_middleware(CustomGZipMiddleware, minimum_size=500, compresslevel=3)

    state = {"count": 1, "items": ["item-" + str(i) for i in range(80)]}

    @mini_app.get("/api/sample")
    def get_sample():
        return {"code": 0, "data": state}

    @mini_app.get("/api/private-secret")
    def get_secret(response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return {"secret": True}

    client = TestClient(mini_app)

    r1 = client.get("/api/sample")
    assert r1.status_code == 200
    etag1 = r1.headers.get("etag")
    assert etag1 and etag1.startswith('W/"')
    assert r1.headers.get("cache-control") == "private, no-cache"
    assert r1.json()["data"]["count"] == 1

    # Conditional GET with matching weak ETag returns 304 Not Modified with empty body
    r2 = client.get("/api/sample", headers={"If-None-Match": etag1})
    assert r2.status_code == 304
    assert r2.content == b""
    assert r2.headers.get("etag") == etag1

    # Fields-filtered representation produces a distinct ETag from the unfiltered payload
    rf = client.get("/api/sample?fields=count", headers={"If-None-Match": etag1})
    assert rf.status_code == 200
    assert rf.json() == {"code": 0, "data": {"count": 1}}
    assert rf.headers.get("etag") != etag1

    # Mutating underlying state produces a fresh 200 + new ETag
    state["count"] = 2
    r3 = client.get("/api/sample", headers={"If-None-Match": etag1})
    assert r3.status_code == 200
    assert r3.headers.get("etag") != etag1
    assert r3.json()["data"]["count"] == 2

    # no-store responses never receive an ETag
    rs = client.get("/api/private-secret")
    assert rs.status_code == 200
    assert "etag" not in rs.headers
