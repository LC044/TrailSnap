"""Nightly 2026-11-29: app/service/cleanup_resume.py 目录状态与冻结哈希盲区。

覆盖 catalog_state 的重复/相似模式、include_hashes、compare_all 与快照上界分支，
以及 frozen_hash_state 的 in_scope 与 compare_all 分支。
"""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models.image_vector import ImageVector
from app.db.models.photo import FileType, Photo
from app.db.models.toolbox import CleanupScope, ToolboxPlan
from app.db.models.user import User
from app.schemas.toolbox import MediaScope, PlanRequest, ToolConfig
from app.service.cleanup_resume import catalog_state, frozen_hash_state

pytestmark = [pytest.mark.smoke, pytest.mark.module_toolbox]


def _photo(owner_id, index, *, file_type=FileType.image, md5=None, deleted=False):
    return Photo(id=UUID(int=index), owner_id=owner_id, filename=f"{index}.jpg",
                 file_path=f"/library/{index}.jpg", file_type=file_type, size=100 + index,
                 md5=md5 or f"md5-{index}", is_deleted=deleted,
                 photo_time=datetime(2025, 1, 1) + timedelta(days=index))


def _request(cleanup_mode="duplicate", *, compare_all=False, excluded_ids=None):
    return PlanRequest(
        scope=MediaScope(source="all", media_type="all", excluded_ids=excluded_ids or []),
        config=ToolConfig(kind="cleanup", cleanup_mode=cleanup_mode, compare_all=compare_all),
    )


@pytest.fixture
def catalog():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    owner, other = uuid4(), uuid4()
    db.add_all([User(id=owner, username="cleanup-owner", hashed_password="x"),
                User(id=other, username="cleanup-other", hashed_password="x")])
    images = [_photo(owner, 1), _photo(owner, 2), _photo(owner, 3)]
    video = _photo(owner, 4, file_type=FileType.video)
    deleted = _photo(owner, 5, deleted=True)
    foreign = _photo(other, 6)
    db.add_all(images + [video, deleted, foreign])
    db.commit()
    yield db, SimpleNamespace(id=owner), SimpleNamespace(id=other), images
    db.close()
    engine.dispose()


def test_catalog_state_duplicate_scope_covers_only_owned_alive_images(catalog):
    db, owner, _, _, images = catalog
    state = catalog_state(db, owner, _request())
    assert set(state) == {"scope"}
    # 只按当前用户的存活图片计算范围摘要；视频/已删除/他人照片都不参与。
    before = state["scope"]
    db.add(_photo(owner.id, 7))
    db.commit()
    assert catalog_state(db, owner, _request())["scope"] != before


def test_catalog_state_duplicate_omits_hash_digest_without_hashes(catalog):
    db, owner, _, _, _ = catalog
    assert "hashes" not in catalog_state(db, owner, _request())


def test_catalog_state_include_hashes_follows_md5(catalog):
    db, owner, _, _, images = catalog
    state = catalog_state(db, owner, _request(), include_hashes=True)
    assert "hashes" in state
    db.query(Photo).filter(Photo.id == images[0].id).update({"md5": "changed"})
    db.commit()
    assert catalog_state(db, owner, _request(), include_hashes=True)["hashes"] != state["hashes"]


def test_catalog_state_snapshot_upper_truncates_scope(catalog):
    db, owner, _, _, images = catalog
    full = catalog_state(db, owner, _request())["scope"]
    truncated = catalog_state(db, owner, _request(), snapshot={"snapshot_upper": str(images[1].id)})["scope"]
    assert truncated != full
    empty = catalog_state(db, owner, _request(), snapshot={"snapshot_upper": None})["scope"]
    assert empty != full


def test_catalog_state_similar_mode_reports_vector_digest(catalog):
    db, owner, _, _, images = catalog
    state = catalog_state(db, owner, _request("similar"))
    assert "vectors" in state and "scope" in state
    before = state["vectors"]
    db.add(ImageVector(photo_id=images[0].id, embedding=[0.0] * 512, model_name="clip-ViT-B-32"))
    db.commit()
    assert catalog_state(db, owner, _request("similar"))["vectors"] != before


def test_catalog_state_compare_all_adds_reference_digests(catalog):
    db, owner, _, _, _ = catalog
    state = catalog_state(db, owner, _request("duplicate", compare_all=True), include_hashes=True)
    assert {"scope", "references", "hashes", "reference_hashes"} <= set(state)
    plain = catalog_state(db, owner, _request("duplicate", compare_all=True))
    assert "reference_hashes" not in plain


def test_frozen_hash_state_only_covers_in_scope_rows(catalog):
    db, owner, _, _, images = catalog
    plan = ToolboxPlan(id=uuid4(), owner_id=owner.id, kind="cleanup", status="preview", version=1,
                       request={}, summary={}, created_at=datetime.utcnow(),
                       expires_at=datetime.utcnow() + timedelta(hours=1))
    db.add(plan)
    db.add_all([CleanupScope(plan_id=plan.id, photo_id=images[0].id, in_scope=True),
                CleanupScope(plan_id=plan.id, photo_id=images[1].id, in_scope=False)])
    db.commit()
    state = frozen_hash_state(db, plan, False)
    assert set(state) == {"hashes"}
    with_all = frozen_hash_state(db, plan, True)
    assert "reference_hashes" in with_all
    assert with_all["reference_hashes"] != state["hashes"]
