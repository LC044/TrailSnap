from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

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
        id=uuid4(), owner_id=owner_id, filename=f"naive-local-{index}.jpg",
        file_path=f"/photos/naive-local-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False,
    )
    db.add(photo)
    db.flush()
    return photo


def test_to_naive_local_normalizes_aware_and_naive_timestamps():
    """带时区的时间戳统一落库为本地朴素时间；朴素值原样返回。"""
    assert memory_service._to_naive_local(None) is None

    naive = datetime(2026, 5, 1, 8, 30)
    assert memory_service._to_naive_local(naive) == naive
    assert memory_service._to_naive_local(naive).tzinfo is None

    # 非 UTC 偏移：保留用户填写的本地墙钟时间，仅去掉 tzinfo
    tz_cn = timezone(timedelta(hours=8))
    shifted = datetime(2026, 5, 1, 8, 30, tzinfo=tz_cn)
    normalized = memory_service._to_naive_local(shifted)
    assert normalized.tzinfo is None
    assert normalized == datetime(2026, 5, 1, 8, 30)

    # UTC 偏移：按本机时区折算为本地墙钟时间后去掉 tzinfo
    utc_value = datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)
    utc_normalized = memory_service._to_naive_local(utc_value)
    assert utc_normalized.tzinfo is None
    assert utc_normalized == utc_value.astimezone().replace(tzinfo=None)


def test_create_normalizes_aware_start_and_end_to_naive_local(face_sqlite_session):
    """创建记忆时带时区的起止时间会被规范为本地朴素时间，不产生日期漂移。"""
    db = face_sqlite_session
    owner = _user(db, "memory-create-tz-owner")
    photo = _photo(db, owner.id, datetime(2026, 5, 1, 9, 0), 1)
    db.commit()

    tz_cn = timezone(timedelta(hours=8))
    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(
            title="带时区的记忆",
            photo_ids=[photo.id],
            start_time=datetime(2026, 5, 1, 0, 0, tzinfo=tz_cn),
            end_time=datetime(2026, 5, 1, 23, 59, 59, tzinfo=tz_cn),
        ),
    )

    assert row.start_time.tzinfo is None
    assert row.end_time.tzinfo is None
    assert row.start_time == datetime(2026, 5, 1, 0, 0)
    assert row.end_time == datetime(2026, 5, 1, 23, 59, 59)


def test_sync_by_time_with_cleared_end_time_uses_start_day_only(face_sqlite_session):
    """清除结束时间后按开始时间同步：只关联开始当天的照片。"""
    db = face_sqlite_session
    owner = _user(db, "memory-single-day-owner")

    day_a = _photo(db, owner.id, datetime(2026, 6, 10, 9, 0), 1)
    day_b = _photo(db, owner.id, datetime(2026, 6, 11, 9, 0), 2)
    db.commit()

    row = memory_service.create(
        db,
        owner.id,
        MemoryCreate(title="跨两天", photo_ids=[day_a.id, day_b.id], cover_photo_id=day_a.id),
    )
    assert row.end_time is not None

    row = memory_service.update(
        db,
        row,
        owner.id,
        MemoryUpdate(
            start_time=datetime(2026, 6, 10, 8, 0),
            end_time=None,
            sync_photos_by_time=True,
        ),
    )

    assert row.end_time is None
    assert [link.photo_id for link in row.photo_links] == [day_a.id]
    assert row.cover_photo_id == day_a.id
