"""REQ-311: Regression tests for Windows gallery watch LastAccessTime noise and SQLite writer-lock contention."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import threading
import time
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.models.photo import FileType, Photo
from app.db.models.photo_color import PhotoColor
from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.user import User
from app.schemas.metadata import PhotoMetadataCreate
from app.schemas.photo import PhotoCreate
from app.service import gallery_sync, gallery_watch as watcher, task_worker
from app.service.tasks import basic as basic_tasks, metadata as metadata_tasks
from app.service.tasks.ai_runtime import AIBatchSession
from app.service.tasks.scan import ScanFolderStrategy

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


SQLITE_LOCKED_ERROR = (
    "(sqlite3.OperationalError) database is locked\n"
    "[SQL: UPDATE tasks SET status=?, updated_at=CURRENT_TIMESTAMP WHERE tasks.id = ?]"
)


def _bump_windows_last_access_only(path) -> None:
    """Update only LastAccessTime via Win32 SetFileTime(..., lpLastWriteTime=NULL).

    Python's ``os.utime(p, (atime, mtime))`` passes a non-NULL ``lpLastWriteTime``
    (with float rounding) to ``SetFileTime``, which triggers ``FILE_NOTIFY_CHANGE_LAST_WRITE``.
    Real file reads in NTFS only touch ``LastAccessTime``.
    """
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    FILE_WRITE_ATTRIBUTES = 0x0100
    OPEN_EXISTING = 3
    FILE_SHARE_ALL = 0x01 | 0x02 | 0x04
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateFileW(
        str(path), FILE_WRITE_ATTRIBUTES, FILE_SHARE_ALL, None, OPEN_EXISTING, 0, None
    )
    if handle in (-1, wintypes.HANDLE(-1).value):
        return
    try:
        # Advance FILETIME by +1 hour from current wall clock (100ns ticks since 1601-01-01).
        ticks = int((time.time() + 3600 + 11644473600) * 10_000_000)
        atime = wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)
        kernel32.SetFileTime(handle, None, ctypes.byref(atime), None)
    finally:
        kernel32.CloseHandle(handle)


def test_native_observer_ignores_read_and_atime_updates_but_detects_real_writes(tmp_path):
    """Reading a photo or updating only LastAccessTime must not mark the watched gallery dirty."""
    root = os.path.abspath(str(tmp_path))
    photo_path = tmp_path / "sample.jpg"
    photo_path.write_bytes(b"initial-jpeg-bytes")

    watch = watcher.GalleryWatch(root)
    changed_event = threading.Event()
    original_mark = watch.mark

    def tracked_mark(folder):
        original_mark(folder)
        changed_event.set()

    watch.mark = tracked_mark
    handler = watcher.GalleryEvents(watch)
    observer = watcher.Observer()
    watch.observer = observer
    try:
        observer.schedule(handler, root, recursive=True)
        observer.start()
        time.sleep(0.15)
        watch.dirty.clear()
        changed_event.clear()

        # Simulate background task reads + explicit NTFS LastAccessTime-only update.
        for _ in range(5):
            assert photo_path.read_bytes() == b"initial-jpeg-bytes"
        _bump_windows_last_access_only(photo_path)

        assert not changed_event.wait(timeout=0.4), "Pure read / LastAccessTime update triggered gallery dirty mark"
        assert watch.dirty == set()

        # Real file content modification must still trigger dirty mark promptly.
        photo_path.write_bytes(b"modified-jpeg-bytes-payload")
        assert changed_event.wait(timeout=5.0)
        assert watch.dirty == {root}
    finally:
        watch.stop_observer()


def test_cancel_path_tasks_projects_columns_without_hydrating_unmatched_orm_rows(face_sqlite_session, tmp_path):
    """cancel_path_tasks should cancel matched rows without hydrating all active Task ORM instances."""
    db = face_sqlite_session
    user = User(id=uuid4(), username=str(uuid4()), settings={})
    db.add(user)
    db.commit()

    doomed_dir = tmp_path / "detached"
    keep_dir = tmp_path / "kept"
    doomed_path = str(doomed_dir / "a.jpg")
    keep_path = str(keep_dir / "b.jpg")

    doomed_task = Task(
        type=TaskType.PROCESS_BASIC,
        status=TaskStatus.PENDING,
        owner_id=user.id,
        payload={"file_path": doomed_path},
    )
    unmatched_tasks = [
        Task(
            type=TaskType.EXTRACT_METADATA,
            status=TaskStatus.PENDING,
            owner_id=user.id,
            payload={"file_path": keep_path, "raw_metadata": {"blob": "x" * 2048, "idx": idx}},
        )
        for idx in range(10)
    ]
    db.add(doomed_task)
    db.add_all(unmatched_tasks)
    db.commit()

    doomed_id = doomed_task.id
    unmatched_ids = {t.id for t in unmatched_tasks}
    # Keep only doomed_task in the session identity map; expunge unmatched tasks
    # so we can assert cancel_path_tasks does not re-hydrate them into memory.
    for item in unmatched_tasks:
        db.expunge(item)

    cancelled_count = gallery_sync.cancel_path_tasks(
        db,
        user.id,
        lambda path: path.startswith(str(doomed_dir)),
    )
    assert cancelled_count == 1
    assert doomed_task.status == TaskStatus.CANCELLED
    assert doomed_task not in db.dirty

    hydrated_task_ids = {
        obj.id for obj in db.identity_map.values() if isinstance(obj, Task)
    }
    assert hydrated_task_ids == {doomed_id}
    assert hydrated_task_ids.isdisjoint(unmatched_ids)
    db.commit()

    assert db.get(Task, doomed_id).status == TaskStatus.CANCELLED
    assert db.query(Task).filter(Task.id.in_(unmatched_ids), Task.status == TaskStatus.PENDING).count() == 10


def test_create_tasks_for_new_files_treats_failed_process_basic_as_known(face_sqlite_session, tmp_path, monkeypatch):
    """A failed PROCESS_BASIC row should not cause rescans to re-lock and insert duplicate rows."""
    db = face_sqlite_session
    root = tmp_path / "gallery"
    root.mkdir()
    failed_file = root / "failed.jpg"
    failed_file.write_bytes(b"img")

    user = User(
        id=uuid4(),
        username=str(uuid4()),
        settings={"storage": {"external_directories": [str(root)]}},
    )
    db.add(user)
    db.add(
        Task(
            type=TaskType.PROCESS_BASIC,
            status=TaskStatus.FAILED,
            owner_id=user.id,
            error=SQLITE_LOCKED_ERROR,
            payload={
                "file_path": str(failed_file),
                "scan_path_key": gallery_sync.path_key(str(failed_file)),
                "user_id": str(user.id),
            },
        )
    )
    db.commit()

    lock_calls = []
    original_lock = gallery_sync.lock_user

    def spy_lock(*args, **kwargs):
        lock_calls.append(args)
        return original_lock(*args, **kwargs)

    monkeypatch.setattr(gallery_sync, "lock_user", spy_lock)
    asyncio.run(ScanFolderStrategy()._create_tasks_for_new_files(str(user.id), {str(failed_file)}, None, db))

    assert lock_calls == []
    assert db.query(Task).filter(Task.type == TaskType.PROCESS_BASIC).count() == 1


def test_extract_metadata_batch_decodes_thumbnail_colors_outside_write_lock(face_sqlite_session, tmp_path, monkeypatch):
    """_extract_metadata_batch must finish thumbnail color disk reads before BEGIN IMMEDIATE."""
    db = face_sqlite_session
    user = User(id=uuid4(), username=str(uuid4()), settings={})
    photo = Photo(
        id=uuid4(),
        owner_id=user.id,
        file_path=str(tmp_path / "color.jpg"),
        filename="color.jpg",
        file_type=FileType.image,
        photo_time=datetime.now(),
    )
    db.add_all([user, photo])
    db.commit()

    in_write_tx = [False]
    color_read_states = []
    original_begin_write = AIBatchSession.begin_write

    def tracked_begin_write(self):
        in_write_tx[0] = True
        return original_begin_write(self)

    def fake_extract_color(target_photo):
        color_read_states.append(in_write_tx[0])
        return {
            "dominant_colors": ["#112233"],
            "brightness": 0.5,
            "saturation": 0.4,
            "emotion_hint": "calm",
        }

    monkeypatch.setattr(AIBatchSession, "begin_write", tracked_begin_write)
    monkeypatch.setattr(metadata_tasks, "_extract_photo_color_info", fake_extract_color)
    monkeypatch.setattr(
        metadata_tasks,
        "extract_task_metadata",
        lambda data, p: {"success": True, "meta": {"exif_info": {}}},
    )

    results = metadata_tasks._extract_metadata_batch(
        db.get_bind(),
        [{"task_id": uuid4(), "task_type": TaskType.EXTRACT_METADATA, "photo_id": photo.id, "file_path": photo.file_path}],
    )

    assert results[0]["status"] == "completed"
    assert color_read_states == [False], "Thumbnail color disk read executed inside BEGIN IMMEDIATE write lock"
    db.expire_all()
    saved_color = db.query(PhotoColor).filter(PhotoColor.photo_id == photo.id).one()
    assert saved_color.dominant_colors == ["#112233"]


def test_basic_handle_completion_checks_filesystem_before_lock_user(face_sqlite_session, tmp_path, monkeypatch):
    """BasicTaskStrategy.handle_completion must probe os.path.isfile before acquiring lock_user."""
    db = face_sqlite_session
    root = tmp_path / "ext"
    root.mkdir()
    media = root / "ok.jpg"
    media.write_bytes(b"jpeg")
    user = User(
        id=uuid4(),
        username=str(uuid4()),
        settings={
            "storage": {
                "external_directories": [str(root)],
                "photo_storage_path": str(tmp_path / "managed"),
            }
        },
    )
    db.add(user)
    db.commit()

    locked = [False]
    isfile_lock_states = []
    original_lock = gallery_sync.lock_user
    original_isfile = basic_tasks.os.path.isfile

    def tracked_lock(*args, **kwargs):
        locked[0] = True
        return original_lock(*args, **kwargs)

    def tracked_isfile(path):
        if str(path) == str(media):
            isfile_lock_states.append(locked[0])
        return original_isfile(path)

    monkeypatch.setattr(gallery_sync, "lock_user", tracked_lock)
    monkeypatch.setattr(basic_tasks.os.path, "isfile", tracked_isfile)

    item = {
        "task_id": uuid4(),
        "task_type": TaskType.PROCESS_BASIC,
        "status": TaskStatus.COMPLETED,
        "result": {
            "photo_create_data": {
                "user_id": str(user.id),
                "photo_id": uuid4(),
                "file_path": str(media),
                "photo": PhotoCreate(filename="ok.jpg", file_type=FileType.image, photo_time=datetime.now(), size=4),
                "metadata": PhotoMetadataCreate(exif_info="{}"),
            }
        },
    }
    worker_ctx = SimpleNamespace(scan_status={"added": 0, "processed_files": 0})
    asyncio.run(basic_tasks.BasicTaskStrategy().handle_completion(worker_ctx, [item], db))
    db.commit()

    assert isfile_lock_states == [False]
    assert db.query(Photo).filter(Photo.owner_id == user.id).count() == 1


def test_sqlite_lock_errors_are_classified_as_retryable():
    assert task_worker.TaskWorker._is_retryable_error(SQLITE_LOCKED_ERROR) is True
    assert task_worker.TaskWorker._is_retryable_error("sqlite3.OperationalError: database table is locked") is True


def test_claim_commit_database_locked_leaves_tasks_pending_and_records_overload(face_sqlite_session, monkeypatch):
    """If claiming PENDING -> PROCESSING hits database is locked, tasks stay PENDING and concurrency backs off."""
    db = face_sqlite_session
    bind = db.get_bind()
    tasks = [
        Task(type=TaskType.PROCESS_BASIC, status=TaskStatus.PENDING, payload={"file_path": f"/p/{i}.jpg"})
        for i in range(4)
    ]
    db.add_all(tasks)
    db.commit()
    task_ids = [t.id for t in tasks]

    def locked_session():
        session = Session(bind)
        original_commit = session.commit

        def failing_commit():
            raise OperationalError(
                "UPDATE tasks SET status=?, updated_at=CURRENT_TIMESTAMP WHERE tasks.id = ?",
                [],
                sqlite3.OperationalError("database is locked"),
            )

        session.commit = failing_commit
        session._orig_commit = original_commit
        return session

    monkeypatch.setattr(task_worker, "SessionLocal", locked_session)

    overload_events = []

    class DummyLimiter:
        async def ensure_capacity(self, floor):
            return None

        async def acquire(self, count=1):
            return None

        async def release(self):
            return None

        async def record_overload(self, reason, floor=1):
            overload_events.append((reason, floor))

        async def record_success(self):
            return None

    worker = task_worker.TaskWorker.__new__(task_worker.TaskWorker)
    worker.batch_pool = None
    worker.paused_categories = set()
    worker.import_priority_active = False
    worker.last_active_time = {}
    worker.reserved_task_ids = set(task_ids)
    worker.result_queue = asyncio.Queue()
    worker._resource_limiter = lambda _key: DummyLimiter()
    worker._import_cpu_floor = lambda: 4
    worker.wake = lambda: None

    async def fast_sleep(_delay):
        return None

    monkeypatch.setattr(task_worker.asyncio, "sleep", fast_sleep)

    task_infos = [{"id": tid, "type": TaskType.PROCESS_BASIC, "resource_key": "cpu"} for tid in task_ids]
    with patch.object(task_worker.system_config.config.task, "adaptive_concurrency", True):
        asyncio.run(worker.execute_batch_task_wrapper(task_infos, "CPU"))

    assert worker.result_queue.empty(), "Unclaimed locked tasks must not be pushed to result_queue as FAILED"
    assert overload_events == [("transient_failure", 1)]
    assert worker.reserved_task_ids == set()

    db.expire_all()
    persisted = db.query(Task).filter(Task.id.in_(task_ids)).all()
    assert len(persisted) == 4
    assert all(row.status == TaskStatus.PENDING for row in persisted)
    assert all((row.attempt_count or 0) == 0 for row in persisted)


def test_execution_database_locked_falls_back_to_deferred_pending_flush_when_retry_commit_also_locks(
    face_sqlite_session, monkeypatch
):
    """If both strategy execution and direct _schedule_retry commit hit database is locked, result_loop resets to PENDING."""
    db = face_sqlite_session
    bind = db.get_bind()
    task = Task(type=TaskType.EXTRACT_METADATA, status=TaskStatus.PENDING, payload={"photo_id": str(uuid4())})
    db.add(task)
    db.commit()
    task_id = task.id

    commit_calls = [0]

    def flaky_session():
        session = Session(bind)
        real_commit = session.commit

        def commit_once_then_lock():
            commit_calls[0] += 1
            if commit_calls[0] == 1:
                return real_commit()
            raise OperationalError(
                "UPDATE tasks SET status=?",
                [],
                sqlite3.OperationalError("database is locked"),
            )

        session.commit = commit_once_then_lock
        return session

    monkeypatch.setattr(task_worker, "SessionLocal", flaky_session)

    worker = task_worker.TaskWorker.__new__(task_worker.TaskWorker)
    worker.paused_categories = set()
    worker.import_priority_active = False
    worker._publish = lambda *_args, **_kwargs: None

    async def locked_process_batch(*_args, **_kwargs):
        raise OperationalError("UPDATE photo_metadata ...", [], sqlite3.OperationalError("database is locked"))

    strategy = task_worker.TaskStrategyFactory.get_strategy(TaskType.EXTRACT_METADATA)
    monkeypatch.setattr(strategy, "process_batch", locked_process_batch)

    results, outcome = worker._execute_batch_sync([{"id": task_id, "type": TaskType.EXTRACT_METADATA}])
    assert outcome == "overload"
    assert len(results) == 1
    assert results[0]["status"] == TaskStatus.PENDING
    assert results[0]["attempt_count"] == 1
    assert "重试" in results[0]["error"]

    # Restore healthy session factory for _flush_results_db and verify the row returns to PENDING.
    monkeypatch.setattr(task_worker, "SessionLocal", lambda: Session(bind))
    flush_worker = task_worker.TaskWorker()
    _, events = asyncio.run(flush_worker._flush_results_db(results))

    db.expire_all()
    refreshed = db.get(Task, task_id)
    assert refreshed.status == TaskStatus.PENDING
    assert refreshed.attempt_count == 1
    assert refreshed.next_retry_at is not None
    assert any(ev == "task.updated" and payload["id"] == str(task_id) and payload["status"] == TaskStatus.PENDING.value for ev, payload in events)
