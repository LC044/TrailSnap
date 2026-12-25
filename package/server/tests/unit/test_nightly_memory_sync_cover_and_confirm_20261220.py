from datetime import datetime
from uuid import uuid4

import pytest

from app.db.models.image_description import ImageDescription
from app.db.models.memory import MemoryStatus
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.user import User
from app.schemas.memory import MemoryCreate, MemoryUpdate
from app.service import memory as memory_service


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name):
    user = User(id=uuid4(), username=name, hashed_password="x")
    db.add(user)
    db.commit()
    return user


def _photo(db, owner_id, captured_at, index, image_type=None):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, filename=f"cover-{index}.jpg",
        file_path=f"/photos/cover-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False, image_type=image_type,
    )
    db.add(photo)
    db.flush()
    return photo


def _memory(db, owner_id, photos, cover=None):
    return memory_service.create(db, owner_id, MemoryCreate(
        title="同步覆盖的记忆", photo_ids=[photo.id for photo in photos],
        cover_photo_id=cover.id if cover is not None else None,
    ))


def _sync(db, row, owner_id, day):
    return memory_service.update(db, row, owner_id, MemoryUpdate(
        start_time=datetime(day.year, day.month, day.day, 0, 0),
        end_time=datetime(day.year, day.month, day.day, 23, 59, 59),
        sync_photos_by_time=True,
    ))


def test_sync_falls_back_to_screenshots_when_no_other_candidate_exists(face_sqlite_session):
    """区间内只有截图时同步必须回退到截图，而不是直接 400。"""
    db = face_sqlite_session
    owner = _user(db, "memory-sync-screenshot-owner")

    outside = _photo(db, owner.id, datetime(2026, 10, 1, 9, 0), 1)
    screenshot = _photo(
        db, owner.id, datetime(2026, 7, 5, 10, 0), 2, image_type=ImageType.SCREENSHOT
    )
    db.commit()

    row = _memory(db, owner.id, [outside], cover=outside)
    row = _sync(db, row, owner.id, datetime(2026, 7, 5))

    assert [link.photo_id for link in row.photo_links] == [screenshot.id]
    assert row.cover_photo_id == screenshot.id
    assert row.cover_source == "system"


def test_sync_chooses_cover_by_description_score_when_old_cover_leaves_the_window(face_sqlite_session):
    """旧封面失效时按图片描述评分挑选新封面，而不是简单取第一张。"""
    db = face_sqlite_session
    owner = _user(db, "memory-sync-cover-score-owner")

    outside = _photo(db, owner.id, datetime(2026, 10, 2, 9, 0), 1)
    first = _photo(db, owner.id, datetime(2026, 7, 6, 9, 0), 2)
    second = _photo(db, owner.id, datetime(2026, 7, 6, 20, 0), 3)
    db.add_all([
        ImageDescription(photo_id=first.id, memory_score=10, quality_score=10),
        ImageDescription(photo_id=second.id, memory_score=80, quality_score=90),
    ])
    db.commit()

    row = _memory(db, owner.id, [outside], cover=outside)
    row = _sync(db, row, owner.id, datetime(2026, 7, 6))

    assert [link.photo_id for link in row.photo_links] == [first.id, second.id]
    assert row.cover_photo_id == second.id
    assert row.cover_source == "system"


def test_sync_marks_new_links_unconfirmed_until_the_memory_is_confirmed(face_sqlite_session):
    """候选记忆新增的关联保持未确认，确认后再次同步会补齐已确认标记。"""
    db = face_sqlite_session
    owner = _user(db, "memory-sync-confirm-owner")

    retained = _photo(db, owner.id, datetime(2026, 7, 7, 9, 0), 1)
    added = _photo(db, owner.id, datetime(2026, 7, 7, 20, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [retained], cover=retained)
    assert row.photo_links[0].is_confirmed is True

    row.status = MemoryStatus.CANDIDATE
    db.commit()
    row = _sync(db, row, owner.id, datetime(2026, 7, 7))
    links = {link.photo_id: link for link in row.photo_links}
    # 候选记忆新增的关联是未确认的；既有关联不会被降级。
    assert links[added.id].is_confirmed is False
    assert links[retained.id].is_confirmed is True

    links[retained.id].is_confirmed = False
    row.status = MemoryStatus.CONFIRMED
    db.commit()
    row = _sync(db, row, owner.id, datetime(2026, 7, 7))
    links = {link.photo_id: link for link in row.photo_links}
    assert links[retained.id].is_confirmed is True
    assert links[added.id].is_confirmed is True
