"""Nightly watch 2026-12-26 · app/service/memory.py::_visible_memory 隐私保险库分支盲区。

既有 test_nightly_memory_privacy_visibility_20261201.py 只覆盖了「隐藏照片（is_hidden）」
与「隐藏人物」两种非公开证据，没有覆盖「照片位于隐私保险库（vault_id 非空）」这一分支：
owner 视角的可见性判定把保险库照片与隐藏照片同等视为非公开证据，引用它们的记忆
必须同时从列表、计数与详情中消失；该判定与记忆状态无关。
"""

import pytest
from fastapi import HTTPException

from app.db.models.memory import Memory, MemoryOrigin, MemoryPhoto, MemoryStatus
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User
from app.service import memory


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _owner(db, name):
    owner = User(username=name, hashed_password="x")
    db.add(owner)
    db.flush()
    return owner


def _photo(db, owner_id, name, *, vault_id=None):
    photo = Photo(owner_id=owner_id, filename=name, file_path=f"/test/{name}",
                  file_type=FileType.image, vault_id=vault_id)
    db.add(photo)
    db.flush()
    return photo


def _memory(db, owner_id, title, *, status=MemoryStatus.CANDIDATE):
    row = Memory(owner_id=owner_id, title=title, status=status, origin=MemoryOrigin.MANUAL)
    db.add(row)
    db.flush()
    return row


def test_memories_backed_by_vault_photos_are_hidden_from_lists_counts_and_detail(face_sqlite_session):
    db = face_sqlite_session
    owner = _owner(db, "memory-vault-owner")

    vault = PrivacyVault(owner_id=owner.id)
    db.add(vault)
    db.flush()

    vault_photo = _photo(db, owner.id, "vault.jpg", vault_id=vault.id)
    plain_photo = _photo(db, owner.id, "plain.jpg")

    private = _memory(db, owner.id, "private vault evidence")
    db.add(MemoryPhoto(memory_id=private.id, photo_id=vault_photo.id))
    private_cover = _memory(db, owner.id, "private vault cover")
    private_cover.cover_photo_id = vault_photo.id
    visible = _memory(db, owner.id, "visible")
    db.add(MemoryPhoto(memory_id=visible.id, photo_id=plain_photo.id))
    db.commit()

    items, total = memory.list_items(db, owner.id, MemoryStatus.CANDIDATE)
    assert total == 1
    assert [item["title"] for item in items] == ["visible"]
    assert memory.count_owned(db, owner.id) == {"candidate": 1, "confirmed": 0, "ignored": 0}

    for hidden_row in (private, private_cover):
        with pytest.raises(HTTPException) as error:
            memory.get_detail(db, hidden_row.id, owner.id)
        assert error.value.status_code == 404
    assert memory.get_detail(db, visible.id, owner.id).id == visible.id


def test_vault_visibility_rule_applies_to_confirmed_and_ignored_memories_alike(face_sqlite_session):
    db = face_sqlite_session
    owner = _owner(db, "memory-vault-status-owner")

    vault = PrivacyVault(owner_id=owner.id)
    db.add(vault)
    db.flush()

    vault_photo = _photo(db, owner.id, "vault.jpg", vault_id=vault.id)
    plain_photo = _photo(db, owner.id, "plain.jpg")

    confirmed = _memory(db, owner.id, "confirmed vault", status=MemoryStatus.CONFIRMED)
    db.add(MemoryPhoto(memory_id=confirmed.id, photo_id=vault_photo.id))
    ignored = _memory(db, owner.id, "ignored vault", status=MemoryStatus.IGNORED)
    db.add(MemoryPhoto(memory_id=ignored.id, photo_id=vault_photo.id))
    shown = _memory(db, owner.id, "shown confirmed", status=MemoryStatus.CONFIRMED)
    db.add(MemoryPhoto(memory_id=shown.id, photo_id=plain_photo.id))
    db.commit()

    items, total = memory.list_items(db, owner.id, MemoryStatus.CONFIRMED)
    assert total == 1
    assert [item["title"] for item in items] == ["shown confirmed"]

    items, total = memory.list_items(db, owner.id, MemoryStatus.IGNORED)
    assert total == 0
    assert items == []

    assert memory.count_owned(db, owner.id) == {"candidate": 0, "confirmed": 1, "ignored": 0}
