from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.models.photo import FileType, Photo
from app.db.models.user import User
from app.schemas.memory import MemoryCreate, MemoryUpdate
from app.service import memory as memory_service


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name):
    user = User(id=uuid4(), username=name, hashed_password="x")
    db.add(user)
    db.commit()
    return user


def _photo(db, owner_id, captured_at, index):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, filename=f"validate-{index}.jpg",
        file_path=f"/photos/validate-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False,
    )
    db.add(photo)
    db.flush()
    return photo


def _memory(db, owner_id, photos):
    return memory_service.create(db, owner_id, MemoryCreate(
        title="同步校验的记忆", photo_ids=[photo.id for photo in photos],
    ))


def test_sync_without_dates_is_rejected(face_sqlite_session):
    """没有开始/结束日期时同步必须 400，而不是静默不处理。"""
    db = face_sqlite_session
    owner = _user(db, "memory-sync-no-dates-owner")

    undated = _photo(db, owner.id, None, 1)
    db.commit()

    row = _memory(db, owner.id, [undated])
    assert row.start_time is None and row.end_time is None

    with pytest.raises(HTTPException) as exc:
        memory_service.update(db, row, owner.id, MemoryUpdate(sync_photos_by_time=True))

    assert exc.value.status_code == 400
    assert "开始和结束日期" in exc.value.detail
    db.rollback()


def test_update_rejects_start_time_after_end_time(face_sqlite_session):
    """开始时间晚于结束时间时更新必须 400，且不落库。"""
    db = face_sqlite_session
    owner = _user(db, "memory-sync-bad-range-owner")

    inside = _photo(db, owner.id, datetime(2026, 8, 3, 9, 0), 1)
    db.commit()

    row = _memory(db, owner.id, [inside])

    with pytest.raises(HTTPException) as exc:
        memory_service.update(db, row, owner.id, MemoryUpdate(
            start_time=datetime(2026, 8, 4, 0, 0),
            end_time=datetime(2026, 8, 3, 23, 59, 59),
            sync_photos_by_time=True,
        ))

    assert exc.value.status_code == 400
    assert "不能晚于" in exc.value.detail
    db.rollback()

    fresh = memory_service.get_detail(db, row.id, owner.id)
    assert fresh.start_time == datetime(2026, 8, 3, 9, 0)
    assert fresh.end_time == datetime(2026, 8, 3, 9, 0)


def test_sync_ignores_photos_without_photo_time(face_sqlite_session):
    """没有拍摄时间的照片不参与区间同步，并从既有关联中移除。"""
    db = face_sqlite_session
    owner = _user(db, "memory-sync-undated-photo-owner")

    undated = _photo(db, owner.id, None, 1)
    inside = _photo(db, owner.id, datetime(2026, 8, 5, 10, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [undated, inside])
    assert {link.photo_id for link in row.photo_links} == {undated.id, inside.id}

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 8, 5, 0, 0),
        end_time=datetime(2026, 8, 5, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    assert [link.photo_id for link in row.photo_links] == [inside.id]
    assert row.cover_photo_id == inside.id
