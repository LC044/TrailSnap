from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from app.db.models.task import TaskType
from app.service.ai_model_state import model_wait_reason
from app.service.tasks import visual_description as visual

pytestmark = pytest.mark.smoke


def test_photo_waits_only_for_photo_dependencies():
    snapshot = {
        "tasks": {"photo_vlm": {"selected": "vision-2b"}, "photo_score": {"selected": "photoscore"},
                  "llm": {"selected": "chat"}},
        "models": [{"id": "chat", "status": "pending"}, {"id": "vision-2b", "status": "ready"},
                   {"id": "photoscore", "status": "ready"},
                   {"id": "embedding-chinese-clip-vit-b16", "status": "pending"}],
    }
    assert "chinese-clip" in model_wait_reason(snapshot, TaskType.VISUAL_DESCRIPTION)
    snapshot["models"][-1]["status"] = "ready"
    assert model_wait_reason(snapshot, TaskType.VISUAL_DESCRIPTION) is None


@pytest.mark.asyncio
async def test_builtin_contract(monkeypatch):
    settings = SimpleNamespace(connections=[SimpleNamespace(id="builtin", enable=True)], ai_api_url="http://ai")
    result = dict(description="雨", narrative="下雨了", memory_score=51., quality_score=94.)

    async def post(self, url, json):
        assert url == "http://ai/photo/analyze" and json == {"image": "abc"}
        return httpx.Response(200, request=httpx.Request("POST", url), json={"code": 0, "data": result})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    assert await visual.analyze_builtin(settings, "abc") == result
    result["quality_score"] = 101.
    with pytest.raises(ValueError):
        await visual.analyze_builtin(settings, "abc")


def test_refresh_keeps_existing_tags_and_memory():
    db = MagicMock()
    photo = SimpleNamespace(id=1, processed_tasks={})
    row = SimpleNamespace(memory_score=83., tags=["花"], reason="旧原因")
    db.query.return_value.filter.return_value.first.return_value = row
    result = visual.VisualDescriptionStrategy()._save_result(
        db, 1, dict(description="花", narrative="开花了", quality_score=92., memory_score=47.), photo=photo)
    assert result["quality"] == 92. and row.memory_score == 83.
    assert row.tags == ["花"] and row.reason is None
    db.commit.assert_called_once()
