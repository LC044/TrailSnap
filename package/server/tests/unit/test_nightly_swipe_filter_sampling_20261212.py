"""Coverage for the REQ-308 swipe-filter sampling rewrite.

``get_batch`` no longer relies on ``ORDER BY RANDOM()`` over the whole photo
table: it picks a random UUIDv4 pivot and walks the covering index, wrapping
around the end of the id space when fewer rows than requested are found.
These cases pin down the new branches (non-positive limit, exhausted pool,
wrap-around ordering, hidden photos) that the existing suite does not touch.
"""

from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.crud import swipe_filter as swipe_filter_crud
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.user import User
from app.schemas.swipe_filter import SwipeFilterDecisionItem


pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]

MAX_UUID = UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def _user(db, username: str) -> User:
    user = User(
        username=username,
        email=f"{username}@example.com",
        hashed_password="test",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _photo(db, owner: User, name: str, is_hidden: bool = False) -> Photo:
    photo = Photo(
        filename=name,
        file_path=f"/{owner.id}/{name}",
        file_type=FileType.image,
        size=1,
        owner_id=owner.id,
        is_deleted=False,
        is_hidden=is_hidden,
    )
    db.add(photo)
    db.commit()
    db.refresh(photo)
    return photo


def test_non_positive_limit_returns_empty_batch_without_touching_pool(db):
    owner = _user(db, "limit-owner")
    _photo(db, owner, "a.jpg")
    _photo(db, owner, "b.jpg")

    batch, stats = swipe_filter_crud.get_batch(db, owner.id, limit=0)
    assert batch == []
    assert stats["remaining"] == 2

    batch, stats = swipe_filter_crud.get_batch(db, owner.id, limit=-5)
    assert batch == []
    assert stats["remaining"] == 2


def test_batch_is_empty_when_every_photo_already_has_a_decision(db):
    owner = _user(db, "exhausted-owner")
    first = _photo(db, owner, "first.jpg")
    second = _photo(db, owner, "second.jpg")

    with patch.object(swipe_filter_crud, "_refresh_albums"):
        assert swipe_filter_crud.save_decisions(
            db,
            owner.id,
            [
                SwipeFilterDecisionItem(photo_id=first.id, decision="keep"),
                SwipeFilterDecisionItem(photo_id=second.id, decision="keep"),
            ],
        ) == 2

    batch, stats = swipe_filter_crud.get_batch(db, owner.id, limit=10)
    assert batch == []
    assert stats["remaining"] == 0
    assert stats["processed"] == 2
    assert stats["total"] == 2


def test_pivot_above_every_id_wraps_around_and_keeps_id_order(db):
    owner = _user(db, "wrap-owner")
    photos = [_photo(db, owner, f"wrap-{index}.jpg") for index in range(3)]
    expected = [photo.id for photo in sorted(photos, key=lambda item: str(item.id))][:2]

    with patch.object(swipe_filter_crud, "uuid4", return_value=MAX_UUID):
        batch, stats = swipe_filter_crud.get_batch(db, owner.id, limit=2)

    assert [photo.id for photo in batch] == expected
    assert stats["remaining"] == 3


def test_limit_larger_than_pool_returns_each_photo_once(db):
    owner = _user(db, "overflow-owner")
    photos = [_photo(db, owner, f"overflow-{index}.jpg") for index in range(3)]
    expected = {photo.id for photo in photos}

    with patch.object(swipe_filter_crud, "uuid4", return_value=MAX_UUID):
        batch, stats = swipe_filter_crud.get_batch(db, owner.id, limit=10)

    assert {photo.id for photo in batch} == expected
    assert len(batch) == 3
    assert stats["remaining"] == 3


def test_hidden_photos_are_excluded_from_pool_and_remaining_count(db):
    owner = _user(db, "hidden-owner")
    visible = _photo(db, owner, "visible.jpg")
    hidden = _photo(db, owner, "hidden.jpg", is_hidden=True)

    batch, stats = swipe_filter_crud.get_batch(db, owner.id, limit=10)
    assert [photo.id for photo in batch] == [visible.id]
    assert hidden.id not in {photo.id for photo in batch}
    assert stats["remaining"] == 1
    assert stats["total"] == 1