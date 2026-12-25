from datetime import datetime
from uuid import uuid4

import pytest

from app.db.models.memory import MemoryStatus
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User
from app.schemas.memory import MemoryCreate, MemoryUpdate
from app.service import memory as memory_service


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name):
    user = User(id=uuid4(), username=name, hashed_password="x")
    db.add(user)
    db.commit()
    return user


def _photo(db, owner_id, captured_at, index, *, image_type=None):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, filename=f"nightly-memory-{index}.jpg",
        file_path=f"/photos/nightly-memory-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False, image_type=image_type,
    )
    db.add(photo)
    db.flush()
    db.add(PhotoMetadata(photo_id=photo.id, city="杭州", province="浙江省"))
    return photo


def _memory(db, owner_id, photos, cover=None):
    return memory_service.create(db, owner_id, MemoryCreate(
        title="五月记忆", photo_ids=[photo.id for photo in photos],
        cover_photo_id=cover.id if cover is not None else None,
    ))


def test_sync_by_time_requires_a_date_range(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "nightly-memory-no-range")
    photo = _photo(db, owner.id, datetime(2026, 5, 1, 9, 0), 1)
    db.commit()

    row = _memory(db, owner.id, [photo])
    row.start_time = None
    row.end_time = None
    db.commit()

    with pytest.raises(Exception) as exc_info:
        memory_service.update(db, row, owner.id, MemoryUpdate(sync_photos_by_time=True))
    assert getattr(exc_info.value, "status_code", None) == 400
    assert "开始和结束日期" in str(getattr(exc_info.value, "detail", ""))


def test_sync_by_time_falls_back_to_screenshots_when_range_has_no_regular_photo(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "nightly-memory-screenshot-only")
    outside = _photo(db, owner.id, datetime(2026, 5, 1, 9, 0), 1)
    shot = _photo(db, owner.id, datetime(2026, 5, 2, 10, 0), 2, image_type=ImageType.SCREENSHOT)
    db.commit()

    row = _memory(db, owner.id, [outside], cover=outside)
    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 5, 2, 0, 0),
        end_time=datetime(2026, 5, 2, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    synced = sorted(row.photo_links, key=lambda link: link.sort_order)
    assert [link.photo_id for link in synced] == [shot.id]
    assert row.cover_photo_id == shot.id


def test_sync_by_time_keeps_existing_link_confirmed_and_marks_new_links_unconfirmed(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "nightly-memory-candidate")
    kept = _photo(db, owner.id, datetime(2026, 5, 1, 9, 0), 1)
    added = _photo(db, owner.id, datetime(2026, 5, 1, 20, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [kept], cover=kept)
    row.status = MemoryStatus.CANDIDATE
    db.commit()

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 5, 1, 0, 0),
        end_time=datetime(2026, 5, 1, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    synced = sorted(row.photo_links, key=lambda link: link.sort_order)
    assert [link.photo_id for link in synced] == [kept.id, added.id]
    assert [link.sort_order for link in synced] == [0, 1]
    # 既有链接保留原有确认状态，新加入的链接跟随记忆当前状态（未确认）
    assert synced[0].is_confirmed is True
    assert synced[1].is_confirmed is False


def test_update_rejects_cover_outside_synced_links(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "nightly-memory-cover-reject")
    in_range = _photo(db, owner.id, datetime(2026, 5, 2, 9, 0), 1)
    out_of_range = _photo(db, owner.id, datetime(2026, 6, 1, 9, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [in_range], cover=in_range)
    with pytest.raises(Exception) as exc_info:
        memory_service.update(db, row, owner.id, MemoryUpdate(
            start_time=datetime(2026, 5, 2, 0, 0),
            end_time=datetime(2026, 5, 2, 23, 59, 59),
            sync_photos_by_time=True,
            cover_photo_id=out_of_range.id,
        ))
    assert getattr(exc_info.value, "status_code", None) == 400
    assert "封面必须属于记忆照片" in str(getattr(exc_info.value, "detail", ""))


def test_update_accepts_cover_inside_synced_links(face_sqlite_session):
    db = face_sqlite_session
    owner = _user(db, "nightly-memory-cover-accept")
    first = _photo(db, owner.id, datetime(2026, 5, 2, 9, 0), 1)
    second = _photo(db, owner.id, datetime(2026, 5, 2, 18, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [first], cover=first)
    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 5, 2, 0, 0),
        end_time=datetime(2026, 5, 2, 23, 59, 59),
        sync_photos_by_time=True,
    ))
    # 同步后旧封面仍落在新的关联集合内，保持用户封面不变
    assert row.cover_photo_id == first.id
    assert row.cover_source == "user"

    # 同步完成后，落在关联集合内的照片可作为封面
    row = memory_service.update(db, row, owner.id, MemoryUpdate(cover_photo_id=second.id))
    assert row.cover_photo_id == second.id
    assert row.cover_source == "user"
