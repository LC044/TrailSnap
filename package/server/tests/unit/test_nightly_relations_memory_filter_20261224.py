"""Unit tests for relations memory-scoped CTEs (nightly 2026-12-24).

Covers app/service/relations.py:
- _build_places(memory_filter=...) restricting the place CTE to the selected memories
- _build_mm(memory_filter=...) restricting every member kind to the selected memories
- _build_mm(allowed_types={"memory"}) skipping the photo-member part entirely
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.db.models.face import Face, FaceIdentity
from app.db.models.memory import Memory, MemoryPerson, MemoryPhoto, MemoryPlace, MemoryStatus
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User
from app.service.relations import Relations


pytestmark = [pytest.mark.smoke, pytest.mark.module_face]


def _make_user(session, name: str) -> User:
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="unused")
    session.add(user)
    session.flush()
    return user


def _make_photo(session, owner: User, name: str, *, country="United States", city="New York") -> Photo:
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        filename=f"{name}.jpg",
        file_path=f"/{name}.jpg",
        file_type=FileType.image,
        size=1024,
        is_hidden=False,
        is_deleted=False,
    )
    session.add(photo)
    session.flush()
    session.add(
        PhotoMetadata(photo_id=photo.id, country=country, province="New York", city=city)
    )
    session.flush()
    return photo


def _make_identity(session, owner: User, name: str) -> FaceIdentity:
    identity = FaceIdentity(
        id=uuid4(),
        owner_id=owner.id,
        identity_name=name,
        description="desc",
        tags=[],
    )
    session.add(identity)
    session.flush()
    return identity


def _make_face(session, photo: Photo, identity: FaceIdentity) -> Face:
    face = Face(
        photo_id=photo.id,
        face_identity_id=identity.id,
        face_feature=[0.05] * 512,
        face_rect=[0.2, 0.25, 0.6, 0.75],
        face_confidence=0.98,
        recognize_confidence=0.88,
        is_deleted=False,
    )
    session.add(face)
    session.flush()
    return face


def _make_memory(session, owner: User, title: str) -> Memory:
    memory = Memory(
        id=uuid4(),
        owner_id=owner.id,
        title=title,
        status=MemoryStatus.CONFIRMED,
    )
    session.add(memory)
    session.flush()
    return memory


def _link_place(session, memory: Memory, name: str) -> MemoryPlace:
    place = MemoryPlace(
        memory_id=memory.id,
        name=name,
        level="city",
        source="user",
        confidence=0.9,
        is_confirmed=True,
    )
    session.add(place)
    session.flush()
    return place


def test_build_places_memory_filter_keeps_only_selected_memories(face_sqlite_session):
    """_build_places(memory_filter=...) drops place rows of other memories."""
    db = face_sqlite_session
    owner = _make_user(db, "places-filter-owner")
    memory_a = _make_memory(db, owner, "memory-a")
    memory_b = _make_memory(db, owner, "memory-b")
    place_a = _link_place(db, memory_a, "City A")
    place_b = _link_place(db, memory_b, "City B")
    db.commit()

    relations = Relations(db, owner.id)
    filtered = relations._build_places(memory_filter=Memory.id.in_([memory_b.id]))
    rows = db.execute(filtered.select()).all()
    assert [row.link_id for row in rows] == [place_b.id]
    assert rows[0].memory_id == memory_b.id
    assert place_a.id not in {row.link_id for row in rows}

    # The unfiltered CTE still exposes both places.
    unfiltered = relations._build_places(cte_prefix="allplaces")
    assert {row.link_id for row in db.execute(unfiltered.select()).all()} == {place_a.id, place_b.id}


def test_build_mm_memory_filter_limits_every_member_kind(face_sqlite_session):
    """_build_mm(memory_filter=...) only reports members of the selected memory."""
    db = face_sqlite_session
    owner = _make_user(db, "mm-filter-owner")
    memory_a = _make_memory(db, owner, "memory-a")
    memory_b = _make_memory(db, owner, "memory-b")

    photo_a = _make_photo(db, owner, "photo-a")
    photo_b = _make_photo(db, owner, "photo-b")
    identity = _make_identity(db, owner, "Bob")
    _make_face(db, photo_b, identity)
    db.add(MemoryPhoto(photo_id=photo_a.id, memory_id=memory_a.id))
    db.add(MemoryPhoto(photo_id=photo_b.id, memory_id=memory_b.id))
    db.add(MemoryPerson(memory_id=memory_b.id, face_identity_id=identity.id, source="user"))
    _link_place(db, memory_a, "City A")
    _link_place(db, memory_b, "City B")
    db.commit()

    relations = Relations(db, owner.id)
    filtered = relations._build_mm(memory_filter=Memory.id.in_([memory_b.id]))
    rows = db.execute(filtered.select()).all()
    assert rows, "the filtered membership CTE must not be empty"
    assert {row.memory_id for row in rows} == {memory_b.id}
    kinds = {row.kind for row in rows}
    assert kinds == {"memory", "photo", "person", "place"}
    assert all(row.memory_id != memory_a.id for row in rows)

    # Without the filter both memories contribute members.
    unfiltered = relations._build_mm(cte_prefix="allmembers")
    assert {row.memory_id for row in db.execute(unfiltered.select()).all()} == {memory_a.id, memory_b.id}


def test_build_mm_allowed_types_memory_only_skips_photo_members(face_sqlite_session):
    """allowed_types={"memory"} keeps the memory part but drops photo-derived members."""
    db = face_sqlite_session
    owner = _make_user(db, "mm-types-owner")
    memory = _make_memory(db, owner, "memory-only")
    photo = _make_photo(db, owner, "photo-only")
    identity = _make_identity(db, owner, "Carol")
    _make_face(db, photo, identity)
    db.add(MemoryPhoto(photo_id=photo.id, memory_id=memory.id))
    db.add(MemoryPerson(memory_id=memory.id, face_identity_id=identity.id, source="user"))
    _link_place(db, memory, "City C")
    db.commit()

    relations = Relations(db, owner.id)
    memory_only = relations._build_mm(allowed_types={"memory"}, cte_prefix="memonly")
    rows = db.execute(memory_only.select()).all()
    assert {row.kind for row in rows} == {"memory"}
    assert {row.memory_id for row in rows} == {memory.id}
