"""Unit tests for relations place/region scoping and type-restricted membership (nightly 2026-12-22).

Covers app/service/relations.py:
- _node_photo_ids() for place:region keys (trimmed exact match on country/province/city)
- _resolved_photo_ids() caching of the resolved photo set
- _build_pm(allowed_types=...) restricting the node kinds of the photo-member CTE
- region_conditions() / canonical_key() for administrative-area keys
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.db.models.face import Face, FaceIdentity
from app.db.models.memory import Memory, MemoryPhoto, MemoryStatus
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User
from app.service.relations import Relations, canonical_key, region_key


pytestmark = [pytest.mark.smoke, pytest.mark.module_face]


def _make_user(session, name: str) -> User:
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="unused")
    session.add(user)
    session.flush()
    return user


def _make_photo(session, owner: User, name: str, *, hidden: bool = False, deleted: bool = False) -> Photo:
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        filename=f"{name}.jpg",
        file_path=f"/{name}.jpg",
        file_type=FileType.image,
        size=1024,
        is_hidden=hidden,
        is_deleted=deleted,
    )
    session.add(photo)
    session.flush()
    return photo


def _set_location(session, photo: Photo, *, country, province, city) -> None:
    session.add(
        PhotoMetadata(
            photo_id=photo.id,
            country=country,
            province=province,
            city=city,
        )
    )
    session.flush()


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


def _make_memory(session, owner: User) -> Memory:
    memory = Memory(
        id=uuid4(),
        owner_id=owner.id,
        title="trip",
        status=MemoryStatus.CONFIRMED,
    )
    session.add(memory)
    session.flush()
    return memory


def test_node_photo_ids_place_region_matches_trimmed_city_only(face_sqlite_session):
    """place:region key resolves only photos whose trimmed location path matches exactly."""
    db = face_sqlite_session
    owner = _make_user(db, "relations-owner")
    other = _make_user(db, "relations-other")

    p_ny = _make_photo(db, owner, "ny")
    _set_location(db, p_ny, country="United States", province="New York", city="New York")
    p_ny_padded = _make_photo(db, owner, "ny-padded")
    _set_location(db, p_ny_padded, country=" United States ", province="New York ", city="  New York  ")
    p_la = _make_photo(db, owner, "la")
    _set_location(db, p_la, country="United States", province="California", city="Los Angeles")
    p_other = _make_photo(db, other, "other")
    _set_location(db, p_other, country="United States", province="New York", city="New York")
    db.commit()

    relations = Relations(db, owner.id)
    key = region_key("city", ["United States", "New York", "New York"])
    assert canonical_key(key) == key

    ids = set(db.scalars(relations._node_photo_ids(key)).all())
    assert ids == {p_ny.id, p_ny_padded.id}
    assert p_la.id not in ids
    assert p_other.id not in ids


def test_node_photo_ids_place_region_requires_full_path(face_sqlite_session):
    """A region key must match the whole country/province/city path, not just the city."""
    db = face_sqlite_session
    owner = _make_user(db, "region-path-owner")

    p_wrong_province = _make_photo(db, owner, "wrong-province")
    _set_location(db, p_wrong_province, country="United States", province="California", city="New York")
    p_right = _make_photo(db, owner, "right")
    _set_location(db, p_right, country="United States", province="New York", city="New York")
    db.commit()

    relations = Relations(db, owner.id)
    key = region_key("city", ["United States", "New York", "New York"])
    ids = set(db.scalars(relations._node_photo_ids(key)).all())
    assert ids == {p_right.id}


def test_resolved_photo_ids_reuses_cached_resolution(face_sqlite_session):
    """_resolved_photo_ids caches the resolved photo set per node key."""
    db = face_sqlite_session
    owner = _make_user(db, "cache-owner")
    photo = _make_photo(db, owner, "cached")
    _set_location(db, photo, country="United States", province="New York", city="New York")
    db.commit()

    relations = Relations(db, owner.id)
    key = region_key("city", ["United States", "New York", "New York"])
    first = relations._resolved_photo_ids(key)
    assert first == [photo.id]

    # Removing the row afterwards must not change the cached answer.
    photo.is_deleted = True
    db.commit()
    assert relations._resolved_photo_ids(key) == [photo.id]


def test_build_pm_restricts_node_kinds_by_allowed_types(face_sqlite_session):
    """_build_pm only projects the node kinds allowed by allowed_types."""
    db = face_sqlite_session
    owner = _make_user(db, "pm-owner")

    photo = _make_photo(db, owner, "pm-photo")
    _set_location(db, photo, country="United States", province="New York", city="New York")
    identity = _make_identity(db, owner, "Alice")
    _make_face(db, photo, identity)
    memory = _make_memory(db, owner)
    db.add(MemoryPhoto(photo_id=photo.id, memory_id=memory.id))
    db.commit()

    relations = Relations(db, owner.id)

    photo_only = relations._build_pm(allowed_types={"photo"})
    kinds = {row.kind for row in db.execute(photo_only.select()).all()}
    assert kinds == {"photo"}

    person_only = relations._build_pm(allowed_types={"person"})
    kinds = {row.kind for row in db.execute(person_only.select()).all()}
    assert kinds == {"person"}

    place_only = relations._build_pm(allowed_types={"place"})
    rows = db.execute(place_only.select()).all()
    assert {row.kind for row in rows} == {"place"}
    assert any(row.node.startswith("place:region:city:") for row in rows)

    memory_only = relations._build_pm(allowed_types={"memory"})
    kinds = {row.kind for row in db.execute(memory_only.select()).all()}
    assert kinds == {"memory"}

    everything = relations._build_pm()
    kinds = {row.kind for row in db.execute(everything.select()).all()}
    assert kinds == {"photo", "person", "place", "memory"}
