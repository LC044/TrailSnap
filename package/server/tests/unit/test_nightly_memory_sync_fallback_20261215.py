from datetime import datetime
from uuid import uuid4

import pytest

from app.db.models.memory import MemoryStatus
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.user import User
from app.schemas.memory import MemoryCreate, MemoryUpdate
from app.service import memory as memory_service


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name="memory-fallback-owner"):
    user = User(id=uuid4(), username=name, hashed_password="x")
    db.add(user)
    db.commit()
    return user


def _photo(db, owner_id, captured_at, index):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, filename=f"fallback-{index}.jpg",
        file_path=f"/photos/fallback-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False,
    )
    db.add(photo)
    db.flush()
    return photo


def test_sync_falls_back_to_screenshots_when_range_has_no_regular_photos(face_sqlite_session):
    """区间内只有截图时同步不会得到空记忆：应回退纳入该截图。"""
    db = face_sqlite_session
    owner = _user(db, "memory-screenshot-owner")

    shot = _photo(db, owner.id, datetime(2026, 6, 1, 10, 0), 1)
    shot.image_type = ImageType.SCREENSHOT
    _photo(db, owner.id, datetime(2026, 6, 5, 10, 0), 2)  # 区间外
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="只有截图的一天", photo_ids=[shot.id], cover_photo_id=shot.id),
    )

    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 6, 1, 0, 0),
            end_time=datetime(2026, 6, 1, 23, 59, 59),
            sync_photos_by_time=True,
        ),
    )

    assert [link.photo_id for link in row.photo_links] == [shot.id]
    assert row.cover_photo_id == shot.id


def test_sync_rejects_reversed_date_range_without_dropping_existing_links(face_sqlite_session):
    """开始晚于结束时同步必须 400，且原有照片关联不被清空。"""
    db = face_sqlite_session
    owner = _user(db, "memory-reversed-owner")

    photo = _photo(db, owner.id, datetime(2026, 6, 2, 10, 0), 1)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="顺序颠倒", photo_ids=[photo.id], cover_photo_id=photo.id),
    )

    with pytest.raises(Exception) as exc_info:
        memory_service.update(
            db,
            row,
            owner.id,
            MemoryUpdate(
                start_time=datetime(2026, 6, 3, 0, 0),
                end_time=datetime(2026, 6, 1, 23, 59, 59),
                sync_photos_by_time=True,
            ),
        )
    assert getattr(exc_info.value, "status_code", None) == 400
    assert [link.photo_id for link in row.photo_links] == [photo.id]


def test_sync_rotates_cover_to_system_and_orders_links_by_photo_time(face_sqlite_session):
    """旧封面出区间后封面必须自动轮换并标记为系统来源，链接按拍摄时间排序。"""
    db = face_sqlite_session
    owner = _user(db, "memory-cover-owner")

    old_cover = _photo(db, owner.id, datetime(2026, 6, 1, 9, 0), 1)
    later = _photo(db, owner.id, datetime(2026, 6, 2, 20, 0), 2)
    earlier = _photo(db, owner.id, datetime(2026, 6, 2, 7, 30), 3)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="轮换封面", photo_ids=[old_cover.id], cover_photo_id=old_cover.id),
    )
    assert row.cover_source == "user"

    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 6, 2, 0, 0),
            end_time=datetime(2026, 6, 2, 23, 59, 59),
            sync_photos_by_time=True,
            cover_photo_id=old_cover.id,
        ),
    )

    ordered = sorted(row.photo_links, key=lambda link: link.sort_order)
    assert [link.photo_id for link in ordered] == [earlier.id, later.id]
    assert [link.sort_order for link in ordered] == [0, 1]
    assert row.cover_photo_id in {earlier.id, later.id}
    assert row.cover_source == "system"


def test_sync_on_candidate_memory_marks_new_links_unconfirmed(face_sqlite_session):
    """候选记忆（非 CONFIRMED）同步新增的关联不应被标记为已确认。"""
    db = face_sqlite_session
    owner = _user(db, "memory-candidate-owner")

    original = _photo(db, owner.id, datetime(2026, 6, 3, 12, 0), 1)
    fresh = _photo(db, owner.id, datetime(2026, 6, 4, 12, 0), 2)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="候选", photo_ids=[original.id], cover_photo_id=original.id),
    )
    row.status = MemoryStatus.CANDIDATE

    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 6, 4, 0, 0),
            end_time=datetime(2026, 6, 4, 23, 59, 59),
            sync_photos_by_time=True,
        ),
    )

    assert row.status == MemoryStatus.CANDIDATE
    assert [link.photo_id for link in row.photo_links] == [fresh.id]
    assert [link.is_confirmed for link in row.photo_links] == [False]
