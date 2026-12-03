"""Nightly watch 2026-12-02 (slot 2) - app/service/cleanup_resume.py 预览复用盲区。

覆盖 request_key 归一化、catalog_state 目录摘要、freshness 判定、frozen_hash_state
范围划分与 reusable_preview 复用条件。这里用到 JSON 路径查询与流式游标，
mock 无法忠实模拟，因此使用真实 SQLite 会话。
"""
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.db.models  # noqa: F401  (在 Base.metadata 上注册所有表)
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.toolbox import CleanupScope, ToolboxPlan
from app.db.models.user import User
from app.schemas.toolbox import MediaScope, PlanRequest, ToolConfig
from app.service import cleanup_resume


@pytest.fixture()
def cleanup_session(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'cleanup.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _user(session):
    user = User(username="resume-owner", email="resume-owner@example.com", hashed_password="x")
    session.add(user)
    session.commit()
    return user


def _photo(session, user, filename, md5, size=10):
    photo = Photo(owner_id=user.id, filename=filename, file_type=FileType.image,
                  upload_time=datetime.utcnow(), size=size, md5=md5)
    photo.file_path = f"/library/{filename}"
    session.add(photo)
    session.commit()
    return photo


def _config(**kwargs):
    return ToolConfig(kind="cleanup", cleanup_mode="duplicate", **kwargs)


def _request(photo_ids=None, source="all", config=None):
    return PlanRequest(scope=MediaScope(source=source, photo_ids=list(photo_ids or [])),
                       config=config or _config())


def _plan(session, user, request, *, summary, status="preview", expires_in=timedelta(hours=1)):
    plan = ToolboxPlan(owner_id=user.id, kind="cleanup", status=status,
                       request=request.model_dump(mode="json"), summary=summary,
                       expires_at=datetime.utcnow() + expires_in)
    session.add(plan)
    session.commit()
    return plan


def test_request_key_normalizes_selection_and_ignores_foreign_scope_fields(cleanup_session):
    user = _user(cleanup_session)
    first_photo = _photo(cleanup_session, user, "a.jpg", "md5-a")
    second_photo = _photo(cleanup_session, user, "b.jpg", "md5-b")
    config = _config()

    forward = cleanup_resume.request_key(_request([first_photo.id, second_photo.id], "selected", config))
    reversed_order = cleanup_resume.request_key(_request([second_photo.id, first_photo.id], "selected", config))
    duplicated = cleanup_resume.request_key(
        _request([first_photo.id, second_photo.id, first_photo.id], "selected", config))
    assert forward == reversed_order == duplicated

    mixed = MediaScope(source="selected", photo_ids=[first_photo.id, second_photo.id],
                       album_ids=[uuid.uuid4()])
    assert cleanup_resume.request_key(PlanRequest(scope=mixed, config=config)) == forward

    broader = _request([first_photo.id, second_photo.id], "selected", _config(compare_all=True))
    assert cleanup_resume.request_key(broader) != forward


def test_catalog_state_digest_tracks_scope_and_content(cleanup_session):
    user = _user(cleanup_session)
    _photo(cleanup_session, user, "a.jpg", "md5-a", size=10)
    request = _request()

    plain = cleanup_resume.catalog_state(cleanup_session, user, request)
    assert set(plain) == {"scope"}

    with_hashes = cleanup_resume.catalog_state(cleanup_session, user, request, include_hashes=True)
    assert set(with_hashes) == {"scope", "hashes"}
    assert with_hashes["hashes"] != with_hashes["scope"]

    _photo(cleanup_session, user, "b.jpg", "md5-b", size=20)
    changed = cleanup_resume.catalog_state(cleanup_session, user, request, include_hashes=True)
    assert changed["scope"] != with_hashes["scope"]
    assert changed["hashes"] != with_hashes["hashes"]


def test_freshness_reports_current_changed_expired_and_finished(cleanup_session):
    user = _user(cleanup_session)
    _photo(cleanup_session, user, "a.jpg", "md5-a")
    request = _request()
    state = cleanup_resume.catalog_state(cleanup_session, user, request, include_hashes=True)
    plan = _plan(cleanup_session, user, request, summary={"catalog_state": state})

    assert cleanup_resume.freshness(cleanup_session, user, plan) == "current"

    _photo(cleanup_session, user, "b.jpg", "md5-b")
    assert cleanup_resume.freshness(cleanup_session, user, plan) == "changed"

    plan.expires_at = datetime.utcnow() - timedelta(minutes=1)
    cleanup_session.commit()
    assert cleanup_resume.freshness(cleanup_session, user, plan) == "expired"

    plan.expires_at = datetime.utcnow() + timedelta(hours=1)
    plan.status = "completed"
    cleanup_session.commit()
    assert cleanup_resume.freshness(cleanup_session, user, plan) is None


def test_freshness_is_unknown_without_hash_snapshot(cleanup_session):
    user = _user(cleanup_session)
    _photo(cleanup_session, user, "a.jpg", "md5-a")
    request = _request()
    state = cleanup_resume.catalog_state(cleanup_session, user, request, include_hashes=True)

    plan = _plan(cleanup_session, user, request, summary={"catalog_state": {"scope": "frozen"}})
    assert cleanup_resume.freshness(cleanup_session, user, plan) == "unknown"

    plan.summary = {}
    cleanup_session.commit()
    assert cleanup_resume.freshness(cleanup_session, user, plan) == "unknown"

    plan.summary = {"catalog_state": state, "hash_failed": True}
    cleanup_session.commit()
    assert cleanup_resume.freshness(cleanup_session, user, plan) == "unknown"


def test_frozen_hash_state_separates_in_scope_from_references(cleanup_session):
    user = _user(cleanup_session)
    in_scope_photo = _photo(cleanup_session, user, "a.jpg", "md5-a")
    outside_photo = _photo(cleanup_session, user, "b.jpg", "md5-b")
    request = _request()
    plan = _plan(cleanup_session, user, request, summary={})
    cleanup_session.add(CleanupScope(plan_id=plan.id, photo_id=in_scope_photo.id, in_scope=True))
    cleanup_session.add(CleanupScope(plan_id=plan.id, photo_id=outside_photo.id, in_scope=False))
    cleanup_session.commit()

    scoped = cleanup_resume.frozen_hash_state(cleanup_session, plan, compare_all=False)
    assert set(scoped) == {"hashes"}

    full = cleanup_resume.frozen_hash_state(cleanup_session, plan, compare_all=True)
    assert set(full) == {"hashes", "reference_hashes"}
    assert full["hashes"] == scoped["hashes"]
    assert full["reference_hashes"] != full["hashes"]


def test_reusable_preview_requires_matching_key_and_fresh_catalog(cleanup_session):
    user = _user(cleanup_session)
    _photo(cleanup_session, user, "a.jpg", "md5-a")
    request = _request()
    state = cleanup_resume.catalog_state(cleanup_session, user, request, include_hashes=True)
    plan = _plan(cleanup_session, user, request, summary={
        "catalog_state": state,
        "cleanup_request_key": cleanup_resume.request_key(request),
        "candidate": 2,
    })

    assert cleanup_resume.latest_preview(cleanup_session, user, "duplicate") is plan
    assert cleanup_resume.reusable_preview(cleanup_session, user, request) is plan

    _photo(cleanup_session, user, "b.jpg", "md5-b")
    assert cleanup_resume.reusable_preview(cleanup_session, user, request) is None
