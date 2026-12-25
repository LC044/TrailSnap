"""Nightly coverage for the task status cache and the active-task snapshot.

Introduced by #612 (REQ-321):

* ``app/crud/task.py`` -- ``get_grouped_status`` now pins the SQLite count
  query to the ``ix_tasks_type_status`` covering index and only applies the
  PostgreSQL-only ``length(error) <= 1024`` guard on non-SQLite sessions.
  Every task mutation must invalidate the short-TTL grouped-status cache
  (``invalidate_tasks_status_cache``).
* ``app/service/task_manager.py`` -- ``_publish_active_tasks_snapshot`` now
  de-duplicates the active-task snapshot by task id and caps it at 200 rows.

Local runs are not required: GitHub PR CI executes this file.
"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models.task import Task, TaskStatus, TaskType


pytestmark = [pytest.mark.smoke]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _engine(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'tasks_status.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    return engine


def _task(session, *, type_=TaskType.PROCESS_BASIC, status=TaskStatus.PENDING, error=None,
          priority=50, next_retry_at=None):
    row = Task(
        id=uuid4(),
        owner_id=uuid4(),
        type=type_,
        status=status,
        priority=priority,
        payload={},
        error=error,
        next_retry_at=next_retry_at,
    )
    session.add(row)
    session.flush()
    return row


def _by_category(stats, category):
    for item in stats:
        if item["category"] == category:
            return item
    raise AssertionError(f"category {category} missing from grouped status")


# ---------------------------------------------------------------------------
# app/crud/task.py -- get_grouped_status
# ---------------------------------------------------------------------------


def test_get_grouped_status_counts_and_waiting_reason_on_sqlite(tmp_path):
    """SQLite path: counts per status plus the AI wait reason are still read."""
    from app.crud import task as crud_task

    engine = _engine(tmp_path)
    try:
        with Session(engine) as db:
            _task(db, type_=TaskType.PROCESS_BASIC, status=TaskStatus.PENDING)
            _task(db, type_=TaskType.PROCESS_BASIC, status=TaskStatus.PROCESSING)
            _task(db, type_=TaskType.PROCESS_BASIC, status=TaskStatus.FAILED)
            _task(db, type_=TaskType.RECOGNIZE_FACE, status=TaskStatus.PENDING,
                  error="等待 AI 模型：正在下载")
            db.commit()

            stats = crud_task.get_grouped_status(db, set())

            basic = _by_category(stats, TaskType.PROCESS_BASIC)
            assert basic["pending"] == 2
            assert basic["failed"] == 1
            face = _by_category(stats, TaskType.RECOGNIZE_FACE)
            assert face["pending"] == 1
            assert face["waiting_reason"] == "等待 AI 模型：正在下载"
            assert _by_category(stats, TaskType.OCR)["pending"] == 0
    finally:
        engine.dispose()


def test_get_grouped_status_keeps_oversized_error_on_sqlite(tmp_path):
    """SQLite has no ``length(error)`` guard, so long wait reasons survive."""
    from app.crud import task as crud_task

    long_reason = "等待 AI 模型：" + ("x" * 2000)
    engine = _engine(tmp_path)
    try:
        with Session(engine) as db:
            _task(db, type_=TaskType.RECOGNIZE_FACE, status=TaskStatus.PENDING,
                  error=long_reason)
            db.commit()

            face = _by_category(crud_task.get_grouped_status(db, set()), TaskType.RECOGNIZE_FACE)
            assert face["waiting_reason"] == long_reason
    finally:
        engine.dispose()


def test_get_grouped_status_non_sqlite_excludes_oversized_error(tmp_path, monkeypatch):
    """Non-SQLite sessions cap the wait reason at 1024 chars (partial index)."""
    from app.crud import task as crud_task

    long_reason = "等待 AI 模型：" + ("x" * 2000)
    engine = _engine(tmp_path)
    monkeypatch.setattr("app.db.sql.is_sqlite_session", lambda db: False)
    try:
        with Session(engine) as db:
            _task(db, type_=TaskType.RECOGNIZE_FACE, status=TaskStatus.PENDING,
                  error=long_reason)
            _task(db, type_=TaskType.OCR, status=TaskStatus.PENDING,
                  error="等待 AI 模型：排队中")
            db.commit()

            stats = crud_task.get_grouped_status(db, set())
            assert "waiting_reason" not in _by_category(stats, TaskType.RECOGNIZE_FACE)
            assert _by_category(stats, TaskType.OCR)["waiting_reason"] == "等待 AI 模型：排队中"
    finally:
        engine.dispose()


def test_get_grouped_status_marks_paused_category(tmp_path):
    """Paused categories are reported as paused and keep their counters."""
    from app.crud import task as crud_task

    engine = _engine(tmp_path)
    try:
        with Session(engine) as db:
            _task(db, type_=TaskType.OCR, status=TaskStatus.PENDING)
            db.commit()

            stats = crud_task.get_grouped_status(db, {TaskType.OCR})
            ocr = _by_category(stats, TaskType.OCR)
            assert ocr["status"] == "paused"
            assert ocr["pending"] == 1
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# app/crud/task.py -- grouped-status cache invalidation
# ---------------------------------------------------------------------------


def test_invalidate_tasks_status_cache_targets_global_tasks_namespace(monkeypatch):
    """The grouped-status cache is global and lives in the ``tasks`` namespace."""
    from app.crud import task as crud_task

    calls = []
    monkeypatch.setattr(
        "app.core.read_cache.invalidate_user_cache",
        lambda owner, namespaces=None, **kw: calls.append((owner, namespaces, kw)),
    )

    crud_task.invalidate_tasks_status_cache()
    assert calls == [(crud_task.TASKS_CACHE_OWNER, frozenset({"tasks"}), {"coalesce_window": 0.0})]

    crud_task.invalidate_tasks_status_cache(coalesce_window=2.0)
    assert calls[-1] == (crud_task.TASKS_CACHE_OWNER, frozenset({"tasks"}), {"coalesce_window": 2.0})


def test_task_mutations_invalidate_grouped_status_cache(monkeypatch):
    """Every task mutation drops the cached grouped status."""
    from app.crud import task as crud_task

    spy = MagicMock()
    monkeypatch.setattr(crud_task, "invalidate_tasks_status_cache", spy)

    db = MagicMock()
    chain = db.query.return_value
    chain.filter.return_value = chain
    chain.update.return_value = 1
    chain.delete.return_value = 1

    crud_task.add_task(db, type=TaskType.OCR, payload={}, owner_id=uuid4())
    crud_task.add_tasks(db, [{"type": TaskType.OCR, "payload": {}}])
    crud_task.cancel_task(db, SimpleNamespace(status=TaskStatus.PENDING, error=None))
    crud_task.retry_task(db, SimpleNamespace(status=TaskStatus.FAILED, error="boom"))
    crud_task.retry_all_failed_tasks(db, types=[TaskType.OCR])
    crud_task.delete_failed_tasks(db, types=[TaskType.OCR])
    crud_task.delete_tasks_by_ids(db, [uuid4()])
    crud_task.delete_task(db, SimpleNamespace(id=uuid4()))

    assert spy.call_count == 8


# ---------------------------------------------------------------------------
# app/service/task_manager.py -- active task snapshot
# ---------------------------------------------------------------------------


class _FakeQuery:
    def __init__(self, result_sets, calls):
        self._result_sets = result_sets
        self._calls = calls

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def all(self):
        self._calls.append(True)
        if not self._result_sets:
            return []
        return self._result_sets.pop(0)


class _FakeSession:
    def __init__(self, result_sets):
        self._result_sets = list(result_sets)
        self.query_calls = 0

    def query(self, *args, **kwargs):
        self.query_calls += 1
        return _FakeQuery(self._result_sets, [])

    def close(self):
        pass


def _manager():
    from app.service.task_manager import TaskManager

    return TaskManager()


def _snapshot_rows(index):
    return SimpleNamespace(
        id=f"task-{index}",
        type=TaskType.OCR.value,
        status=TaskStatus.PENDING.value,
        priority=1,
        total_items=0,
        processed_items=0,
        error=None,
        owner_id=None,
        created_at=datetime.now(),
        updated_at=datetime.now(),
        payload={},
    )


def test_publish_active_tasks_snapshot_dedupes_by_id(monkeypatch):
    """A task returned by both status queries is published only once."""
    mgr = _manager()

    processing = _snapshot_rows(1)
    shared = _snapshot_rows(2)
    pending = _snapshot_rows(3)
    db = _FakeSession([[processing, shared], [shared, pending]])
    monkeypatch.setattr("app.service.task_manager.SessionLocal", lambda: db)

    published = []
    monkeypatch.setattr(
        mgr,
        "publish_task_update",
        lambda task, event="task.updated": published.append(task.id),
    )

    mgr._publish_active_tasks_snapshot()

    assert published == ["task-1", "task-2", "task-3"]


def test_publish_active_tasks_snapshot_caps_at_200(monkeypatch):
    """The snapshot never exceeds 200 rows, even with more pending work."""
    mgr = _manager()

    db = _FakeSession([[_snapshot_rows(i) for i in range(200)], [_snapshot_rows(i) for i in range(200, 205)]])
    monkeypatch.setattr("app.service.task_manager.SessionLocal", lambda: db)

    published = []
    monkeypatch.setattr(
        mgr,
        "publish_task_update",
        lambda task, event="task.updated": published.append(task.id),
    )

    mgr._publish_active_tasks_snapshot()

    assert len(published) == 200
    assert len(set(published)) == 200
    assert db.query_calls == 1
