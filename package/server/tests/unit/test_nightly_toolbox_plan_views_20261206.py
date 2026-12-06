"""Nightly watch 2026-12-06 · 工具箱计划视图与响应封装的盲区。

``app/service/toolbox_plans.py`` 的 ``plan_view`` / ``item_view`` 决定了前端
「计划详情」能拿到哪些字段（无 task_id 时必须是 None），而
``app/api/toolbox_workflows.py`` 的 ``response_call`` 负责把业务异常统一转成
失败响应并回滚事务；这两处此前没有直接用例。
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.api import toolbox_workflows
from app.service import toolbox_plans


pytestmark = [pytest.mark.smoke, pytest.mark.regression]


def _plan(**overrides):
    now = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
    payload = {
        "id": "plan-1",
        "kind": "organize",
        "status": "queued",
        "version": 3,
        "request": {"scope": "all"},
        "summary": {"total": 2, "ready": 1},
        "task_id": None,
        "created_at": now,
        "expires_at": now,
        "finished_at": None,
        "stop_requested": False,
    }
    payload.update(overrides)
    return SimpleNamespace(**payload)


def test_plan_view_exposes_the_plan_state():
    """计划视图包含全部前端需要的字段。"""
    view = toolbox_plans.plan_view(_plan())

    assert view["id"] == "plan-1"
    assert view["kind"] == "organize"
    assert view["status"] == "queued"
    assert view["version"] == 3
    assert view["summary"] == {"total": 2, "ready": 1}
    assert view["stop_requested"] is False


def test_plan_view_keeps_a_missing_task_id_as_none():
    """尚未派发任务的计划，task_id 必须是 None 而不是空串。"""
    assert toolbox_plans.plan_view(_plan(task_id=None))["task_id"] is None


def test_plan_view_serialises_a_real_task_id():
    """已派发任务的计划把 UUID 序列化成字符串。"""
    import uuid

    task_id = uuid.uuid4()
    assert toolbox_plans.plan_view(_plan(task_id=task_id))["task_id"] == str(task_id)


def test_item_view_exposes_the_item_detail():
    """条目视图保留来源、目标、状态与失败原因。"""
    item = SimpleNamespace(
        id=7,
        photo_id="photo-1",
        source="/data/a.jpg",
        target="/data/b.jpg",
        status="ready",
        reason=None,
        detail={"requested_target": "/data/b.jpg"},
    )

    view = toolbox_plans.item_view(item)

    assert view["id"] == 7
    assert view["photo_id"] == "photo-1"
    assert view["status"] == "ready"
    assert view["reason"] is None
    assert view["detail"] == {"requested_target": "/data/b.jpg"}


class _RecordingDb:
    def __init__(self):
        self.rollbacks = 0

    def rollback(self):
        self.rollbacks += 1


def test_response_call_wraps_a_successful_operation():
    """成功时返回 code=0 的统一响应。"""
    db = _RecordingDb()

    response = toolbox_workflows.response_call(db, lambda: {"path": "/data"})

    assert response.code == 0
    assert response.data == {"path": "/data"}
    assert db.rollbacks == 0


def test_response_call_turns_a_value_error_into_a_failure_and_rolls_back():
    """业务 ValueError 被转成 400 失败响应，并回滚事务。"""
    db = _RecordingDb()

    def boom():
        raise ValueError("目标存储空间不足，无法容纳预计副本")

    response = toolbox_workflows.response_call(db, boom)

    assert response.code == 400
    assert "空间不足" in response.msg
    assert response.data is None
    assert db.rollbacks == 1


def test_response_call_does_not_swallow_other_errors():
    """非 ValueError 的异常继续向上抛，避免被误报成业务失败。"""
    db = _RecordingDb()

    with pytest.raises(RuntimeError):
        toolbox_workflows.response_call(db, lambda: (_ for _ in ()).throw(RuntimeError("boom")))
