"""Persist inline scores and replay missing scores without opening the photos."""
import logging
from collections import defaultdict

import httpx
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_

from app.core.config_manager import config_manager
from app.db.models.image_score import ENCODER, VERSION
from app.db.models import ImageScore, ImageVector, Photo
from app.db.models.task import Task, TaskType, TaskStatus, DEFAULT_PRIORITIES
from app.service.task_strategy import BaseTaskStrategy, TaskStrategyFactory
from app.service.tasks.ai_runtime import AIBatchSession

logger = logging.getLogger(__name__)


class Score(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    quality_score: float = Field(ge=0, le=100)
    memory_score: float = Field(ge=0, le=100)
    pass_prob: float = Field(ge=0, le=1)
    reject_prob: float = Field(ge=0, le=1)
    rank_score: float
    model_version: Literal[VERSION]


def unpack(data):
    if isinstance(data, list):  # Old AI service
        return data, []
    batch = data["data"]
    vectors = batch["embeddings"]
    scores = batch.get("scores")
    return vectors, scores if isinstance(scores, list) and len(scores) == len(vectors) else []


def pending(owner_id, photo_id):
    return Task(type=TaskType.IMAGE_SCORE, owner_id=owner_id, status=TaskStatus.PENDING,
                priority=DEFAULT_PRIORITIES[TaskType.IMAGE_SCORE], payload={"photo_id": str(photo_id)})


def save_scores(db, rows, *, inline=False):
    """Rows are (owner_id, locked or freshly flushed vector, score)."""
    existing = {r.photo_id: r for r in db.query(ImageScore).filter(
        ImageScore.photo_id.in_([v.photo_id for _, v, _ in rows])).all()}
    for owner_id, vector, data in rows:
        old = existing.get(vector.photo_id)
        try:
            value = Score.model_validate(data) if vector.model_name == ENCODER else None
        except ValidationError:
            if not inline:
                raise
            value = None
        if value is None:
            if old is not None:
                db.delete(old)
            if vector.model_name == ENCODER:
                db.add(pending(owner_id, vector.photo_id))
            continue
        row = old or ImageScore(photo_id=vector.photo_id)
        row.embedding_model = vector.model_name
        row.vector_revision = vector.content_revision
        for key, field in value.model_dump().items():
            setattr(row, key, field)
        db.add(row)


def persist_inline(db, rows):
    if not rows:
        return
    db.flush()  # materialize ImageVector.content_revision before the savepoint
    try:
        with db.begin_nested():
            save_scores(db, rows, inline=True)
    except Exception:
        logger.exception("PhotoScore write failed, retaining embeddings and scheduling replay")
        for owner, vector, _ in rows:
            if vector.model_name == ENCODER:
                db.add(pending(owner, vector.photo_id))


def generate(db, task):
    query = db.query(Photo.id, Photo.owner_id).join(ImageVector, ImageVector.photo_id == Photo.id).outerjoin(
        ImageScore, ImageScore.photo_id == Photo.id).filter(
        Photo.is_deleted.is_(False), ImageVector.model_name == ENCODER, ImageVector.embedding.is_not(None))
    if task.owner_id is not None:
        query = query.filter(Photo.owner_id == task.owner_id)
    if not (task.payload or {}).get("force"):
        query = query.filter(or_(ImageScore.photo_id.is_(None), ImageScore.model_version != VERSION,
                                 ImageScore.embedding_model != ENCODER,
                                 ImageScore.vector_revision != ImageVector.content_revision))
    query = query.filter(~db.query(Task.id).filter(
        Task.type == TaskType.IMAGE_SCORE, Task.photo_id == Photo.id,
        Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING])).exists())
    count, cursor = 0, None
    while True:
        page = query if cursor is None else query.filter(Photo.id > cursor)
        rows = page.order_by(Photo.id).limit(500).all()
        if not rows:
            break
        cursor = rows[-1][0]
        db.add_all([pending(owner, pid) for pid, owner in rows])
        db.commit()
        count += len(rows)
    return {"generated_tasks": count}


@TaskStrategyFactory.register(TaskType.IMAGE_SCORE)
class ImageScoreStrategy(BaseTaskStrategy):
    task_category = "AI"
    resource_key = "embedding"

    async def process(self, worker, task, db):
        if not (task.payload or {}).get("photo_id"):
            return generate(db, task)
        return (await self.process_batch(worker, [task], db))[0]

    async def process_batch(self, worker, tasks, db):
        groups = defaultdict(list)
        results = []
        for task in tasks:
            item = {"task_id": task.id, "task_type": task.type, "status": "completed"}
            results.append(item)
            if (task.payload or {}).get("photo_id"):
                groups[task.owner_id].append((task.payload["photo_id"], item))
            else:
                item["result"] = generate(db, task)
        for owner, group in groups.items():
            try:
                ids = [pid for pid, _ in group]
                query = db.query(ImageVector).join(Photo, Photo.id == ImageVector.photo_id).filter(
                    ImageVector.photo_id.in_(ids), Photo.owner_id == owner, Photo.is_deleted.is_(False),
                    ImageVector.model_name == ENCODER, ImageVector.embedding.is_not(None))
                snapshot = {v.photo_id: (v.content_revision, list(map(float, v.embedding))) for v in query}
                available = {str(pid) for pid in snapshot}
                for pid, item in group:
                    if str(pid) not in available:
                        item["result"] = {"status": "skipped", "reason": "照片不存在或缺少可用的中文 CLIP 向量"}
                if not snapshot:
                    db.rollback()
                    continue
                url = config_manager.get_user_config(owner, db).ai.ai_api_url.rstrip("/")
                db.rollback()
                async with httpx.AsyncClient(timeout=60) as client:
                    response = await client.post(url + "/embedding/score", json={
                        "model": ENCODER, "vectors": [row[1] for row in snapshot.values()]})
                    if response.status_code in (404, 503):
                        raise RuntimeError("等待 AI 模型：照片评分服务不可用，请检查模型或升级 AI 服务")
                    response.raise_for_status()
                    scores = dict(zip(snapshot, response.json()["data"], strict=True))
                if isinstance(db, AIBatchSession):
                    db.begin_write()
                rows = []
                invalid = set()
                for vector in query.populate_existing().with_for_update():
                    pid = vector.photo_id
                    if pid not in snapshot or snapshot[pid][0] != vector.content_revision:
                        continue
                    try:
                        score = Score.model_validate(scores[pid])
                    except ValidationError:
                        invalid.add(str(pid))
                        continue
                    rows.append((owner, vector, score))
                saved = {str(v.photo_id) for _, v, _ in rows}
                for pid, item in group:
                    if str(pid) in available and str(pid) not in saved and str(pid) not in invalid:
                        item["result"] = {"status": "skipped", "reason": "补算期间向量发生变化"}
                    if str(pid) in invalid:
                        item.update(status="failed", error="无效的向量、评分结果或模型版本")
                if rows:
                    save_scores(db, rows)
                db.commit()
            except Exception as exc:
                db.rollback()
                logger.exception("PhotoScore replay failed")
                for _, item in group:
                    if "result" not in item:
                        item.update(status="failed", error=str(exc))
        return results

    def release_resources(self):
        pass
