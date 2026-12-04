"""Nightly tests for the embedding-model contract in ``process_batch``.

``ImageEmbeddingStrategy.process_batch`` groups photo-embedding jobs by owner
and sends them to the AI service in a single request.  Because one request
carries one ``model`` field, the batch must refuse to mix two different
models, and the response model must match the model the batch asked for --
otherwise the stored vectors would silently mix embedding spaces.

Covered here (the generic batch happy/skip/fail paths already live in
``test_nightly_image_embedding_batch_gaps_20260818.py``):

* two different ``model`` values inside one owner batch -> the whole batch
  fails without issuing any HTTP request;
* a single ``model`` value is forwarded to the AI service;
* the model reported by the AI service must match the requested one.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, mock_open, patch

import pytest


pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


def _build_task(payload, *, owner_id="user-1", task_id=None):
    return SimpleNamespace(
        id=task_id or f"task-{payload.get('photo_id', 'gen')}",
        type="IMAGE_EMBEDDING",
        owner_id=owner_id,
        payload=payload,
        total_items=0,
        processed_items=0,
        result=None,
        status=None,
    )


def _make_photo(pid, *, owner_id="user-1", file_path="/fake/photo.jpg"):
    return SimpleNamespace(
        id=pid,
        file_type="image",
        processed_tasks={},
        owner_id=owner_id,
        file_path=file_path,
    )


def _ai_response(status=200, *, embeddings=None, model_header=None):
    resp = MagicMock()
    resp.status = status
    resp.headers = {} if model_header is None else {"X-Embedding-Model": model_header}
    if status == 200:
        resp.json = AsyncMock(return_value=embeddings or [])
    else:
        resp.text = AsyncMock(return_value="error")
        resp.json = AsyncMock(return_value={})
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _session_with(response):
    session = MagicMock()
    session.post = MagicMock(return_value=response)
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


def _patch_ai_config(monkeypatch, *, url="http://fake-ai"):
    cfg = SimpleNamespace(ai=SimpleNamespace(ai_api_url=url))
    monkeypatch.setattr(
        "app.service.tasks.image_embedding.config_manager.get_user_config",
        lambda owner_id, db: cfg,
    )


def _patch_storage(monkeypatch, *, target="/fake/photo.jpg"):
    monkeypatch.setattr(
        "app.service.tasks.image_embedding.storage.get_available_photo_path",
        lambda owner_id, photo_id, file_path: target,
    )


def test_process_batch_rejects_two_different_models_in_one_batch(monkeypatch):
    """One request carries one model: mixing models must fail the batch."""
    from app.service.tasks import image_embedding as ie_mod

    photo_a = _make_photo("p-a")
    photo_b = _make_photo("p-b")
    db = MagicMock()
    db.query.return_value.filter.return_value.all.side_effect = [[photo_a, photo_b], []]

    _patch_ai_config(monkeypatch)
    _patch_storage(monkeypatch)

    resp = _ai_response(200, embeddings=[[0.1], [0.2]], model_header="model-a")
    session = _session_with(resp)

    task_a = _build_task({"photo_id": "p-a", "model": "model-a"}, task_id="t-a")
    task_b = _build_task({"photo_id": "p-b", "model": "model-b"}, task_id="t-b")

    with patch(
        "app.service.tasks.image_embedding.aiohttp.ClientSession",
        return_value=session,
    ), patch("builtins.open", mock_open(read_data=b"image-data")):
        results = asyncio.run(
            ie_mod.ImageEmbeddingStrategy().process_batch(
                worker=None, tasks=[task_a, task_b], db=db,
            )
        )

    assert len(results) == 2
    for result in results:
        assert result["status"] == "failed"
        assert result["error"] == "Conflicting embedding models in one batch"

    # The conflict is detected before any request is issued.
    session.post.assert_not_called()
    db.rollback.assert_called_once()
    # No photo may be marked as embedded.
    assert photo_a.processed_tasks == {}
    assert photo_b.processed_tasks == {}


def test_process_batch_forwards_the_single_requested_model(monkeypatch):
    """A batch with one model must send that model to the AI service."""
    from app.service import clip_classification
    from app.service.tasks import image_embedding as ie_mod

    photo = _make_photo("p-1")
    db = MagicMock()
    db.query.return_value.filter.return_value.all.side_effect = [[photo], []]

    _patch_ai_config(monkeypatch)
    _patch_storage(monkeypatch)

    resp = _ai_response(200, embeddings=[[0.1, 0.2]], model_header="model-a")
    session = _session_with(resp)

    task = _build_task({"photo_id": "p-1", "model": "model-a"}, task_id="t-1")

    with patch(
        "app.service.tasks.image_embedding.aiohttp.ClientSession",
        return_value=session,
    ), patch("builtins.open", mock_open(read_data=b"image-data")), patch.object(
        clip_classification, "enqueue_photos"
    ) as enqueue:
        results = asyncio.run(
            ie_mod.ImageEmbeddingStrategy().process_batch(
                worker=None, tasks=[task], db=db,
            )
        )

    assert results[0]["status"] == "completed"
    assert results[0]["result"] == {"status": "success", "embedding_size": 2}

    payload = session.post.call_args.kwargs["json"]
    assert payload["model"] == "model-a"
    assert len(payload["images"]) == 1
    enqueue.assert_called_once_with(db, [photo], model="model-a")


def test_process_batch_fails_when_service_returns_another_model(monkeypatch):
    """A response model that differs from the requested one must not be stored."""
    from app.service import clip_classification
    from app.service.tasks import image_embedding as ie_mod

    photo = _make_photo("p-1")
    db = MagicMock()
    db.query.return_value.filter.return_value.all.side_effect = [[photo], []]

    _patch_ai_config(monkeypatch)
    _patch_storage(monkeypatch)

    resp = _ai_response(200, embeddings=[[0.1, 0.2]], model_header="model-b")
    session = _session_with(resp)

    task = _build_task({"photo_id": "p-1", "model": "model-a"}, task_id="t-1")

    with patch(
        "app.service.tasks.image_embedding.aiohttp.ClientSession",
        return_value=session,
    ), patch("builtins.open", mock_open(read_data=b"image-data")), patch.object(
        clip_classification, "enqueue_photos"
    ) as enqueue:
        results = asyncio.run(
            ie_mod.ImageEmbeddingStrategy().process_batch(
                worker=None, tasks=[task], db=db,
            )
        )

    assert len(results) == 1
    assert results[0]["status"] == "failed"
    assert results[0]["error"] == "AI 服务返回的 embedding 模型与任务目标不一致"
    assert photo.processed_tasks == {}
    enqueue.assert_not_called()
    db.rollback.assert_called_once()
