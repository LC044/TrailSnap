"""2026-12-28 nightly coverage for ``build_indexed_folder_filter``.

``app/crud/photo_paths.py`` answers folder questions from the indexed
``ix_photos_storage_reference`` columns, but the predicate builder that the
browse API actually uses was never referenced by the test suite:

* ``build_indexed_folder_filter`` resolves a browse folder to a registered
  ``StorageRoot`` and returns an indexed predicate, merging the legacy
  absolute-path rows when the user still owns photos without a storage root.
* When no root matches (or the input is invalid) it returns ``None`` so the
  caller falls back to the legacy ``LIKE`` scan.
"""

from __future__ import annotations

import pytest
from uuid import uuid4

from app.crud.photo_paths import build_indexed_folder_filter

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture()
def storage_db(tmp_path):
    """Real SQLite session: the helper queries photos and storage roots."""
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


def _key(photo):
    """Stable identity of a row: the indexed path, else the legacy path."""
    return photo.storage_relative_path or photo._file_path


def _seed(db, owner_id, root, root_dir):
    """Two indexed sub folders plus legacy rows inside and outside the folder."""
    _add_photo(db, owner_id, rel_path="2026/a.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2026/a.jpg")
    _add_photo(db, owner_id, rel_path="2026/june/b.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2026/june/b.jpg")
    _add_photo(db, owner_id, rel_path="2025/c.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2025/c.jpg")
    _add_photo(db, owner_id, file_path=f"{root_dir.as_posix()}/2026/legacy.jpg")
    _add_photo(db, owner_id, file_path=f"{root_dir.as_posix()}/other/outside.jpg")
    db.expire_all()


def test_absolute_folder_merges_indexed_and_legacy_rows(storage_db, tmp_path):
    """An absolute folder below a root returns indexed rows plus legacy ones."""
    from app.db.models.photo import Photo

    owner_id = uuid4()
    root_dir = (tmp_path / "library").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _seed(storage_db, owner_id, root, root_dir)

    clause = build_indexed_folder_filter(
        storage_db, owner_id, f"{root_dir.as_posix()}/2026"
    )
    assert clause is not None

    rows = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        Photo.is_deleted == False,
        clause,
    ).all()
    assert sorted(_key(photo) for photo in rows) == sorted([
        "2026/a.jpg",
        "2026/june/b.jpg",
        f"{root_dir.as_posix()}/2026/legacy.jpg",
    ])


def test_direct_folder_only_keeps_files_of_that_folder(storage_db, tmp_path):
    """``folder_direct`` drops nested files on both the indexed and legacy side."""
    from app.db.models.photo import Photo

    owner_id = uuid4()
    root_dir = (tmp_path / "library").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _seed(storage_db, owner_id, root, root_dir)
    _add_photo(storage_db, owner_id, file_path=f"{root_dir.as_posix()}/2026/sub/deep.jpg")
    storage_db.expire_all()

    clause = build_indexed_folder_filter(
        storage_db, owner_id, f"{root_dir.as_posix()}/2026", folder_direct=True
    )
    assert clause is not None

    rows = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        Photo.is_deleted == False,
        clause,
    ).all()
    assert sorted(_key(photo) for photo in rows) == sorted([
        "2026/a.jpg",
        f"{root_dir.as_posix()}/2026/legacy.jpg",
    ])


def test_relative_folder_resolves_the_root_by_its_name(storage_db, tmp_path, monkeypatch):
    """A relative folder is matched against the user's root folder names."""
    from app.db.models.photo import Photo

    owner_id = uuid4()
    root_dir = (tmp_path / "library").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _seed(storage_db, owner_id, root, root_dir)

    monkeypatch.setattr(
        "app.utils.path.get_user_roots", lambda user_id, db: [root_dir.as_posix()]
    )

    clause = build_indexed_folder_filter(storage_db, owner_id, "library/2026")
    assert clause is not None

    rows = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        Photo.is_deleted == False,
        clause,
    ).all()
    assert sorted(_key(photo) for photo in rows) == sorted([
        "2026/a.jpg",
        "2026/june/b.jpg",
        f"{root_dir.as_posix()}/2026/legacy.jpg",
    ])


def test_legacy_branch_is_dropped_when_only_deleted_legacy_rows_remain(storage_db, tmp_path):
    """Without live legacy rows the predicate stays purely indexed."""
    from app.db.models.photo import Photo

    owner_id = uuid4()
    root_dir = (tmp_path / "library").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)
    _add_photo(storage_db, owner_id, rel_path="2026/a.jpg", root=root,
               file_path=f"{root_dir.as_posix()}/2026/a.jpg")
    # Soft-deleted legacy rows must not switch the legacy branch back on.
    _add_photo(storage_db, owner_id, file_path=f"{root_dir.as_posix()}/2026/gone.jpg",
               is_deleted=True)
    storage_db.expire_all()

    clause = build_indexed_folder_filter(
        storage_db, owner_id, f"{root_dir.as_posix()}/2026"
    )
    assert clause is not None

    # The soft-deleted legacy row is filtered by the clause itself, not by the
    # caller, so the query deliberately does not add an ``is_deleted`` filter.
    rows = storage_db.query(Photo).filter(
        Photo.owner_id == owner_id,
        clause,
    ).all()
    assert [_key(photo) for photo in rows] == ["2026/a.jpg"]


def test_unmatched_or_invalid_folders_return_none(storage_db, tmp_path, monkeypatch):
    """``None`` tells the caller to fall back to the legacy path scan."""
    owner_id = uuid4()
    root_dir = (tmp_path / "library").resolve()
    root_dir.mkdir()
    _add_root(storage_db, owner_id, root_dir)

    monkeypatch.setattr(
        "app.utils.path.get_user_roots", lambda user_id, db: [root_dir.as_posix()]
    )

    # An absolute folder outside every registered root.
    assert build_indexed_folder_filter(storage_db, owner_id, str(tmp_path / "nowhere")) is None
    # A relative folder whose first segment matches no root name.
    assert build_indexed_folder_filter(storage_db, owner_id, "unknown/2026") is None
    # Invalid arguments.
    assert build_indexed_folder_filter(storage_db, None, "library") is None
    assert build_indexed_folder_filter(storage_db, owner_id, "   ") is None
    assert build_indexed_folder_filter(object(), owner_id, "library") is None
