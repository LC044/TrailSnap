"""SQLite fast-path coverage for identity photo counts (REQ-321, REQ-304).

``app.crud.face._identity_photo_counts`` has two different owner-scoped shapes:

* the SQLite fast path scans a small "excluded photos" complement set
  (``identity_excluded_photos`` CTE) instead of materialising every visible
  photo id, and
* the generic path materialises the visible photo id set.

Both shapes must produce the same counts, and the SQLite fast path must keep
excluding other owners / null owners plus (for ``active_only``) deleted,
hidden and vaulted photos of the owner.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.crud import face as crud_face
from app.db.models.face import Face, FaceIdentity
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User


pytestmark = [pytest.mark.smoke, pytest.mark.module_face]


def _make_user(session: Session, name: str) -> User:
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="unused")
    session.add(user)
    session.flush()
    return user


def _make_photo(
    session: Session,
    owner: User | None,
    name: str,
    *,
    deleted: bool = False,
    hidden: bool = False,
    vault_id=None,
) -> Photo:
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id if owner else None,
        filename=f"{name}.jpg",
        file_path=f"/{name}.jpg",
        file_type=FileType.image,
        size=1024,
        photo_time=datetime(2025, 6, 1, 12, 0, 0),
        is_deleted=deleted,
        is_hidden=hidden,
        vault_id=vault_id,
    )
    session.add(photo)
    session.flush()
    return photo


def _make_identity(session: Session, owner: User, name: str = "未命名") -> FaceIdentity:
    identity = FaceIdentity(id=uuid4(), owner_id=owner.id, identity_name=name)
    session.add(identity)
    session.flush()
    return identity


def _make_face(
    session: Session,
    photo: Photo,
    identity: FaceIdentity | None,
    *,
    deleted: bool = False,
) -> Face:
    face = Face(
        photo_id=photo.id,
        face_identity_id=identity.id if identity else None,
        face_feature=[0.05] * 512,
        face_rect=[0.2, 0.25, 0.6, 0.75],
        face_confidence=0.98,
        recognize_confidence=0.88,
        is_deleted=deleted,
    )
    session.add(face)
    session.flush()
    return face


def _counts(session: Session, **kwargs) -> dict:
    subq = crud_face._identity_photo_counts(session, **kwargs)
    rows = session.query(subq.c.face_identity_id, subq.c.count).all()
    return {row[0]: row[1] for row in rows}


@pytest.fixture
def library(face_sqlite_session):
    """Owner/other photos covering every visibility branch of the fast path."""
    db = face_sqlite_session
    owner = _make_user(db, "count-owner")
    other = _make_user(db, "count-other")
    vault = PrivacyVault(id=uuid4(), owner_id=owner.id, password_hash=None)
    db.add(vault)
    db.flush()

    identity = _make_identity(db, owner, "Alice")

    photos = {
        "visible": _make_photo(db, owner, "visible"),
        "deleted": _make_photo(db, owner, "deleted", deleted=True),
        "hidden": _make_photo(db, owner, "hidden", hidden=True),
        "vault": _make_photo(db, owner, "vault", vault_id=vault.id),
        "other_owner": _make_photo(db, other, "other-owner"),
        "orphan": _make_photo(db, None, "orphan"),
    }
    for photo in photos.values():
        _make_face(db, photo, identity)
    # A soft-deleted face on an otherwise visible photo must not be counted.
    _make_face(db, photos["visible"], identity, deleted=True)
    # A face without identity must never be counted.
    _make_face(db, photos["visible"], None)
    db.commit()
    return {"db": db, "owner": owner, "other": other, "identity": identity, "photos": photos}


def test_sqlite_active_only_counts_only_visible_owner_photos(library):
    """active_only keeps only the owner's visible photos on the SQLite fast path."""
    db = library["db"]
    owner = library["owner"]
    identity = library["identity"]

    counts = _counts(db, owner_id=owner.id, active_only=True)

    assert counts == {identity.id: 1}


def test_sqlite_fast_path_uses_excluded_photos_complement_cte(library):
    """The SQLite fast path plans the complement CTE instead of a full photo-id set."""
    db = library["db"]
    owner = library["owner"]

    subq = crud_face._identity_photo_counts(db, owner_id=owner.id, active_only=True)
    sql = str(subq)

    assert "identity_excluded_photos" in sql


def test_inactive_mode_keeps_owner_hidden_deleted_and_vaulted_photos(library):
    """Without active_only the owner keeps deleted/hidden/vaulted photos, others stay excluded."""
    db = library["db"]
    owner = library["owner"]
    identity = library["identity"]

    counts = _counts(db, owner_id=owner.id, active_only=False)

    # visible + deleted + hidden + vault belong to the owner; other-owner and
    # orphan photos are always excluded by the owner scoping.
    assert counts == {identity.id: 4}


def test_single_photo_scope_respects_visibility(library):
    """photo_id scoping keeps the visible photo and drops deleted/hidden ones."""
    db = library["db"]
    owner = library["owner"]
    identity = library["identity"]
    photos = library["photos"]

    assert _counts(db, owner_id=owner.id, photo_id=photos["visible"].id, active_only=True) == {
        identity.id: 1
    }
    assert _counts(db, owner_id=owner.id, photo_id=photos["deleted"].id, active_only=True) == {}
    assert _counts(db, owner_id=owner.id, photo_id=photos["hidden"].id, active_only=True) == {}
    assert _counts(db, owner_id=owner.id, photo_id=photos["vault"].id, active_only=True) == {}
    # Inactive mode only requires the photo to belong to the owner.
    assert _counts(db, owner_id=owner.id, photo_id=photos["hidden"].id, active_only=False) == {
        identity.id: 1
    }


def test_other_owner_scope_only_sees_its_own_photos(library):
    """Owner scoping is by photo owner, not by the identity owner."""
    db = library["db"]
    other = library["other"]
    identity = library["identity"]

    # The face on the other user's photo is only reachable from that photo's
    # owner; the original owner must not pick it up.
    assert _counts(db, owner_id=other.id, active_only=True) == {identity.id: 1}
