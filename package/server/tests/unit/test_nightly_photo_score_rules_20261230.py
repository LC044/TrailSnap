"""PhotoScore 写入与响应解析的边界规则（nightly 值守补充）。"""
import uuid
from types import SimpleNamespace

import pytest

from app.service.tasks import image_score

pytestmark = pytest.mark.smoke


class _FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def filter(self, *args, **kwargs):
        return self

    def all(self):
        return self._rows


class _FakeDb:
    """只实现 save_scores 用到的最小接口。"""

    def __init__(self, existing=()):
        self._existing = list(existing)
        self.deleted = []
        self.added = []

    def query(self, *args, **kwargs):
        return _FakeQuery(self._existing)

    def delete(self, row):
        self.deleted.append(row)

    def add(self, row):
        self.added.append(row)


def _valid_score():
    return {"quality_score": 80.0, "memory_score": 60.0, "pass_prob": 0.8, "reject_prob": 0.1,
            "rank_score": 1.0, "model_version": image_score.VERSION}


def test_unpack_keeps_legacy_list_payload_without_scores():
    payload = [{"embedding": [1.0, 2.0]}]
    vectors, scores = image_score.unpack(payload)
    assert vectors == payload
    assert scores == []


def test_unpack_returns_scores_only_when_they_match_vector_count():
    payload = {"data": {"embeddings": [[1.0], [2.0]],
                        "scores": [{"quality_score": 80.0}, {"quality_score": 90.0}]}}
    vectors, scores = image_score.unpack(payload)
    assert vectors == [[1.0], [2.0]]
    assert len(scores) == 2


def test_unpack_drops_mismatched_or_missing_scores():
    assert image_score.unpack({"data": {"embeddings": [[1.0], [2.0]],
                                        "scores": [{"quality_score": 80.0}]}})[1] == []
    assert image_score.unpack({"data": {"embeddings": [[1.0]]}})[1] == []
    assert image_score.unpack({"data": {"embeddings": [[1.0]], "scores": "none"}})[1] == []


def test_save_scores_stores_encoder_revision_with_a_valid_score():
    photo_id = uuid.uuid4()
    vector = SimpleNamespace(photo_id=photo_id, model_name=image_score.ENCODER, content_revision="rev-2")
    db = _FakeDb()
    image_score.save_scores(db, [(uuid.uuid4(), vector, _valid_score())])
    assert db.deleted == []
    assert len(db.added) == 1
    row = db.added[0]
    assert row.photo_id == photo_id
    assert row.embedding_model == image_score.ENCODER
    assert row.vector_revision == "rev-2"
    assert row.quality_score == 80.0
    assert row.model_version == image_score.VERSION


def test_inline_save_of_a_foreign_encoder_drops_stale_score_without_replay():
    photo_id = uuid.uuid4()
    vector = SimpleNamespace(photo_id=photo_id, model_name="other-clip", content_revision="rev")
    old = SimpleNamespace(photo_id=photo_id)
    db = _FakeDb([old])
    image_score.save_scores(db, [(uuid.uuid4(), vector, _valid_score())], inline=True)
    assert db.deleted == [old]
    assert db.added == []


def test_inline_save_of_an_invalid_score_schedules_a_replay_task():
    photo_id = uuid.uuid4()
    vector = SimpleNamespace(photo_id=photo_id, model_name=image_score.ENCODER, content_revision="rev")
    old = SimpleNamespace(photo_id=photo_id)
    db = _FakeDb([old])
    image_score.save_scores(db, [(uuid.uuid4(), vector, {"quality_score": 80.0})], inline=True)
    assert db.deleted == [old]
    assert len(db.added) == 1
    task = db.added[0]
    assert task.type == image_score.TaskType.IMAGE_SCORE
    assert task.payload == {"photo_id": str(photo_id)}
