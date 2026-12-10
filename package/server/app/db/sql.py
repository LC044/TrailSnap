"""Small SQL helpers for expressions that differ between database backends."""

import json
from datetime import date, datetime
from typing import Iterable

from sqlalchemy import Date, and_, cast, false, func, literal_column, or_, select
from sqlalchemy.orm import Session, aliased


SQLITE_DIRECT_IN_LIMIT = 500


def is_sqlite_session(db) -> bool:
    if not isinstance(db, Session):
        return False
    try:
        bind = db.get_bind()
    except Exception:
        return False
    return getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"


def is_sqlite_dialect(db) -> bool:
    """Return True if ``db`` (real Session or mock) reports a SQLite dialect."""
    if is_sqlite_session(db):
        return True
    return getattr(getattr(getattr(db, "bind", None), "dialect", None), "name", None) == "sqlite"


def cosine_distance_1d(candidate, target) -> float:
    """Compute cosine distance between two 1D vectors, returning 1.0 on empty/zero norm."""
    if candidate is None or target is None:
        return 1.0
    if len(candidate) == 0 or len(target) == 0:
        return 1.0
    import numpy as np

    cand_arr = np.asarray(candidate, dtype=float)
    targ_arr = np.asarray(target, dtype=float)
    denom = float(np.linalg.norm(cand_arr) * np.linalg.norm(targ_arr))
    if denom == 0.0:
        return 1.0
    return 1.0 - float(np.dot(cand_arr, targ_arr) / denom)


def in_uuid_values(db, column, values: Iterable):
    """Build an ``IN`` predicate safe for >32,766 UUIDs on SQLite via ``json_each``.

    For small sets (<= 500), non-SQLite backends, or mocked sessions this emits
    a regular ``column.in_(...)`` clause. For large sets on SQLite it binds a
    single JSON array parameter so queries never hit SQLITE_MAX_VARIABLE_NUMBER.
    """
    items = list(values) if not isinstance(values, (list, tuple)) else values
    if not items:
        return false()
    if len(items) <= SQLITE_DIRECT_IN_LIMIT or not is_sqlite_session(db):
        return column.in_(items)
    payload = json.dumps([str(v) for v in items], separators=(",", ":"))
    subq = select(literal_column("value")).select_from(func.json_each(payload))
    return column.in_(subq)


def year_range_condition(column, years: Iterable[int]):
    """Compile year filtering to merged ``[start, end)`` datetime ranges.

    Avoids wrapping ``photo_time`` in ``STRFTIME('%Y', ...)`` so SQLite and
    PostgreSQL can range-seek on ``photo_time`` composite indexes.
    """
    valid_years = sorted({int(y) for y in years if y is not None and 1 <= int(y) <= 9998})
    if not valid_years:
        return false()

    ranges: list[tuple[int, int]] = []
    start_year = prev_year = valid_years[0]
    for y in valid_years[1:]:
        if y == prev_year + 1:
            prev_year = y
        else:
            ranges.append((start_year, prev_year))
            start_year = prev_year = y
    ranges.append((start_year, prev_year))

    clauses = [
        and_(column >= datetime(lo, 1, 1), column < datetime(hi + 1, 1, 1))
        for lo, hi in ranges
    ]
    return clauses[0] if len(clauses) == 1 else or_(*clauses)


def location_summary(db):
    """Keep SQLite geography reads on the narrow covering index.

    Materializing the projection prevents photo_id joins from choosing the
    primary-key index and fetching wide EXIF rows, even before import statistics
    exist. PostgreSQL keeps its normal planner and predicate pushdown.
    """
    from app.db.models.photo_metadata import PhotoMetadata
    if db.get_bind().dialect.name != "sqlite":
        return PhotoMetadata
    columns = ("photo_id", "province", "city", "district", "country",
               "scene_id", "latitude", "longitude")
    source = select(*(getattr(PhotoMetadata, name) for name in columns)).cte(
        "location_metadata_summary"
    ).prefix_with("MATERIALIZED", dialect="sqlite")
    return aliased(PhotoMetadata, source)


def date_only(db, column):
    """Return a day expression without SQLite's broken ``CAST(... AS DATE)``.

    SQLite casts ISO datetime text to its numeric year, while SQLAlchemy's
    ``Date`` result processor expects an ISO date string.  SQLite's ``date``
    function returns the stable ``YYYY-MM-DD`` representation instead.
    """
    if db.get_bind().dialect.name == "sqlite":
        return func.date(column)
    return cast(column, Date)


def hour_bucket(db, column):
    """Return an hour-granularity bucket so same-day A -> B -> A visits stay ordered."""
    if db.get_bind().dialect.name == "sqlite":
        return func.strftime("%Y-%m-%d %H", column)
    return func.date_trunc("hour", column)


def as_date(value) -> date:
    """Normalize a backend date result to ``datetime.date``."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def as_date_string(value) -> str:
    """Normalize a backend date result to an ISO date string."""
    return as_date(value).isoformat()
