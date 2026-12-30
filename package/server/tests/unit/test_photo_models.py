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
    assert model_wait_reason(snapshot, TaskType.VISUAL_DESCRIPTION) is None
    snapshot["models"][-1]["status"] = "ready"
    assert model_wait_reason(snapshot, TaskType.VISUAL_DESCRIPTION) is None
    assert "AI 服务暂不可达" in model_wait_reason({"_unavailable": True}, TaskType.IMAGE_SCORE)
    assert "请升级 AI 服务" in model_wait_reason({"tasks": {"embedding": {}}}, TaskType.IMAGE_SCORE)


def test_score_worker_can_queue_full_batches():
    from app.service.task_worker import TaskWorker, get_chunk_size
    worker = SimpleNamespace(_get_concurrency_settings=lambda: {"ai_consumer": 1},
                             _get_resource_limits=lambda: {})
    assert get_chunk_size(TaskType.IMAGE_SCORE) == 256
    assert TaskWorker._prefetch_limit(worker, "AI", TaskType.IMAGE_SCORE) == 512


def test_photo_score_version_matches_ai_catalog():
    import json
    from pathlib import Path
    from app.service.tasks import image_score
    catalog = json.loads(
        (Path(__file__).resolve().parents[3] / "ai" / "app" / "model_catalog.json")
        .read_text(encoding="utf-8")
    )
    spec = next(model for model in catalog["models"] if model["id"] == "photoscore")
    assert image_score.VERSION == spec["revision"]


def test_photo_detail_uses_coalesced_analysis(face_sqlite_session):
    import uuid
    from sqlalchemy.orm import selectinload
    from app.db.models import Photo, ImageScore
    from app.db.models.photo import FileType
    from app.schemas.metadata import PhotoDetail
    db = face_sqlite_session
    photo = Photo(id=uuid.uuid4(), owner_id=uuid.uuid4(), file_path="no-file.jpg",
                  file_type=FileType.image, size=123)
    score = ImageScore(photo_id=photo.id, quality_score=91., memory_score=77.,
                       pass_prob=.9, reject_prob=.01, rank_score=1.5,
                       model_version="v1.0.0", embedding_model="chinese-clip-ViT-B-16",
                       vector_revision="rev")
    from app.db.models import ImageVector
    vector = ImageVector(photo_id=photo.id, content_revision="rev", model_name=score.embedding_model,
                         embedding=[1.] + [0.] * 511)
    db.add_all([photo, score, vector])
    db.commit()
    db.expire_all()
    loaded = db.query(Photo).options(selectinload(Photo.analysis)).filter(Photo.id == photo.id).one()
    detail = PhotoDetail.model_validate(loaded)
    assert detail.image_description.quality_score == 91.
    assert detail.image_description.memory_score == 77.
    assert detail.image_description.description is None

    from app.db.models import ImageDescription, PhotoAnalysis
    from app.crud.photo import get_all_photos
    from app.service.score_policy import preferred_sql
    from app.service.tasks import image_score as scoring
    from sqlalchemy import select
    legacy = ImageDescription(photo_id=photo.id, quality_score=14., memory_score=12., reason="旧评分")
    other = Photo(id=uuid.uuid4(), owner_id=photo.owner_id, file_path="legacy.jpg", file_type=FileType.image)
    empty = Photo(id=uuid.uuid4(), owner_id=photo.owner_id, file_path="empty.jpg", file_type=FileType.image)
    db.add_all([legacy, other, empty, ImageDescription(photo_id=other.id, quality_score=45., memory_score=12.)])
    db.commit()

    def ordered(direction):
        return [row.id for row in get_all_photos(db, user_id=photo.owner_id,
                                                  order_by="quality_score", order_dir=direction)]
    assert ordered("asc") == [other.id, photo.id, empty.id]
    assert ordered("desc") == [photo.id, other.id, empty.id]
    assert db.query(PhotoAnalysis).filter(preferred_sql(PhotoAnalysis)).one().photo_id == photo.id
    assert photo.analysis.reason is None
    # Use the actual ORM statement for the desktop point lookup regression.
    stmt = select(PhotoAnalysis.quality_score).where(PhotoAnalysis.photo_id == photo.id)
    sql = str(stmt.compile(db.get_bind(), compile_kwargs={"literal_binds": True}))
    plan = db.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + sql).all()
    assert not any("SCAN image_scores" in r[3] or "SCAN image_descriptions" in r[3] for r in plan)
    assert "FULL OUTER" not in sql
    for field, invalid in (("model_version", "v0"), ("vector_revision", "outdated"), ("embedding_model", "other")):
        initial = getattr(score, field)
        setattr(score, field, invalid)
        db.commit()
        db.expire_all()
        assert photo.analysis.quality_score == 14. and photo.analysis.reason == "旧评分"
        assert ordered("desc") == [other.id, photo.id, empty.id]
        setattr(score, field, initial)
    db.commit()
    db.expire_all()
    assert photo.analysis.quality_score == 91.
    vector.content_revision = "changed"
    db.commit()
    db.expire_all()
    assert photo.analysis.quality_score == 14.
    assert scoring.generate(db, SimpleNamespace(owner_id=photo.owner_id, payload={}))["generated_tasks"] == 1


