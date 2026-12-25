"""Cover the untested SQLite fallback helpers of app/db/sql.py.

Blind spot: a function-level reference scan found `cosine_distance_1d` and
`is_sqlite_dialect` — they drive the SQLite branch of album/photo/annual-report
vector search (app/crud/album.py, app/crud/photo.py, app/crud/annual_report.py)
but no test file ever referenced them, so the pure-Python cosine distance
(including its empty / zero-norm guards) and the mock-session dialect probe
were never asserted.

No production code is modified; the helpers are only read and asserted.
"""

from __future__ import annotations

import math

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import sql as sql_helpers

pytestmark = [pytest.mark.smoke, pytest.mark.module_search]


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


class _BindOnlySession:
    """Stand-in exposing only the ``bind`` attribute (no get_bind())."""

    def __init__(self, name: str):
        self.bind = _FakeBind(name)


def test_cosine_distance_of_identical_vectors_is_zero():
    assert sql_helpers.cosine_distance_1d([0.1, 0.2, 0.3], [0.1, 0.2, 0.3]) == 0.0


def test_cosine_distance_of_orthogonal_vectors_is_one():
    assert sql_helpers.cosine_distance_1d([1.0, 0.0], [0.0, 1.0]) == pytest.approx(1.0)


def test_cosine_distance_matches_manual_cosine_similarity():
    candidate = [1.0, 1.0]
    target = [1.0, 0.0]
    expected = 1.0 - (1.0 / (math.sqrt(2) * 1.0))
    assert sql_helpers.cosine_distance_1d(candidate, target) == pytest.approx(expected)


def test_cosine_distance_is_invariant_to_vector_magnitude():
    candidate = [1.0, 2.0, 3.0]
    target = [0.5, -1.0, 2.0]
    scaled = sql_helpers.cosine_distance_1d(
        [value * 7.5 for value in candidate], [value * 0.1 for value in target]
    )
    assert scaled == pytest.approx(sql_helpers.cosine_distance_1d(candidate, target))


def test_cosine_distance_guards_missing_empty_and_zero_norm_vectors():
    assert sql_helpers.cosine_distance_1d(None, [1.0, 0.0]) == 1.0
    assert sql_helpers.cosine_distance_1d([1.0, 0.0], None) == 1.0
    assert sql_helpers.cosine_distance_1d([], [1.0, 0.0]) == 1.0
    assert sql_helpers.cosine_distance_1d([1.0, 0.0], []) == 1.0
    # Zero-norm vectors must not raise ZeroDivisionError.
    assert sql_helpers.cosine_distance_1d([0.0, 0.0], [1.0, 0.0]) == 1.0
    assert sql_helpers.cosine_distance_1d([0.0, 0.0], [0.0, 0.0]) == 1.0


def test_is_sqlite_dialect_detects_real_sqlite_session():
    engine = create_engine("sqlite://")
    try:
        with Session(engine) as session:
            assert sql_helpers.is_sqlite_dialect(session) is True
    finally:
        engine.dispose()


def test_is_sqlite_dialect_probes_mock_bind_attribute():
    assert sql_helpers.is_sqlite_dialect(_BindOnlySession("sqlite")) is True
    assert sql_helpers.is_sqlite_dialect(_BindOnlySession("postgresql")) is False
    assert sql_helpers.is_sqlite_dialect(object()) is False
    # Only real Session instances or objects exposing ``bind`` are probed, so a
    # stand-in that merely implements get_bind() is not treated as SQLite.
    assert sql_helpers.is_sqlite_dialect(_FakeSession("sqlite")) is False