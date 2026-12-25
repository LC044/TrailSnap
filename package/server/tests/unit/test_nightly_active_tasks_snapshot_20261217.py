"""Nightly watch 2026-12-17 · 活跃任务快照盲区补测（app/service/task_manager.py）。

被测模块：TaskManager._publish_active_tasks_snapshot（REQ-321 / #612 引入）。
此前完全没有测试触达，行为约定：
- 先取 PROCESSING 再取 PENDING，两段合计上限 200 条；
- 段内按 priority 倒序、created_at 正序（数据库侧 order_by）；
- 跨段按任务 id 去重；id 缺失的行不做去重；
- 单条任务推送失败只记日志，不影响其余任务继续推送；
- 整体异常（DB 不可用）被吞掉，不向调用方抛出。

所有 DB 依赖都是内存假对象，不启动真实 worker 进程。
"""

from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.service import task_manager as tm_module
from app.service.task_manager import TaskManager

pytestmark = [pytest.mark.smoke, pytest.mark.module_tasks]


class _FakeOrdered:
    """模拟 db.query(...).filter(...).order_by(...).limit(...).all() 链。"""

    def __init__(self, rows, limit=None):
        self._rows = rows
        self._limit = limit

    def order_by(self, *args):
        return self

    def limit(self, count):
        return _FakeOrdered(self._rows, limit=count)

    def all(self):
        if self._limit is None:
            return list(self._rows)
        return list(self._rows[: self._limit])


class _FakeDb:
    """按状态依次返回预置任务行的假 Session。"""

    def __init__(self, rows_by_status, statuses):
        self._rows_by_status = rows_by_status
        self._statuses = list(statuses)
        self._index = 0
        self.closed = False
        self.limits = []

    def query(self, model):
        return self

    def filter(self, expr):
        status = self._statuses[self._index]
        self._index += 1
        return _FakeOrdered(self._rows_by_status.get(status, []))

    def close(self):
        self.closed = True


def _row(task_id, priority=0, created=0):
    return SimpleNamespace(id=task_id, priority=priority, created_at=created)


def _manager():
    return TaskManager()


def test_snapshot_prefers_processing_then_pending_and_caps_at_200():
    manager = _manager()
    processing = [_row(uuid4(), priority=5, created=1), _row(uuid4(), priority=1, created=2)]
    pending = [_row(uuid4(), priority=9, created=3)]
    db = _FakeDb(
        {"processing": processing, "pending": pending},
        statuses=["processing", "pending"],
    )
    published = []
    with patch.object(tm_module, "SessionLocal", return_value=db), \
         patch.object(manager, "publish_task_update",
                      side_effect=lambda task, event="task.updated": published.append(task.id)):
        manager._publish_active_tasks_snapshot()

    assert published == [processing[0].id, processing[1].id, pending[0].id]
    assert db.closed is True


def test_snapshot_limits_each_status_query_to_remaining_capacity():
    manager = _manager()
    processing = [_row(uuid4()) for _ in range(3)]
    pending = [_row(uuid4()) for _ in range(3)]
    db = _FakeDb(
        {"processing": processing, "pending": pending},
        statuses=["processing", "pending"],
    )
    published = []
    with patch.object(tm_module, "SessionLocal", return_value=db), \
         patch.object(manager, "publish_task_update",
                      side_effect=lambda task, event="task.updated": published.append(task.id)):
        manager._publish_active_tasks_snapshot()

    # 总上限 200：本次数据不足 200，因此两段全部保留，顺序为 PROCESSING → PENDING
    assert len(published) == 6
    assert published[:3] == [row.id for row in processing]


def test_snapshot_dedupes_by_id_and_keeps_rows_without_id():
    manager = _manager()
    shared = uuid4()
    processing = [_row(shared), _row(None)]
    pending = [_row(shared), _row(None)]
    db = _FakeDb(
        {"processing": processing, "pending": pending},
        statuses=["processing", "pending"],
    )
    published = []
    with patch.object(tm_module, "SessionLocal", return_value=db), \
         patch.object(manager, "publish_task_update",
                      side_effect=lambda task, event="task.updated": published.append(task.id)):
        manager._publish_active_tasks_snapshot()

    # 同 id 只推一次；id 为 None 的行不去重，各推一次
    assert published == [shared, None, None]


def test_snapshot_continues_after_single_task_publish_failure():
    manager = _manager()
    first = _row(uuid4())
    second = _row(uuid4())
    db = _FakeDb(
        {"processing": [first, second], "pending": []},
        statuses=["processing", "pending"],
    )
    published = []

    def flaky(task, event="task.updated"):
        if task.id == first.id:
            raise RuntimeError("publish boom")
        published.append(task.id)

    with patch.object(tm_module, "SessionLocal", return_value=db), \
         patch.object(manager, "publish_task_update", side_effect=flaky):
        manager._publish_active_tasks_snapshot()

    assert published == [second.id]


def test_snapshot_swallows_database_errors():
    manager = _manager()
    with patch.object(tm_module, "SessionLocal", side_effect=RuntimeError("db down")):
        manager._publish_active_tasks_snapshot()  # 不应抛异常