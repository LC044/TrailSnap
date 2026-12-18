"""Cover the SQLite FTS5 accelerated OCR search clause builders.

The helpers in ``app.crud.ocr_search`` decide between an ``ocr_fts`` trigram
lookup and an escaped ``ILIKE`` fallback. The keyword length / wildcard rules
decide which path is taken, so a regression here silently turns a 100k-row
gallery scan back into a full table scan or breaks wildcard searches.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import sqlite
from sqlalchemy.orm import Session

from app.crud import ocr_search
from app.crud.ocr_search import (
    has_sqlite_ocr_fts,
    ocr_fts_rowid_select,
    ocr_matching_photo_ids_clause,
    ocr_row_filter_clause,
)


def _compile(stmt) -> str:
    return str(stmt.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))


@pytest.fixture()
def sqlite_session_with_fts():
    engine = create_engine("sqlite://")
    with engine.connect() as conn:
        conn.execute(text("CREATE TABLE ocr_fts (text TEXT)"))
        conn.commit()
    session = Session(engine)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


class _BrokenSession(Session):
    def get_bind(self, *args, **kwargs):  # pragma: no cover - only the raise matters
        raise RuntimeError("bind unavailable")


def test_has_sqlite_ocr_fts_true_when_virtual_table_exists(sqlite_session_with_fts):
    assert has_sqlite_ocr_fts(sqlite_session_with_fts) is True


def test_has_sqlite_ocr_fts_false_for_non_session():
    assert has_sqlite_ocr_fts(object()) is False


def test_has_sqlite_ocr_fts_false_when_bind_raises():
    engine = create_engine("sqlite://")
    session = _BrokenSession(engine)
    try:
        assert has_sqlite_ocr_fts(session) is False
    finally:
        session.close()
        engine.dispose()


def test_rowid_select_returns_none_for_empty_keyword():
    assert ocr_fts_rowid_select("") is None


@pytest.mark.parametrize("keyword", ["a%", "a_", "a\\"])
def test_rowid_select_rejects_short_keyword_with_wildcard(keyword):
    assert ocr_fts_rowid_select(keyword) is None


def test_rowid_select_short_plain_keyword_uses_like():
    sql = _compile(ocr_fts_rowid_select("ab"))
    assert "MATCH" not in sql
    assert "LIKE" in sql
    assert "'%ab%'" in sql


def test_rowid_select_long_keyword_uses_quoted_match_phrase():
    sql = _compile(ocr_fts_rowid_select("abc"))
    assert "MATCH" in sql
    assert "'\"abc\"'" in sql


def test_rowid_select_escapes_double_quote_in_phrase():
    sql = _compile(ocr_fts_rowid_select('a"b'))
    assert "'\"a\"\"b\"'" in sql


def test_row_filter_clause_falls_back_to_escaped_ilike(monkeypatch):
    monkeypatch.setattr(ocr_search, "has_sqlite_ocr_fts", lambda db: False)
    clause = ocr_row_filter_clause(object(), "50%")
    sql = str(clause.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    assert "LIKE" in sql
    assert "ESCAPE" in sql
    assert "\\%" in sql


def test_row_filter_clause_uses_fts_subquery_on_sqlite(sqlite_session_with_fts):
    clause = ocr_row_filter_clause(sqlite_session_with_fts, "abc")
    sql = str(clause.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    assert "ocr_fts" in sql
    assert "MATCH" in sql
    assert "ILIKE" not in sql


def test_matching_photo_ids_clause_falls_back_to_exists(monkeypatch):
    monkeypatch.setattr(ocr_search, "has_sqlite_ocr_fts", lambda db: False)
    clause = ocr_matching_photo_ids_clause(object(), "ab")
    sql = str(clause.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    assert "EXISTS" in sql
    assert "ocr_fts" not in sql
    assert "%ab%" in sql


def test_matching_photo_ids_clause_uses_semi_join_on_sqlite(sqlite_session_with_fts):
    clause = ocr_matching_photo_ids_clause(sqlite_session_with_fts, "abc")
    sql = str(clause.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    assert "ocr_fts" in sql
    assert "MATCH" in sql
    assert "EXISTS" not in sql
