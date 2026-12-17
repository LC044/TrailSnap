"""Nightly watch 2026-12-17 (slot 2): OCR sub-batch isolation gaps.

REQ-320 (#610) split the OCR / image-embedding AI payloads into byte-bounded
sub-batches via ``app.service.ai_model_state.iter_b64_batch_slices``.  The
helper itself is covered, but the *consumer* side inside
``app/service/tasks/ocr.py`` is not:

* a failing sub-batch request must only fail the tasks of that sub-batch,
  the remaining sub-batches still run;
* the AI response items must be indexed against the sub-batch (not against
  the whole batch), otherwise a truncated response shifts the results of the
  following photos;
* each sub-batch request must only carry its own images.

Every test exercises already-implemented behaviour; no production change.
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
    def __init__(self, status=200, payload=None, text=""):
        self.status = status
        self._payload = payload if payload is not None else {}
        self._text = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def json(self):
        return self._payload

    async def text(self):
        return self._text


class _FakeSession:
    """Returns the queued responses in order and records every payload."""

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


def _ok_payload(texts):
    """Build an AI /ocr/predict response body for one photo."""
    return {
        "results": [
            {
                "ocrResults": [
                    {
                        "prunedResult": {
                            "rec_texts": [texts[0]],
                            "rec_scores": [0.9],
                            "rec_polys": [[[0, 0], [4, 0], [4, 4], [0, 4]]],
                        }
                    }
                ]
            }
        ]
    }


def _photo(path, owner_id):
    return SimpleNamespace(
        id=uuid4(),
        owner_id=owner_id,
        file_path=str(path),
        processed_tasks={},
    )


def _task(photo):
    return SimpleNamespace(
        id=uuid4(),
        type="ocr",
        owner_id=photo.owner_id,
        payload={"photo_id": photo.id},
    )


def _prepare(tmp_path, photo_count=3):
    from PIL import Image

    owner_id = uuid4()
    photos = []
    for idx in range(photo_count):
        path = tmp_path / f"photo-{idx}.png"
        Image.new("RGB", (8, 8)).save(path)
        photos.append(_photo(path, owner_id))
    tasks = [_task(p) for p in photos]

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = photos
    return db, photos, tasks


def _patch_ocr(db, photos, session, slices, created, response_error="ai unavailable"):
    from app.crud import ocr as crud_ocr
    from app.service.tasks import ocr as ocr_module

    orig_create = crud_ocr.create_ocr

    def _record_create(db_arg, schema, *, commit=True):
        created.append(schema)
        return orig_create(db_arg, schema, commit=commit)

    async def _fake_error(_resp):
        return response_error

    user_config = SimpleNamespace(ai=SimpleNamespace(ai_api_url="http://ai"))

    return [
        patch("app.service.tasks.ocr.ci_task_limit_reached", return_value=False),
        patch("app.service.storage.get_available_photo_path", side_effect=lambda owner, pid, fp: fp),
        patch("app.service.tasks.ocr.config_manager.get_user_config", return_value=user_config),
        patch("app.service.tasks.ocr.ai_response_error", _fake_error),
        patch("app.service.tasks.ocr.iter_b64_batch_slices", return_value=slices),
        patch("app.service.tasks.ocr.crud_ocr.create_ocr", _record_create),
        patch("aiohttp.ClientSession", lambda *a, **k: session),
    ]


def test_ocr_failing_sub_batch_only_fails_its_own_tasks(tmp_path):
    """A non-200 sub-batch fails only that sub-batch; later sub-batches still run."""
    from app.service.tasks.ocr import OcrStrategy

    db, photos, tasks = _prepare(tmp_path, photo_count=3)
    session = _FakeSession([
        _FakeResp(status=500, text="boom"),
        _FakeResp(status=200, payload=_ok_payload("hello")),
    ])
    created = []
    patches = _patch_ocr(db, photos, session, slices=[(0, 2), (2, 3)], created=created)

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        results = _run(OcrStrategy().process_batch(MagicMock(), tasks, db))

    assert len(results) == 3
    failed = [r for r in results if r["status"] == "failed"]
    completed = [r for r in results if r["status"] == "completed"]
    assert len(failed) == 2
    assert len(completed) == 1
    assert all(r["error"] == "ai unavailable" for r in failed)
    assert {r["task_id"] for r in failed} == {tasks[0].id, tasks[1].id}
    assert completed[0]["task_id"] == tasks[2].id
    assert completed[0]["result"] == {"status": "success", "texts_found": 1}

    # Only the successful photo gets OCR rows persisted.
    assert [str(c.photo_id) for c in created] == [str(photos[2].id)]
    assert photos[2].processed_tasks.get("ocr") is True
    assert "ocr" not in (photos[0].processed_tasks or {})
    assert "ocr" not in (photos[1].processed_tasks or {})

    # Each request only carries its own sub-batch images.
    assert len(session.payloads) == 2
    assert len(session.payloads[0]["images"]) == 2
    assert len(session.payloads[1]["images"]) == 1


def test_ocr_results_are_indexed_against_the_sub_batch_not_the_whole_batch(tmp_path):
    """A truncated AI response must not shift the results of the following photos."""
    from app.service.tasks.ocr import OcrStrategy

    db, photos, tasks = _prepare(tmp_path, photo_count=3)
    # First sub-batch answers for photo 1 only; photo 2 has no entry at all.
    session = _FakeSession([
        _FakeResp(status=200, payload=_ok_payload("first")),
        _FakeResp(status=200, payload=_ok_payload("third")),
    ])
    created = []
    patches = _patch_ocr(db, photos, session, slices=[(0, 2), (2, 3)], created=created)

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        results = _run(OcrStrategy().process_batch(MagicMock(), tasks, db))

    by_task = {r["task_id"]: r for r in results}
    assert by_task[tasks[0].id]["result"] == {"status": "success", "texts_found": 1}
    # Photo 2 has no AI item -> empty OCR result, but never inherits photo 1's text.
    assert by_task[tasks[1].id]["status"] == "completed"
    assert by_task[tasks[1].id]["result"] == {"status": "success", "texts_found": 0}
    assert by_task[tasks[2].id]["result"] == {"status": "success", "texts_found": 1}

    assert [str(c.photo_id) for c in created] == [str(photos[0].id), str(photos[2].id)]
    assert [c.text for c in created] == ["first", "third"]