@pytest.mark.asyncio
async def test_builtin_contract(monkeypatch):
    settings = SimpleNamespace(connections=[SimpleNamespace(id="builtin", enable=True)], ai_api_url="http://ai")
    result = dict(description="雨", narrative="下雨了")

    async def post(self, url, json):
        assert url == "http://ai/photo/analyze" and json == {"image": "abc"}
        return httpx.Response(200, request=httpx.Request("POST", url), json={"code": 0, "data": result})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    assert await visual.analyze_builtin(settings, "abc") == result
    result["description"] = " "
    with pytest.raises(ValueError):
        await visual.analyze_builtin(settings, "abc")


def test_refresh_keeps_existing_tags_and_memory():
    db = MagicMock()
    photo = SimpleNamespace(id=1, processed_tasks={})
    row = SimpleNamespace(quality_score=34., memory_score=83., tags=["花"], reason="旧原因")
    db.query.return_value.filter.return_value.first.return_value = row
    result = visual.VisualDescriptionStrategy()._save_result(
        db, 1, dict(description="花", narrative="开花了"), photo=photo)
    assert result["quality"] == 34. and row.memory_score == 83.
    assert row.tags == ["花"] and row.reason is None
    db.commit.assert_called_once()


@pytest.mark.asyncio
async def test_score_replay_and_projection(face_sqlite_session, monkeypatch):
    import uuid
    from app.db.models import Photo, ImageVector, ImageScore, ImageDescription, PhotoAnalysis
    from app.db.models.photo import FileType
    from app.db.models.task import Task
    from app.service.tasks import image_score as scoring
    db = face_sqlite_session
    owner = uuid.uuid4()
    photo = Photo(id=uuid.uuid4(), owner_id=owner, file_path="no-file.jpg", file_type=FileType.image)
    db.add(photo)
    vector = ImageVector(photo_id=photo.id, model_name=scoring.ENCODER, embedding=[1.] + [0.] * 511)
    db.add(vector)
    scoring.persist_inline(db, [(owner, vector, None)])
    db.commit()
    assert db.get(ImageVector, photo.id) is not None
    task = db.query(Task).filter_by(type=TaskType.IMAGE_SCORE).one()
    assert scoring.generate(db, SimpleNamespace(owner_id=owner, payload={}))["generated_tasks"] == 0
    record = dict(quality_score=96., memory_score=53., pass_prob=.88, reject_prob=.02,
                  rank_score=1.5, model_version=scoring.VERSION)

    async def post(self, url, json):
        assert url.endswith("/embedding/score") and json["vectors"][0][0] == 1
        return httpx.Response(200, request=httpx.Request("POST", url), json={"code": 0, "data": [record]})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(scoring.config_manager, "get_user_config",
                        lambda *_: SimpleNamespace(ai=SimpleNamespace(ai_api_url="http://ai")))
    result = await scoring.ImageScoreStrategy().process(None, task, db)
    assert result["status"] == "completed", result
    assert db.get(ImageScore, photo.id).vector_revision == vector.content_revision
    assert db.query(ImageDescription).count() == 0
    assert photo.analysis.quality_score == 96
    assert db.query(PhotoAnalysis).one().memory_score == 53
    db.add(ImageDescription(photo_id=photo.id, quality_score=14, memory_score=25, description="花"))
    db.commit()
    assert photo.analysis.quality_score == 96 and photo.analysis.description == "花"
    vector.model_name = "clip-ViT-B-32"
    scoring.persist_inline(db, [(owner, vector, record)])
    db.commit()
    assert db.get(ImageScore, photo.id) is None
    assert photo.analysis.quality_score == 14


