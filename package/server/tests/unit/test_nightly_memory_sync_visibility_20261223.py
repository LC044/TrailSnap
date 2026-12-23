from datetime import datetime
from uuid import uuid4

import pytest

from app.db.models.memory import Memory
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User
from app.schemas.memory import MemoryCreate, MemoryUpdate
from app.service import memory as memory_service


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _user(db, name):
    user = User(id=uuid4(), username=name, hashed_password="x")
    db.add(user)
    db.commit()
    return user


def _photo(db, owner_id, captured_at, index, **extra):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, filename=f"visibility-{index}.jpg",
        file_path=f"/photos/visibility-{index}.jpg", file_type=FileType.image,
        photo_time=captured_at, upload_time=captured_at, size=100,
        width=1200, height=800, is_deleted=False, **extra,
    )
    db.add(photo)
    db.flush()
    return photo


def _memory(db, owner_id, photos):
    return memory_service.create(db, owner_id, MemoryCreate(
        title="可见性同步", photo_ids=[photo.id for photo in photos],
        cover_photo_id=photos[0].id,
    ))


def _reload(db, memory):
    db.expire_all()
    return db.get(Memory, memory.id)


def test_sync_skips_hidden_and_vault_photos_inside_range(face_sqlite_session):
    """区间内的隐藏照片和保险库照片都不该被自动关联到记忆。"""
    db = face_sqlite_session
    owner = _user(db, "memory-visibility-owner")

    visible = _photo(db, owner.id, datetime(2026, 11, 2, 9, 0), 1)
    hidden = _photo(db, owner.id, datetime(2026, 11, 2, 10, 0), 2, is_hidden=True)
    vault = PrivacyVault(id=uuid4(), owner_id=owner.id)
    db.add(vault)
    db.flush()
    private = _photo(db, owner.id, datetime(2026, 11, 2, 11, 0), 3, vault_id=vault.id)
    db.commit()

    row = _memory(db, owner.id, [visible])

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 11, 2, 0, 0),
        end_time=datetime(2026, 11, 2, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    linked = {link.photo_id for link in row.photo_links}
    assert linked == {visible.id}
    assert hidden.id not in linked
    assert private.id not in linked


def test_sync_skips_photos_owned_by_other_users(face_sqlite_session):
    """区间内属于其他用户的照片不会被同步进当前用户的记忆。"""
    db = face_sqlite_session
    owner = _user(db, "memory-owner-scope")
    other = _user(db, "memory-other-scope")

    mine = _photo(db, owner.id, datetime(2026, 11, 5, 9, 0), 1)
    theirs = _photo(db, other.id, datetime(2026, 11, 5, 10, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [mine])

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 11, 5, 0, 0),
        end_time=datetime(2026, 11, 5, 23, 59, 59),
        sync_photos_by_time=True,
    ))

    assert [link.photo_id for link in row.photo_links] == [mine.id]
    assert theirs.id not in {link.photo_id for link in row.photo_links}


def test_sync_range_is_start_inclusive_and_next_day_exclusive(face_sqlite_session):
    """区间左端（含当日 0 点）计入，右端次日 0 点排除。"""
    db = face_sqlite_session
    owner = _user(db, "memory-boundary-owner")

    first = _photo(db, owner.id, datetime(2026, 11, 8, 0, 0, 0), 1)
    edge = _photo(db, owner.id, datetime(2026, 11, 9, 0, 0, 0), 2)
    db.commit()

    row = _memory(db, owner.id, [first])

    row = memory_service.update(db, row, owner.id, MemoryUpdate(
        start_time=datetime(2026, 11, 8, 0, 0),
        end_time=datetime(2026, 11, 8, 23, 59, 59),
        sync_photos_by_time=True,
    ))
    row = _reload(db, row)

    assert [link.photo_id for link in row.photo_links] == [first.id]
    assert edge.id not in {link.photo_id for link in row.photo_links}
