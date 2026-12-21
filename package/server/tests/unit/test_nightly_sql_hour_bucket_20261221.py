"""Cover the previously untested dialect branches of app/db/sql.py::hour_bucket.

Blind spot: a function-level reference scan found hour_bucket — it is used by
app/crud/location.py::get_timeline_nodes (REQ-303 life timeline hour grouping)
but no test file ever referenced it directly, so neither the SQLite strftime
branch nor the PostgreSQL date_trunc branch was ever asserted.

No production code is modified; the pure helper is only read and asserted.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    Table,
    create_engine,
    insert,
    literal_column,
    select,
)
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.db import sql as sql_helpers

pytestmark = [pytest.mark.smoke, pytest.mark.module_album]


class _FakeDialect:
    def __init__(self, name: str):
        self.name = name


class _FakeBind:
    def __init__(self, name: str):
        self.dialect = _FakeDialect(name)


class _FakeSession:
    """Minimal stand-in that only exposes get_bind().dialect.name."""

    def __init__(self, name: str):
        self._bind = _FakeBind(name)

    def get_bind(self):
        return self._bind


def test_hour_bucket_uses_strftime_format_on_sqlite():
    expr = sql_helpers.hour_bucket(_FakeSession("sqlite"), literal_column("photo_time"))

    sql = str(expr.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    assert "strftime" in sql.lower()
    assert "%Y-%m-%d %H" in sql
    assert "date_trunc" not in sql.lower()


def test_hour_bucket_uses_date_trunc_on_postgres():
    expr = sql_helpers.hour_bucket(_FakeSession("postgresql"), literal_column("photo_time"))

    sql = str(expr.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "date_trunc" in sql.lower()
    assert "hour" in sql.lower()
    assert "strftime" not in sql.lower()


def test_hour_bucket_groups_same_hour_and_separates_next_hour_on_sqlite():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    table = Table(
        "photo_time_probe",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("photo_time", DateTime),
    )
    metadata.create_all(engine)

    try:
        with Session(engine) as session:
            session.execute(insert(table), [
                {"photo_time": datetime(2024, 5, 1, 10, 5)},
                {"photo_time": datetime(2024, 5, 1, 10, 55)},
                {"photo_time": datetime(2024, 5, 1, 11, 5)},
            ])
            session.commit()

            bucket = sql_helpers.hour_bucket(session, table.c.photo_time)
            buckets = [
                row[0]
                for row in session.execute(
                    select(bucket).distinct().order_by(bucket)
                ).all()
            ]

        assert buckets == ["2024-05-01 10", "2024-05-01 11"]
        assert len(buckets) == 2, "timestamps inside one hour must share one bucket"
    finally:
        engine.dispose()