def test_sqlite_score_migration_reversible():
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = Path(__file__).parents[2] / "alembic_sqlite/versions/photo_score_sqlite_0037_image_scores.py"
    spec = importlib.util.spec_from_file_location("score_sqlite", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with sa.create_engine("sqlite://").begin() as conn:
        migration.op = Operations(MigrationContext.configure(conn))
        conn.exec_driver_sql("CREATE TABLE photos (id CHAR(36) PRIMARY KEY)")
        conn.exec_driver_sql("CREATE TABLE image_vectors (model_name TEXT)")
        conn.exec_driver_sql("INSERT INTO image_vectors VALUES ('chinese-clip-ViT-B-16')")
        conn.exec_driver_sql("CREATE TABLE tasks (id, type, status, priority, payload, attempt_count,"
                             "total_items, processed_items, created_at, updated_at)")
        migration.upgrade()
        assert sa.inspect(conn).has_table("image_scores")
        assert conn.exec_driver_sql("SELECT type FROM tasks").scalar_one() == "IMAGE_SCORE"
        migration.downgrade()
        assert not sa.inspect(conn).has_table("image_scores")
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM tasks").scalar_one() == 0


def test_postgres_score_migration_sql():
    import importlib.util
    from io import StringIO
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = Path(__file__).parents[2] / "alembic/versions/photo_score_pg_0037_image_scores.py"
    spec = importlib.util.spec_from_file_location("score_pg", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    sql = StringIO()
    migration.op = Operations(MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": sql}))
    migration.upgrade()
    migration.downgrade()
    assert "photo_id UUID" in sql.getvalue()
    assert "INSERT INTO tasks" in sql.getvalue()
    assert "DROP TABLE image_scores" in sql.getvalue()


def test_inline_score_write_failure_keeps_embedding(face_sqlite_session, monkeypatch):
    import uuid
    from app.db.models import Photo, ImageVector, ImageScore
    from app.db.models.photo import FileType
    from app.db.models.task import Task
    from app.service.tasks import image_score as scoring

    db = face_sqlite_session
    photo = Photo(id=uuid.uuid4(), owner_id=uuid.uuid4(), file_path="no-file.jpg", file_type=FileType.image)
    vector = ImageVector(photo_id=photo.id, model_name=scoring.ENCODER, embedding=[1.] + [0.] * 511)
    db.add_all([photo, vector])

    def fail(db, *args, **kwargs):
        db.add(ImageScore(photo_id=photo.id))
        db.flush()

    monkeypatch.setattr(scoring, "save_scores", fail)
    scoring.persist_inline(db, [(photo.owner_id, vector, None)])
    db.commit()
    assert db.get(ImageVector, photo.id) is not None
    assert db.get(ImageScore, photo.id) is None
    assert db.query(Task).filter_by(type=TaskType.IMAGE_SCORE, photo_id=photo.id).count() == 1


@pytest.mark.postgres
def test_postgres_score_migration_transaction(request):
    import importlib.util
    import os
    import uuid
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    if "postgres" not in request.config.getoption("markexpr"):
        pytest.skip("Select postgres explicitly")
    path = Path(__file__).parents[2] / "alembic/versions/photo_score_pg_0037_image_scores.py"
    spec = importlib.util.spec_from_file_location("score_pg_tx", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine(os.environ["TS_DB_URL"], connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                schema = "score_test_" + uuid.uuid4().hex
                conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                conn.exec_driver_sql("CREATE TABLE photos (id UUID PRIMARY KEY)")
                conn.exec_driver_sql("CREATE TABLE image_vectors (model_name TEXT)")
                conn.exec_driver_sql("INSERT INTO image_vectors VALUES ('chinese-clip-ViT-B-16')")
                conn.exec_driver_sql("CREATE TABLE tasks (id UUID, type TEXT, status TEXT, priority INT, "
                                     "payload JSON, attempt_count INT, total_items INT, processed_items INT, "
                                     "created_at TIMESTAMP, updated_at TIMESTAMP)")
                migration.op = Operations(MigrationContext.configure(conn))
                migration.upgrade()
                assert conn.exec_driver_sql("SELECT type FROM tasks").scalar_one() == "IMAGE_SCORE"
                from app.db.models import Photo, PhotoAnalysis, ImageScore
                from app.db.models.image_score import join_scores, ENCODER, VERSION
                conn.exec_driver_sql("CREATE TABLE image_descriptions (id INT PRIMARY KEY, photo_id UUID, "
                                     "quality_score FLOAT, memory_score FLOAT, description TEXT, tags JSON, "
                                     "reason TEXT, narrative TEXT, created_at TIMESTAMP)")
                conn.exec_driver_sql("ALTER TABLE image_vectors ADD COLUMN photo_id UUID, "
                                     "ADD COLUMN content_revision TEXT, ADD COLUMN embedding TEXT")
                pid = uuid.uuid4()
                conn.execute(sa.text("INSERT INTO photos VALUES (:pid)"), {"pid": pid})
                conn.execute(sa.text("UPDATE image_vectors SET photo_id=:pid, content_revision='v', embedding='x'"),
                             {"pid": pid})
                conn.execute(sa.text("INSERT INTO image_descriptions(id,photo_id,quality_score) VALUES(1,:pid,5)"),
                             {"pid": pid})
                conn.execute(ImageScore.__table__.insert().values(
                    photo_id=pid, quality_score=88, memory_score=45, pass_prob=.85, reject_prob=.04,
                    rank_score=2, model_version=VERSION, embedding_model=ENCODER, vector_revision="v"))
                point = sa.select(PhotoAnalysis.quality_score).where(PhotoAnalysis.photo_id == pid)
                assert conn.execute(point).scalar_one() == 88
                assert conn.execute(join_scores(sa.select(Photo.id))).scalar_one() == pid
                conn.exec_driver_sql("UPDATE image_vectors SET content_revision='changed'")
                assert conn.execute(point).scalar_one() == 5
                migration.downgrade()
                assert conn.exec_driver_sql("SELECT COUNT(*) FROM tasks").scalar_one() == 0
            finally:
                tx.rollback()
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_embedding_batch_saves_scores_without_caption(face_sqlite_session, tmp_path, monkeypatch):
    import uuid
    from unittest.mock import AsyncMock
    from app.db.models import Photo, ImageVector, ImageScore
    from app.db.models.photo import FileType
    from app.db.models.task import Task
    from app.service import clip_classification
    from app.service.tasks import image_embedding as embedding, image_score as scoring

    db = face_sqlite_session
    owner = uuid.uuid4()
    path = tmp_path / "input.jpg"
    path.write_bytes(b"stub")
    photos = [Photo(id=uuid.uuid4(), owner_id=owner, file_path=str(tmp_path / f"{i}.jpg"),
                    file_type=FileType.image) for i in range(2)]
    db.add_all(photos)
    db.commit()
    tasks = [Task(id=uuid.uuid4(), owner_id=owner, type=TaskType.IMAGE_EMBEDDING,
                  payload={"photo_id": str(p.id)}) for p in photos]
    monkeypatch.setattr(embedding.storage, "get_available_photo_path", lambda *_: str(path))
    monkeypatch.setattr(embedding.config_manager, "get_user_config",
                        lambda *_: SimpleNamespace(ai=SimpleNamespace(ai_api_url="http://ai")))
    monkeypatch.setattr(clip_classification, "enqueue_photos", MagicMock())
    record = dict(quality_score=86., memory_score=35., pass_prob=.71, reject_prob=.06,
                  rank_score=1.5, model_version=scoring.VERSION)
    response = MagicMock(status=200, headers={"X-Embedding-Model": scoring.ENCODER})
    response.json = AsyncMock(return_value={"code": 0, "data": {
        "embeddings": [[1.] + [0.] * 511] * 2, "scores": [record, None]}})
    session = MagicMock()
    session.post.return_value.__aenter__.return_value = response
    client = MagicMock()
    client.return_value.__aenter__.return_value = session
    monkeypatch.setattr(embedding.aiohttp, "ClientSession", client)
    results = await embedding.ImageEmbeddingStrategy().process_batch(None, tasks, db)
    assert all(item["status"] == "completed" for item in results), results
    assert session.post.call_count == 1 and session.post.call_args.kwargs["json"]["include_scores"]
    assert db.query(ImageVector).count() == 2
    assert photos[0].analysis.quality_score == 86
    assert db.get(ImageScore, photos[1].id) is None
    assert db.query(Task).filter_by(type=TaskType.IMAGE_SCORE).one().photo_id == photos[1].id


def test_score_confidence_rules():
    from app.service.score_policy import cleanup_detail, preferred, similar_key
    zero = SimpleNamespace(quality_score=0., memory_score=0.)
    assert cleanup_detail(zero, 40)["quality_score"] == 0.
    zero.reject_prob = .49
    assert cleanup_detail(zero, 40) is None
    zero.reject_prob = .50
    assert cleanup_detail(zero, 40)
    assert preferred(90, 42, .7, .1)
    assert not preferred(96, 84, .1, .8)
    assert preferred(75, 60, None, None)
    one = SimpleNamespace(quality_score=90, memory_score=42, pass_prob=.9, reject_prob=.05, rank_score=1)
    two = SimpleNamespace(**{**vars(one), "rank_score": 2})
    assert similar_key(two) > similar_key(one) > similar_key(zero) > similar_key(None)
