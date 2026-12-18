"""2026-12-18 nightly coverage for ``app/crud/metadata_search.py`` filter groups.

The existing 2026-11-16 nightly test only pinned the always-false branches.
The per-group predicates (location / person / tag / filename / folder) were
still untested, so a regression there could silently widen or narrow the
photo-search results.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import sqlite

from app.crud.metadata_search import apply_metadata_search
from app.db.models.photo import Photo


pytestmark = [pytest.mark.smoke, pytest.mark.module_search]


def _sql(query) -> str:
    return str(query.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))


def test_the_location_group_keeps_every_place_column():
    query = apply_metadata_search(select(Photo), "location", "Hang", cities=["Sydney"])
    sql = _sql(query)
    assert "0 = 1" not in sql
    for column in ("city", "province", "country", "district", "address"):
        assert f"photo_metadata.{column} IN (" in sql
    # Every place is offered for every place column (5 columns x 2 places).
    assert sql.count("'Hang'") == 5
    assert sql.count("'Sydney'") == 5


def test_the_location_group_deduplicates_repeated_places():
    query = apply_metadata_search(select(Photo), "location", "Hang", cities=["Hang"])
    sql = _sql(query)
    assert sql.count("'Hang'") == 5  # one per place column, not ten


def test_the_person_group_matches_identity_ids_and_names():
    identity_id = uuid4()
    query = apply_metadata_search(
        select(Photo), "person", "Bob", people=[str(identity_id), "Alice"]
    )
    sql = _sql(query)
    assert "0 = 1" not in sql
    assert f"face_identities.id IN ('{identity_id}')" in sql
    assert "face_identities.identity_name IN (" in sql
    assert sql.count("'Alice'") == 1
    assert sql.count("'Bob'") == 1
    # Deleted faces and deleted identities must never match.
    assert "faces.is_deleted IS 0" in sql
    assert "face_identities.is_deleted IS 0" in sql


def test_the_person_group_without_a_value_still_uses_the_people_list():
    query = apply_metadata_search(select(Photo), "person", "", people=["Alice"])
    sql = _sql(query)
    assert "0 = 1" not in sql
    assert "face_identities.identity_name IN ('Alice')" in sql


def test_the_tag_group_merges_categories_and_the_search_value():
    query = apply_metadata_search(select(Photo), "tag", "cat", categories=["dog"])
    sql = _sql(query)
    assert "0 = 1" not in sql
    assert sql.count("photo_tags.tag_name IN (") == 1
    assert sql.count("'dog'") == 1
    assert sql.count("'cat'") == 1


def test_the_filename_group_matches_the_exact_name():
    query = apply_metadata_search(select(Photo), "filename", "a.jpg")
    sql = _sql(query)
    assert "photos.filename = 'a.jpg'" in sql


def test_the_folder_group_normalises_windows_separators_and_trims_the_slash():
    query = apply_metadata_search(select(Photo), "folder", "C:\\pics\\")
    sql = _sql(query)
    assert "replace(photos.file_path, '\\', '/') LIKE 'C:/pics/%'" in sql
    assert "0 = 1" not in sql


def test_the_folder_group_escapes_like_wildcards():
    query = apply_metadata_search(select(Photo), "folder", "100%_raw")
    sql = _sql(query)
    assert "LIKE '100\\%\\_raw/%'" in sql