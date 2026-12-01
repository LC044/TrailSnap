"""REQ-257: memories that expose hidden photos or hidden people stay out of the list."""

from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.models.face import FaceIdentity
from app.db.models.memory import Memory, MemoryOrigin, MemoryPerson, MemoryPhoto, MemoryStatus
from app.db.models.photo import FileType, Photo
from app.db.models.user import User
from app.service import memory


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


def _photo(db, owner_id, name, *, hidden=False):
    photo = Photo(owner_id=owner_id, filename=name, file_path=f"/test/{name}",
                  file_type=FileType.image, is_hidden=hidden)
    db.add(photo)
    db.flush()
    return photo


def _memory(db, owner_id, title, *, status=MemoryStatus.CANDIDATE):
    row = Memory(owner_id=owner_id, title=title, status=status, origin=MemoryOrigin.MANUAL)
    db.add(row)
    db.flush()
    return row


def test_memories_with_hidden_photos_are_hidden_from_lists_and_counts(face_sqlite_session):
    db = face_sqlite_session
    owner = User(username="memory-privacy-owner", hashed_password="x")
    db.add(owner)
    db.flush()

    hidden_photo = _photo(db, owner.id, "hidden.jpg", hidden=True)
    public_photo = _photo(db, owner.id, "public.jpg")

    private = _memory(db, owner.id, "private evidence")
    db.add(MemoryPhoto(memory_id=private.id, photo_id=hidden_photo.id))
    private_cover = _memory(db, owner.id, "private cover")
    private_cover.cover_photo_id = hidden_photo.id
    visible = _memory(db, owner.id, "visible")
    db.add(MemoryPhoto(memory_id=visible.id, photo_id=public_photo.id))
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


def test_memories_with_hidden_people_are_hidden_from_lists_and_counts(face_sqlite_session):
    db = face_sqlite_session
    owner = User(username="memory-people-owner", hashed_password="x")
    db.add(owner)
    db.flush()

    hidden_identity = FaceIdentity(owner_id=owner.id, identity_name="隐藏人物", is_hidden=True)
    shown_identity = FaceIdentity(owner_id=owner.id, identity_name="可见人物", is_hidden=False)
    db.add_all([hidden_identity, shown_identity])
    db.flush()

    private = _memory(db, owner.id, "private person")
    db.add(MemoryPerson(memory_id=private.id, face_identity_id=hidden_identity.id))
    visible = _memory(db, owner.id, "visible person")
    db.add(MemoryPerson(memory_id=visible.id, face_identity_id=shown_identity.id))
    db.commit()

    items, total = memory.list_items(db, owner.id, MemoryStatus.CANDIDATE)
    assert total == 1
    assert [item["title"] for item in items] == ["visible person"]
    assert memory.count_owned(db, owner.id) == {"candidate": 1, "confirmed": 0, "ignored": 0}

    with pytest.raises(HTTPException) as error:
        memory.get_detail(db, private.id, owner.id)
    assert error.value.status_code == 404
