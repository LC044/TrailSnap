"""2026-12-24 nightly coverage for ``find_matching_storage_root``.

``app/crud/photo_paths.py`` resolves an absolute scan directory back to the
owned ``StorageRoot`` plus the relative prefix below it.  The helper is used
by the indexed folder filters, so the matching rules (exact root, sub folder,
most specific root, foreign owner) are asserted here.
"""

from __future__ import annotations

import pytest
from uuid import uuid4

from app.crud.photo_paths import find_matching_storage_root

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture()
def storage_db(tmp_path):
    """Real SQLite session: the helper queries the storage_roots table."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import app.db.models  # noqa: F401
    from app.db.base import Base

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'roots.sqlite').as_posix()}",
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


def test_find_matching_storage_root_matches_the_root_itself(storage_db, tmp_path):
    """An absolute directory equal to the registered root maps to an empty prefix."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    root = _add_root(storage_db, owner_id, root_dir)

    matched = find_matching_storage_root(storage_db, owner_id, str(root_dir))

    assert matched is not None
    assert matched[0].id == root.id
    assert matched[1] == ""


def test_find_matching_storage_root_returns_the_relative_sub_folder(storage_db, tmp_path):
    """A directory below the root maps to the relative prefix below that root."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    (root_dir / "2026" / "june").mkdir(parents=True)
    root = _add_root(storage_db, owner_id, root_dir)

    matched = find_matching_storage_root(storage_db, owner_id, str(root_dir / "2026" / "june"))

    assert matched is not None
    assert matched[0].id == root.id
    assert matched[1] == "2026/june"


def test_find_matching_storage_root_prefers_the_most_specific_root(storage_db, tmp_path):
    """Nested roots must resolve to the longest matching one."""
    owner_id = uuid4()
    outer = (tmp_path / "photos").resolve()
    inner = (outer / "2026").resolve()
    inner.mkdir(parents=True)
    _add_root(storage_db, owner_id, outer)
    inner_root = _add_root(storage_db, owner_id, inner)

    matched = find_matching_storage_root(storage_db, owner_id, str(inner / "june"))

    assert matched is not None
    assert matched[0].id == inner_root.id
    assert matched[1] == "june"


def test_find_matching_storage_root_ignores_roots_of_other_owners(storage_db, tmp_path):
    """Roots registered by another user must never be matched."""
    owner_id = uuid4()
    other_owner = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    _add_root(storage_db, other_owner, root_dir)

    assert find_matching_storage_root(storage_db, owner_id, str(root_dir)) is None


def test_find_matching_storage_root_returns_none_for_unrelated_directories(storage_db, tmp_path):
    """A directory outside every registered root has no match."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    _add_root(storage_db, owner_id, root_dir)

    unrelated = (tmp_path / "other").resolve()
    unrelated.mkdir()

    assert find_matching_storage_root(storage_db, owner_id, str(unrelated)) is None


def test_find_matching_storage_root_guards_invalid_arguments(storage_db, tmp_path):
    """A missing session, owner or directory must not raise."""
    owner_id = uuid4()
    root_dir = (tmp_path / "photos").resolve()
    root_dir.mkdir()
    _add_root(storage_db, owner_id, root_dir)

    assert find_matching_storage_root(object(), owner_id, str(root_dir)) is None
    assert find_matching_storage_root(storage_db, None, str(root_dir)) is None
    assert find_matching_storage_root(storage_db, owner_id, "") is None
