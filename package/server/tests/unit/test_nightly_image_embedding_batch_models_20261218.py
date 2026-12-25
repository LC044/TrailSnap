"""Nightly watch 2026-12-18 (slot 3): image-embedding batch model guards.

REQ-320 (#610) added an embedding-model guard to
``app/service/tasks/image_embedding.py``:

* a batch may only carry one target embedding model
  (``Conflicting embedding models in one batch``);
* the model reported by the AI service must match the model the task asked
  for, otherwise the batch is rejected;
* services that do not report a model keep the legacy ``clip-ViT-B-32``
  default.

Only the single-photo path is covered today; the owner-batched path
(``process_batch``) is not.  Every test exercises already-implemented
behaviour; no production change.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

pytestmark = [pytest.mark.smoke]


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class _FakeResp:
    def __init__(self, status=200, payload=None, text="", headers=None):
        self.status = status
        self._payload = payload if payload is not None else {}
        self._text = text
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def json(self):
        return self._payload

    async def text(self):
        return self._text


class _FakeSession:
    """Queued responses, in order; records every request payload."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.payloads = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    def post(self, _url, json=None, **_kwargs):
        self.payloads.append(json or {})
        if not self._responses:
            raise AssertionError("unexpected extra AI request")
        return self._responses.pop(0)


class _Query:
    def __init__(self, rows):
        self._rows = rows

    def filter(self, *_a, **_k):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None


def _photo(path, owner_id):
    return SimpleNamespace(
        id=uuid4(),
        owner_id=owner_id,
        file_path=str(path),
        processed_tasks={},
    )


def _task(photo, model=None):
    payload = {"photo_id": str(photo.id)}
    if model:
        payload["model"] = model
    return SimpleNamespace(
        id=uuid4(),
        type="image_embedding",
        owner_id=photo.owner_id,
        payload=payload,
    )


def _prepare(tmp_path, models):
    from PIL import Image

    owner_id = uuid4()
    photos = []
    for idx in range(len(models)):
        path = tmp_path / f"photo-{idx}.png"
        Image.new("RGB", (8, 8)).save(path)
        photos.append(_photo(path, owner_id))
    tasks = [_task(photo, model) for photo, model in zip(photos, models)]

    from app.db.models.image_vector import ImageVector
    from app.db.models.photo import Photo

    db = MagicMock()
    db.query.side_effect = lambda entity: _Query(
        photos if entity is Photo else []
    )
    db.add.side_effect = lambda obj: None
    return db, photos, tasks, ImageVector


def _patch(db, session, slices=None):
    from app.service import clip_classification
    from app.service.tasks import image_embedding as embedding

    user_config = SimpleNamespace(ai=SimpleNamespace(ai_api_url="http://ai"))
    patches = [
        patch("app.service.storage.get_available_photo_path", side_effect=lambda owner, pid, fp: fp),
        patch("app.service.tasks.image_embedding.config_manager.get_user_config", return_value=user_config),
        patch("app.service.clip_classification.enqueue_photos", MagicMock()),
        patch("aiohttp.ClientSession", lambda *a, **k: session),
    ]
    if slices is not None:
        patches.append(
            patch("app.service.tasks.image_embedding.iter_b64_batch_slices", return_value=slices)
        )
    return patches


def _run_with(patches, coro_factory):
    for p in patches:
        p.start()
    try:
        return _run(coro_factory())
    finally:
        for p in reversed(patches):
            p.stop()


def test_conflicting_embedding_models_fail_the_whole_batch(tmp_path):
    """Two target models in one batch must be rejected before any AI request."""
    from app.service.tasks.image_embedding import ImageEmbeddingStrategy

    db, photos, tasks, _ = _prepare(tmp_path, ["clip-a", "clip-b"])
    session = _FakeSession([])

    def _call():
        return ImageEmbeddingStrategy().process_batch(MagicMock(), tasks, db)

    results = _run_with(_patch(db, session), _call)

    assert len(results) == 2
    assert {r["status"] for r in results} == {"failed"}
    assert all(
        "Conflicting embedding models in one batch" in r["error"] for r in results
    )
    assert {r["task_id"] for r in results} == {tasks[0].id, tasks[1].id}
    # The batch is rejected before dispatching, so no AI request was sent.
    assert session.payloads == []
    assert all(not (p.processed_tasks or {}).get("image_embedding") for p in photos)


def test_batch_rejects_response_model_mismatch(tmp_path):
    """A service answering with another model must not be persisted silently."""
    from app.service.tasks.image_embedding import ImageEmbeddingStrategy

    db, photos, tasks, _ = _prepare(tmp_path, ["clip-a"])
    session = _FakeSession([
        _FakeResp(status=200, payload=[[0.1, 0.2]], headers={"X-Embedding-Model": "clip-b"}),
    ])

    def _call():
        return ImageEmbeddingStrategy().process_batch(MagicMock(), tasks, db)

    with patch("app.service.clip_classification.enqueue_photos") as enqueue:
        results = _run_with(_patch(db, session), _call)

    assert len(results) == 1
    assert results[0]["status"] == "failed"
    assert "embedding 模型与任务目标不一致" in results[0]["error"]
    enqueue.assert_not_called()
    assert not (photos[0].processed_tasks or {}).get("image_embedding")


def test_batch_without_reported_model_keeps_legacy_default(tmp_path):
    """Services that report no model keep the legacy clip-ViT-B-32 default."""
    from app.service.tasks.image_embedding import ImageEmbeddingStrategy

    db, photos, tasks, _ = _prepare(tmp_path, [None])
    session = _FakeSession([
        _FakeResp(status=200, payload=[[0.1, 0.2]]),
    ])

    def _call():
        return ImageEmbeddingStrategy().process_batch(MagicMock(), tasks, db)

    results = _run_with(_patch(db, session), _call)

    assert len(results) == 1
    assert results[0]["status"] == "completed"
    assert results[0]["result"] == {"status": "success", "embedding_size": 2}
    assert photos[0].processed_tasks.get("image_embedding") is True

    vectors = [c.args[0] for c in db.add.call_args_list if hasattr(c.args[0], "model_name")]
    assert vectors, "embedding vector was not persisted"
    assert vectors[0].model_name == "clip-ViT-B-32"
    assert list(vectors[0].embedding) == [0.1, 0.2]
