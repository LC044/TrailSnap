"""按日期范围同步记忆照片的边界分支。

覆盖 ``app.service.memory._sync_photos_for_date_range`` 的直接调用路径：
- 开始时间晚于结束时间时直接拒绝；
- 日期范围内没有可关联照片时报错；
- 范围内只有截图时回退到包含截图的候选集。
"""

from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.models.memory import Memory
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
        id=uuid4(), owner_id=owner_id, filename=f"date-range-{index}.jpg",
        file_path=f"/photos/date-range-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False, image_type=image_type,
    )
    db.add(photo)
    db.flush()
    return photo


def test_sync_photos_for_date_range_rejects_reversed_window(face_sqlite_session):
    """开始日期晚于结束日期时，日期范围同步直接拒绝。"""
    db = face_sqlite_session
    owner = _user(db, "date-range-reversed-owner")

    memory = Memory(
        owner_id=owner.id,
        title="反向日期范围",
        start_time=datetime(2026, 6, 10, 9, 0),
        end_time=datetime(2026, 6, 9, 9, 0),
    )

    with pytest.raises(HTTPException) as excinfo:
        memory_service._sync_photos_for_date_range(db, memory, owner.id)

    assert excinfo.value.status_code == 400
    assert excinfo.value.detail == "开始时间不能晚于结束时间"


def test_sync_photos_by_time_rejects_window_without_photos(face_sqlite_session):
    """日期范围内没有照片时，按时间同步报错而不是静默清空。"""
    db = face_sqlite_session
    owner = _user(db, "date-range-empty-owner")
    photo = _photo(db, owner.id, datetime(2026, 6, 10, 9, 0), 1)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="空日期范围", photo_ids=[photo.id]),
    )

    with pytest.raises(HTTPException) as excinfo:
        memory_service.update(
            db,
            row,
            owner.id,
            MemoryUpdate(
                start_time=datetime(2026, 7, 1, 0, 0),
                end_time=datetime(2026, 7, 1, 23, 59, 59),
                sync_photos_by_time=True,
            ),
        )

    assert excinfo.value.status_code == 400
    assert excinfo.value.detail == "所选日期范围内没有可关联的照片"


def test_sync_photos_by_time_falls_back_to_screenshots_in_window(face_sqlite_session):
    """范围内只有截图时回退到截图候选，避免范围同步直接失败。"""
    db = face_sqlite_session
    owner = _user(db, "date-range-screenshot-owner")
    outside = _photo(db, owner.id, datetime(2026, 6, 1, 9, 0), 1)
    screenshot = _photo(db, owner.id, datetime(2026, 6, 10, 9, 0), 2, ImageType.SCREENSHOT)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="截图回退", photo_ids=[outside.id]),
    )

    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 6, 10, 0, 0),
            end_time=datetime(2026, 6, 10, 23, 59, 59),
            sync_photos_by_time=True,
        ),
    )

    assert [link.photo_id for link in row.photo_links] == [screenshot.id]
    assert row.cover_photo_id == screenshot.id
