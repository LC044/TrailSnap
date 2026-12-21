"""Coverage for the visibility predicates in ``app/crud/photo_visibility.py``.

``photos.is_public`` is a stored generated column (``vault_id IS NULL AND NOT
is_hidden``).  On PostgreSQL queries can filter on that column directly, but
SQLite cannot satisfy a query purely from an index when a ``VIRTUAL``/stored
generated column is referenced, so the CRUD layer swaps in
``covering_visible_photo()`` which filters on the base columns ``is_hidden``
and ``vault_id`` instead.

The two predicates are used side by side all over the CRUD layer (search,
dashboard, face, photo, tag, storage, location stats), yet before this file
neither helper had a direct assertion: a change that silently made the
SQLite branch wider or narrower than the PostgreSQL branch would only surface
as a wrong photo count in production.
"""

from __future__ import annotations

import pytest
from sqlalchemy import Boolean, Column, Integer, MetaData, Table, create_engine, select

from app.crud.photo_visibility import (
    VISIBLE_PHOTO_SQL,
    covering_visible_photo,
    visible_photo,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


def _compiled(predicate) -> str:
    return str(predicate.compile(compile_kwargs={"literal_binds": True}))


def test_visible_photo_filters_on_the_generated_is_public_column():
    sql = _compiled(visible_photo())

    assert "photos.is_public" in sql
    assert "true" in sql.lower()


def test_visible_photo_honours_the_supplied_photo_model():
    metadata = MetaData()
    other_photo = Table(
        "other_photo",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("is_public", Boolean),
    )

    sql = _compiled(visible_photo(other_photo.c))

    assert "other_photo.is_public" in sql


def test_visible_photo_sql_constant_matches_the_generated_column_semantics():
    assert VISIBLE_PHOTO_SQL == "p.is_public = true"


def test_covering_visible_photo_defaults_to_the_photos_table_columns():
    sql = _compiled(covering_visible_photo())

    assert "photos.is_hidden" in sql
    assert "photos.vault_id IS NULL" in sql
    # The covering variant must not reference the generated column, otherwise
    # SQLite would still fall back to base-table page reads.
    assert "is_public" not in sql


def test_covering_visible_photo_honours_supplied_columns():
    metadata = MetaData()
    probe = Table(
        "cover_probe",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("is_hidden", Boolean),
        Column("vault_id", Integer),
    )

    sql = _compiled(covering_visible_photo(probe.c))

    assert "cover_probe.is_hidden" in sql
    assert "cover_probe.vault_id IS NULL" in sql


def test_covering_visible_photo_excludes_hidden_and_vault_rows():
    metadata = MetaData()
    probe = Table(
        "cover_probe",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("is_hidden", Boolean),
        Column("vault_id", Integer),
    )
    engine = create_engine("sqlite://")
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(probe.insert(), [
            {"id": 1, "is_hidden": False, "vault_id": None},
            {"id": 2, "is_hidden": True, "vault_id": None},
            {"id": 3, "is_hidden": False, "vault_id": 7},
            {"id": 4, "is_hidden": False, "vault_id": None},
        ])
        visible_ids = connection.execute(
            select(probe.c.id).where(covering_visible_photo(probe.c)).order_by(probe.c.id)
        ).scalars().all()

    assert list(visible_ids) == [1, 4]


def test_covering_visible_photo_matches_the_generated_column_semantics():
    """``is_public`` is ``vault_id IS NULL AND NOT is_hidden`` — the covering
    predicate must select exactly the same rows as the generated column."""

    metadata = MetaData()
    probe = Table(
        "cover_probe",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("is_hidden", Boolean),
        Column("vault_id", Integer),
    )
    engine = create_engine("sqlite://")
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(probe.insert(), [
            {"id": 1, "is_hidden": False, "vault_id": None},
            {"id": 2, "is_hidden": True, "vault_id": None},
            {"id": 3, "is_hidden": False, "vault_id": 7},
            {"id": 4, "is_hidden": True, "vault_id": 7},
        ])
        rows = connection.execute(select(probe.c.id, probe.c.is_hidden, probe.c.vault_id)).all()
        covering_ids = {
            row_id for row_id in connection.execute(
                select(probe.c.id).where(covering_visible_photo(probe.c))
            ).scalars().all()
        }
        generated_ids = {
            row_id for row_id, is_hidden, vault_id in rows
            if not is_hidden and vault_id is None
        }

    assert covering_ids == generated_ids == {1}
