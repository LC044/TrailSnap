from datetime import datetime
from uuid import uuid4

import pytest

from app.db.models.memory import Memory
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
        id=uuid4(), owner_id=owner_id, filename=f"retained-{index}.jpg",
        file_path=f"/photos/retained-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False,
    )
    db.add(photo)
    db.flush()
    return photo


def _memory(db, owner_id, photos, cover=None):
    return memory_service.create(db, owner_id, MemoryCreate(
        title="保留关联的记忆", photo_ids=[photo.id for photo in photos],
        cover_photo_id=cover.id if cover is not None else None,
    ))


def _reload(db, memory):
    db.expire_all()
    return db.get(Memory, memory.id)


def test_sync_drops_link_when_linked_photo_was_deleted(face_sqlite_session):
    """既有关联的照片被删除后同步必须清理该关联，并把封面轮换到剩余照片。"""
    db = face_sqlite_session
    owner = _user(db, "memory-retained-deleted-owner")

    deleted = _photo(db, owner.id, datetime(2026, 7, 1, 9, 0), 1)
    kept = _photo(db, owner.id, datetime(2026, 7, 1, 20, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [deleted], cover=deleted)
    assert row.cover_photo_id == deleted.id

    deleted.is_deleted = True
    db.commit()

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 7, 1, 0, 0),
        end_time=datetime(2026, 7, 1, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    assert [link.photo_id for link in row.photo_links] == [kept.id]
    assert row.cover_photo_id == kept.id
    assert row.cover_source == "system"


def test_sync_rejects_when_every_candidate_photo_was_deleted(face_sqlite_session):
    """区间内照片全部被删除时同步必须 400，而不是留下空的记忆照片列表。"""
    db = face_sqlite_session
    owner = _user(db, "memory-retained-all-deleted-owner")

    photo = _photo(db, owner.id, datetime(2026, 7, 2, 9, 0), 1)
    db.commit()

    row = _memory(db, owner.id, [photo], cover=photo)

    photo.is_deleted = True
    db.commit()

    with pytest.raises(Exception) as exc_info:
        memory_service.update(db, row, owner.id, MemoryUpdate(
            start_time=datetime(2026, 7, 2, 0, 0),
            end_time=datetime(2026, 7, 2, 23, 59, 59),
            sync_photos_by_time=True,
        ))
    assert getattr(exc_info.value, "status_code", None) == 400
    assert "没有可关联的照片" in str(getattr(exc_info.value, "detail", ""))


def test_sync_drops_link_when_photo_time_moved_out_of_range(face_sqlite_session):
    """关联照片的拍摄时间被挪到区间外后同步必须解除该关联。"""
    db = face_sqlite_session
    owner = _user(db, "memory-retained-moved-owner")

    moved = _photo(db, owner.id, datetime(2026, 7, 3, 9, 0), 1)
    inside = _photo(db, owner.id, datetime(2026, 7, 3, 18, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [moved], cover=moved)

    moved.photo_time = datetime(2026, 8, 3, 9, 0)
    db.commit()

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 7, 3, 0, 0),
        end_time=datetime(2026, 7, 3, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    assert [link.photo_id for link in row.photo_links] == [inside.id]
    assert row.cover_photo_id == inside.id
    assert row.cover_source == "system"


def test_sync_keeps_link_and_refreshes_order_when_photo_time_moves_into_range(face_sqlite_session):
    """关联照片的拍摄时间挪进区间后同步必须保留原关联并按时间重排。"""
    db = face_sqlite_session
    owner = _user(db, "memory-retained-moved-in-owner")

    later = _photo(db, owner.id, datetime(2026, 9, 5, 9, 0), 1)
    earlier = _photo(db, owner.id, datetime(2026, 9, 4, 8, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [later], cover=later)

    later.photo_time = datetime(2026, 9, 4, 18, 0)
    db.commit()
    row = _reload(db, row)

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 9, 4, 0, 0),
        end_time=datetime(2026, 9, 4, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    ordered = sorted(row.photo_links, key=lambda link: link.sort_order)
    assert [link.photo_id for link in ordered] == [earlier.id, later.id]
    assert [link.sort_order for link in ordered] == [0, 1]
    # 既有关联被复用（不重复新建），来源仍为用户手动添加
    kept = next(link for link in ordered if link.photo_id == later.id)
    assert kept.source == "user_added"
