"""覆盖 app/service/tasks/image_score.py 的向量拆包、评分校验与落库分支。"""
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

import pytest
from pydantic import ValidationError

from app.db.models.image_score import ENCODER, VERSION, ImageScore
from app.db.models.task import DEFAULT_PRIORITIES, Task, TaskStatus, TaskType
from app.service.tasks import image_score as scoring


def _vector(photo_id, model_name=ENCODER, revision="rev-2"):
    return SimpleNamespace(photo_id=photo_id, model_name=model_name, content_revision=revision)


def _score(**overrides):
    data = {"quality_score": 86.0, "memory_score": 35.0, "pass_prob": 0.71,
            "reject_prob": 0.06, "rank_score": 1.5, "model_version": VERSION}
    data.update(overrides)
    return data


def _db(existing=()):
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = list(existing)
    return db


def test_unpack_accepts_legacy_list_payload():
    """旧 AI 服务直接返回 list → 没有评分。"""
    assert scoring.unpack([1.0, 2.0]) == ([1.0, 2.0], [])


def test_unpack_returns_vectors_and_matching_scores():
    """新格式：embeddings 与 scores 数量一致时一并返回。"""
    vectors = [[0.1], [0.2]]
    payload = {"data": {"embeddings": vectors, "scores": [{"a": 1}, {"b": 2}]}}
    assert scoring.unpack(payload) == (vectors, [{"a": 1}, {"b": 2}])


@pytest.mark.parametrize("scores", [None, {"a": 1}, [{"a": 1}]])
def test_unpack_drops_scores_when_shape_mismatch(scores):
    """scores 缺失/不是 list/数量对不上 → 一律丢弃评分。"""
    payload = {"data": {"embeddings": [[0.1], [0.2]], "scores": scores}}
    assert scoring.unpack(payload) == ([[0.1], [0.2]], [])


@pytest.mark.parametrize("overrides", [
    {"quality_score": 101.0},
    {"quality_score": -1.0},
    {"pass_prob": 1.5},
    {"reject_prob": -0.1},
    {"model_version": "v0.0.1"},
])
def test_score_rejects_out_of_range_or_unknown_version(overrides):
    """越界分数与未知模型版本都必须被拒绝。"""
    with pytest.raises(ValidationError):
        scoring.Score.model_validate(_score(**overrides))


def test_score_rejects_non_numeric_and_nan_values():
    """严格模式不接受字符串分数，也不接受 NaN。"""
    with pytest.raises(ValidationError):
        scoring.Score.model_validate(_score(quality_score="86"))
    with pytest.raises(ValidationError):
        scoring.Score.model_validate(_score(quality_score=float("nan")))


def test_pending_task_shape():
    """补算任务必须是 pending 的 IMAGE_SCORE 任务，载荷只有 photo_id。"""
    owner, photo_id = uuid.uuid4(), uuid.uuid4()
    task = scoring.pending(owner, photo_id)
    assert isinstance(task, Task)
    assert task.type == TaskType.IMAGE_SCORE
    assert task.status == TaskStatus.PENDING
    assert task.priority == DEFAULT_PRIORITIES[TaskType.IMAGE_SCORE]
    assert task.owner_id == owner
    assert task.payload == {"photo_id": str(photo_id)}


def test_save_scores_writes_score_fields_from_vector():
    """合法评分写入 ImageScore，并带上向量模型与修订号。"""
    photo_id = uuid.uuid4()
    db = _db()
    vector = _vector(photo_id)
    scoring.save_scores(db, [(uuid.uuid4(), vector, _score())])
    added = db.add.call_args.args[0]
    assert isinstance(added, ImageScore)
    assert added.photo_id == photo_id
    assert added.embedding_model == ENCODER
    assert added.vector_revision == "rev-2"
    assert added.quality_score == 86.0
    assert added.pass_prob == 0.71
    assert added.model_version == VERSION
    db.delete.assert_not_called()


def test_save_scores_updates_existing_row_in_place():
    """已有评分行时复用同一行而不是新建。"""
    photo_id = uuid.uuid4()
    old = ImageScore(photo_id=photo_id, quality_score=1.0, memory_score=1.0, pass_prob=0.1,
                     reject_prob=0.1, rank_score=1.0, model_version=VERSION,
                     embedding_model=ENCODER, vector_revision="rev-1")
    db = _db([old])
    scoring.save_scores(db, [(uuid.uuid4(), _vector(photo_id), _score(memory_score=44.0))])
    added = db.add.call_args.args[0]
    assert added is old
    assert old.memory_score == 44.0
    assert old.vector_revision == "rev-2"


def test_save_scores_raises_on_invalid_score_when_not_inline():
    """非 inline 路径遇到非法评分直接抛错，不做任何写操作。"""
    db = _db()
    with pytest.raises(ValidationError):
        scoring.save_scores(db, [(uuid.uuid4(), _vector(uuid.uuid4()), _score(pass_prob=2.0))])
    db.delete.assert_not_called()
    db.add.assert_not_called()


def test_save_scores_inline_invalid_deletes_old_and_schedules_replay():
    """inline 路径遇到非法评分：删除旧行并登记补算任务。"""
    photo_id = uuid.uuid4()
    old = ImageScore(photo_id=photo_id, quality_score=1.0, memory_score=1.0, pass_prob=0.1,
                     reject_prob=0.1, rank_score=1.0, model_version=VERSION,
                     embedding_model=ENCODER, vector_revision="rev-1")
    db = _db([old])
    owner = uuid.uuid4()
    scoring.save_scores(db, [(owner, _vector(photo_id), _score(model_version="v0.0.1"))], inline=True)
    db.delete.assert_called_once_with(old)
    task = db.add.call_args.args[0]
    assert task.type == TaskType.IMAGE_SCORE
    assert task.payload == {"photo_id": str(photo_id)}


def test_save_scores_inline_invalid_without_old_row_only_schedules_replay():
    """没有旧行时 inline 非法评分只登记补算任务。"""
    photo_id = uuid.uuid4()
    db = _db()
    scoring.save_scores(db, [(uuid.uuid4(), _vector(photo_id), _score(quality_score=999.0))], inline=True)
    db.delete.assert_not_called()
    task = db.add.call_args.args[0]
    assert task.type == TaskType.IMAGE_SCORE
    assert task.payload == {"photo_id": str(photo_id)}


def test_save_scores_ignores_non_encoder_vectors_without_scheduling():
    """非中文 CLIP 向量不写评分，也不再登记补算。"""
    photo_id = uuid.uuid4()
    db = _db()
    scoring.save_scores(db, [(uuid.uuid4(), _vector(photo_id, model_name="clip-ViT-B-32"), _score())])
    db.delete.assert_not_called()
    db.add.assert_not_called()
