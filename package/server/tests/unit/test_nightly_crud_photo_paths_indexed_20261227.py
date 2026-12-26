"""2026-12-27 nightly coverage for the indexed ``StorageRoot`` count helpers.

``app/crud/photo_paths.py`` answers folder questions from the indexed
``ix_photos_storage_reference`` columns instead of scanning absolute paths.
The helpers that build those predicates were never referenced by the test
suite, so this module asserts their observable behaviour:

* ``user_has_legacy_null_root_photos`` decides whether the legacy absolute
  path fallback has to be merged into the indexed answer.
* ``relative_prefix_clause`` builds the prefix predicate (SQLite range-seek
  form) used by every indexed folder filter.
* ``count_root_photos_indexed`` and ``bucket_folder_children_indexed`` count
  photos below a root, mixing indexed rows with legacy rows.
"""

from __future__ import annotations

import pytest
from uuid import uuid4

from app.crud.photo_paths import (
    bucket_folder_children_indexed,
    count_root_photos_indexed,
    relative_prefix_clause,
    user_has_legacy_null_root_photos,
)

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture()
def storage_db(tmp_path):
    """Real SQLite session: the helpers query photos and storage roots."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import app.db.models  # noqa: F401
    from app.db.base import Base

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'photos.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _add_root(db, owner_id, location, name="外部图库"):
    from app.db.models.storage_root import StorageRoot

    root = StorageRoot(
        id=uuid4(),
        owner_id=owner_id,
        name=name,
        kind="external",
        location=str(location),
    )
    db.add(root)
    db.commit()
    return root


def _add_photo(db, owner_id, *, rel_path=None, root=None, file_path=None, is_deleted=False):
    """Create a photo, either indexed below a storage root or legacy."""
    from app.db.models.photo import FileType, Photo

    photo = Photo(
        id=uuid4(),
        owner_id=owner_id,
        filename=(rel_path or file_path or "legacy.jpg").rsplit("/", 1)[-1],
        file_type=FileType.image,
        file_path=file_path or "",
        is_deleted=is_deleted,
    )
    if root is not None:
        photo.storage_root_id = root.id
        photo.storage_relative_path = rel_path
    db.add(photo)
    db.commit()
    return photo


def _seed_indexed_and_legacy(db, owner_id, root, root_dir):
    """Seed four indexed photos plus one legacy absolute-path photo."""
    _add_photo(db, owner_id, rel_path="top.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/top.jpg")
    _add_photo(db, owner_id, rel_path="2026/a.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2026/a.jpg")
    _add_photo(db, owner_id, rel_path="2026/june/b.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2026/june/b.jpg")
    _add_photo(db, owner_id, rel_path="2025/c.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2025/c.jpg")
    _add_photo(db, owner_id, file_path=f"{root_dir.as_posix()}/legacy/old.jpg")
    db.expire_all()


def test_user_has_legacy_null_root_photos_detects_the_legacy_fallback(storage_db, tmp_path):
    """Only non-deleted rows without a storage root force the legacy fallback."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)

    _add_photo(storage_db, owner_id, rel_path="a.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/a.jpg")
    assert user_has_legacy_null_root_photos(storage_db, owner_id) is False

    legacy_owner = uuid4()
    _add_photo(storage_db, legacy_owner, file_path=f"{root_dir.as_posix()}/legacy.jpg")
    assert user_has_legacy_null_root_photos(storage_db, legacy_owner) is True

    # A soft-deleted legacy row must not resurrect the legacy fallback.
    deleted_owner = uuid4()
    _add_photo(storage_db, deleted_owner, file_path=f"{root_dir.as_posix()}/legacy.jpg",
               is_deleted=True)
    assert user_has_legacy_null_root_photos(storage_db, deleted_owner) is False

    # Invalid arguments fail safe: the caller must still merge legacy rows.
    assert user_has_legacy_null_root_photos(object(), owner_id) is True
    assert user_has_legacy_null_root_photos(storage_db, None) is True


def test_relative_prefix_clause_scopes_direct_and_nested_folders(storage_db, tmp_path):
    """The prefix predicate matches the folder and, with ``direct``, only its files."""
    from app.db.models.photo import Photo

    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _seed_indexed_and_legacy(storage_db, owner_id, root, root_dir)

    nested = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        Photo.storage_root_id == root.id,
        relative_prefix_clause(storage_db, "2026"),
    ).all()
    assert sorted(photo.storage_relative_path for photo in nested) == [
        "2026/a.jpg",
        "2026/june/b.jpg",
    ]

    direct = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        Photo.storage_root_id == root.id,
        relative_prefix_clause(storage_db, "2026", direct=True),
    ).all()
    assert [photo.storage_relative_path for photo in direct] == ["2026/a.jpg"]

    # An empty folder without ``direct`` cannot narrow anything.
    assert relative_prefix_clause(storage_db, "") is None
    assert relative_prefix_clause(storage_db, "/") is None

    top_level = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        Photo.storage_root_id == root.id,
        relative_prefix_clause(storage_db, "", direct=True),
    ).all()
    assert [photo.storage_relative_path for photo in top_level] == ["top.jpg"]


def test_count_root_photos_indexed_merges_legacy_rows(storage_db, tmp_path):
    """The indexed count adds the legacy rows that still live under the root."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _seed_indexed_and_legacy(storage_db, owner_id, root, root_dir)

    # Four indexed rows plus one legacy row below the root directory.
    assert count_root_photos_indexed(storage_db, owner_id, str(root_dir)) == 5

    # A sub folder only counts the indexed rows below it.
    assert count_root_photos_indexed(storage_db, owner_id, str(root_dir / "2026")) == 2

    # Directories outside every registered root have no indexed answer.
    assert count_root_photos_indexed(storage_db, owner_id, str(tmp_path / "other")) is None


def test_bucket_folder_children_indexed_groups_by_first_level_folder(storage_db, tmp_path):
    """Children are bucketed by their first path segment below the folder."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _seed_indexed_and_legacy(storage_db, owner_id, root, root_dir)

    own_count, child_counts = bucket_folder_children_indexed(
        storage_db, owner_id, str(root_dir), ""
    )
    # "top.jpg" sits directly in the root, the others are bucketed by segment.
    assert own_count == 1
    assert child_counts == {"2026": 2, "2025": 1, "legacy": 1}

    own_count, child_counts = bucket_folder_children_indexed(
        storage_db, owner_id, str(root_dir), "2026"
    )
    # Only "2026/a.jpg" is a direct child, "2026/june/b.jpg" is one level deeper.
    assert own_count == 1
    assert child_counts == {"june": 1}

    assert bucket_folder_children_indexed(
        storage_db, owner_id, str(tmp_path / "other"), ""
    ) is None
