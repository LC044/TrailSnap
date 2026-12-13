from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.service import ai_model_state as state

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


def _response(status, body):
    return SimpleNamespace(status=status, text=AsyncMock(return_value=body))


def test_iter_b64_batch_slices_respects_limit_and_covers_every_item():
    images = ["a" * 30, "b" * 30, "c" * 30, "d" * 30]
    slices = list(state.iter_b64_batch_slices(images, max_bytes=70))

    assert slices == [(0, 2), (2, 4)]
    # No item is dropped or repeated across slices.
    covered = [idx for start, end in slices for idx in range(start, end)]
    assert covered == list(range(len(images)))
    # Every slice stays inside the byte budget.
    for start, end in slices:
        assert sum(len(item) for item in images[start:end]) <= 70


def test_iter_b64_batch_slices_handles_empty_and_exact_boundary():
    assert list(state.iter_b64_batch_slices([], max_bytes=100)) == []
    assert list(state.iter_b64_batch_slices(["x" * 50], max_bytes=50)) == [(0, 1)]

    images = ["x" * 50, "y" * 50]
    assert list(state.iter_b64_batch_slices(images, max_bytes=50)) == [(0, 1), (1, 2)]


def test_is_payload_limit_error_matches_known_markers_only():
    for marker in (
        "Length limit exceeded",
        "Payload Too Large",
        "request entity too large",
        "AI Service error: 413",
        "HTTP 413",
        "status_code=413",
    ):
        assert state.is_payload_limit_error(marker) is True

    assert state.is_payload_limit_error("connection reset by peer") is False
    assert state.is_payload_limit_error("") is False
    assert state.is_payload_limit_error(None) is False


@pytest.mark.asyncio
async def test_ai_response_error_503_payload_limit_is_not_a_waiting_retry():
    limited = await state.ai_response_error(
        _response(503, '{"detail":"读取 AI 请求失败：length limit exceeded"}')
    )
    assert not limited.startswith(state.AI_SERVICE_RETRY_PREFIX)
    assert limited.startswith("AI Service error: 503")

    service_down = await state.ai_response_error(
        _response(503, '{"detail":"sidecar restarting"}')
    )
    assert service_down.startswith(state.AI_SERVICE_RETRY_PREFIX)
    assert "503" in service_down


def test_grouped_status_marks_ai_service_retry_as_waiting_until_retry_time(face_sqlite_session):
    from app.crud.task import get_grouped_status
    from app.db.models.task import Task, TaskStatus, TaskType
    from app.db.models.user import User

    db = face_sqlite_session
    owner = uuid4()
    db.add(User(id=owner, username=str(owner), settings={}))
    reason = f"{state.AI_SERVICE_RETRY_PREFIX}503），恢复后自动继续: sidecar restarting"
    future = datetime.now() + timedelta(seconds=60)
    expired = datetime.now() - timedelta(seconds=60)
    rows = [
        Task(type=TaskType.CLASSIFY_IMAGE, owner_id=owner, payload={}, priority=10,
             status=TaskStatus.PENDING, attempt_count=1, error=reason, next_retry_at=future),
        Task(type=TaskType.OCR, owner_id=owner, payload={}, priority=5,
             status=TaskStatus.PENDING, attempt_count=1, error=reason, next_retry_at=expired),
    ]
    db.add_all(rows)
    db.commit()

    groups = {row["category"]: row for row in get_grouped_status(db, set())}
    assert groups[TaskType.CLASSIFY_IMAGE]["waiting_reason"] == reason
    assert "waiting_reason" not in groups[TaskType.OCR]
