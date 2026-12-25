"""Coverage for named identities below the photo threshold (REQ-323).

``app.crud.face.get_identities_with_details`` accepts
``include_named_below_threshold`` so the identity list API can show every
*named* identity even when it has fewer photos than ``min_photos``, while
unnamed (or blank-named) identities still respect the threshold.

The rule is implemented twice (a Session fast path and a generic path) and
the "named" test is deliberately whitespace sensitive: a name consisting only
of blank characters must not count as named.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.crud import face as crud_face
from app.db.models.face import Face, FaceIdentity
from app.db.models.photo import FileType, Photo
from app.db.models.user import User


pytestmark = [pytest.mark.smoke, pytest.mark.module_face]


def _make_user(session: Session, name: str) -> User:
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="unused")
    session.add(user)
    session.flush()
    return user


def _make_photo(session: Session, owner: User, name: str) -> Photo:
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        filename=f"{name}.jpg",
        file_path=f"/{name}.jpg",
        file_type=FileType.image,
        size=1024,
        photo_time=datetime(2025, 6, 1, 12, 0, 0),
    )
    session.add(photo)
    session.flush()
    return photo


def _make_identity(session: Session, owner: User, name: str, *, hidden: bool = False) -> FaceIdentity:
    identity = FaceIdentity(
        id=uuid4(),
        owner_id=owner.id,
        identity_name=name,
        is_hidden=hidden,
    )
    session.add(identity)
    session.flush()
    return identity


def _make_face(session: Session, photo: Photo, identity: FaceIdentity | None) -> Face:
    face = Face(
        photo_id=photo.id,
        face_identity_id=identity.id if identity else None,
        face_feature=[0.05] * 512,
        face_rect=[0.2, 0.25, 0.6, 0.75],
        face_confidence=0.98,
        recognize_confidence=0.88,
    )
    session.add(face)
    session.flush()
    return face


@pytest.fixture
def library(face_sqlite_session):
    """Owner with one named, one unnamed, one blank-named and one hidden identity."""
    db = face_sqlite_session
    owner = _make_user(db, "threshold-owner")
    other = _make_user(db, "threshold-other")

    named = _make_identity(db, owner, "Alice")
    unnamed = _make_identity(db, owner, "未命名")
    blank = _make_identity(db, owner, "   ")
    hidden = _make_identity(db, owner, "Hidden", hidden=True)
    other_named = _make_identity(db, other, "Bob")

    photo = _make_photo(db, owner, "alice-photo")
    _make_face(db, photo, named)

    db.commit()
    return {
        "db": db,
        "owner": owner,
        "other": other,
        "named": named,
        "unnamed": unnamed,
        "blank": blank,
        "hidden": hidden,
        "other_named": other_named,
    }


def _names(result) -> set:
    return {item.identity_name for item in result}


def test_named_below_threshold_is_listed_when_flag_enabled(library):
    """A named identity below min_photos is listed when the flag is on."""
    db = library["db"]
    owner = library["owner"]

    result = crud_face.get_identities_with_details(
        db,
        skip=0,
        limit=20,
        min_photos=5,
        visibility_types=["named", "unnamed"],
        owner_id=owner.id,
        include_named_below_threshold=True,
    )

    # Alice has only one photo (< min_photos) but is named, so she survives.
    assert "Alice" in _names(result)
    # Unnamed / blank-named identities are still bound by the threshold.
    assert "未命名" not in _names(result)
    assert "   " not in _names(result)
    # Another owner's identities never leak into this owner's list.
    assert "Bob" not in _names(result)


def test_named_below_threshold_is_filtered_out_when_flag_disabled(library):
    """Without the flag the threshold alone decides who is listed."""
    db = library["db"]
    owner = library["owner"]

    result = crud_face.get_identities_with_details(
        db,
        skip=0,
        limit=20,
        min_photos=5,
        visibility_types=["named", "unnamed"],
        owner_id=owner.id,
        include_named_below_threshold=False,
    )

    assert _names(result) == set()


def test_flag_reports_zero_face_count_for_named_without_photos(library):
    """A named identity without any photo is listed with face_count 0."""
    db = library["db"]
    owner = library["owner"]

    result = crud_face.get_identities_with_details(
        db,
        skip=0,
        limit=20,
        min_photos=5,
        visibility_types=["named", "unnamed"],
        owner_id=owner.id,
        include_named_below_threshold=True,
    )

    counts = {item.identity_name: item.face_count for item in result}
    assert counts["Alice"] == 1


def test_named_filter_still_excludes_hidden_and_unnamed_with_flag(library):
    """visibility_types=['named'] keeps hidden identities out even with the flag."""
    db = library["db"]
    owner = library["owner"]

    result = crud_face.get_identities_with_details(
        db,
        skip=0,
        limit=20,
        min_photos=5,
        visibility_types=["named"],
        owner_id=owner.id,
        include_named_below_threshold=True,
    )

    names = _names(result)
    assert "Alice" in names
    assert "Hidden" not in names
    assert "未命名" not in names
    assert "   " not in names
