"""SQLite FTS5 (trigram) accelerated OCR text search helpers with PG/mock fallback."""

from __future__ import annotations

from sqlalchemy import bindparam, exists, literal_column, select, text

from app.crud.photo_paths import escape_like
from app.db.models.ocr import OCR
from app.db.models.photo import Photo
from app.db.sql import is_sqlite_session


def has_sqlite_ocr_fts(db) -> bool:
    """Return True when ``db`` is a real SQLite Session with the ``ocr_fts`` virtual table."""
    if not is_sqlite_session(db):
        return False
    try:
        row = db.connection().exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ocr_fts' LIMIT 1"
        ).fetchone()
        return row is not None
    except Exception:
        return False


def ocr_fts_rowid_select(keyword: str):
    """Build a SELECT over ``ocr_fts`` yielding matching ``ocr_results.id`` rowids.

    - For >= 3 characters, uses FTS5 ``MATCH`` with a quoted literal phrase so
      the trigram inverted index is probed directly and ``%``/``_`` are treated
      as literal characters.
    - For 1-2 characters without LIKE wildcards, uses 2-arg ``LIKE`` on ``ocr_fts``.
    - For 1-2 characters containing ``%``, ``_``, or ``\\``, returns ``None`` so
      callers fall back to escaped ``OCR.text.ilike(..., escape="\\")``.
    """
    if not keyword:
        return None
    if len(keyword) >= 3:
        phrase = '"' + keyword.replace('"', '""') + '"'
        param = bindparam(None, value=phrase)
        return (
            select(literal_column("rowid"))
            .select_from(text("ocr_fts"))
            .where(text("ocr_fts MATCH ").self_group() if False else literal_column("ocr_fts").op("MATCH")(param))
        )
    if any(ch in keyword for ch in ("%", "_", "\\")):
        return None
    like_param = bindparam(None, value=f"%{keyword}%")
    return (
        select(literal_column("rowid"))
        .select_from(text("ocr_fts"))
        .where(literal_column("ocr_fts.text").op("LIKE")(like_param))
    )


def ocr_row_filter_clause(db, keyword: str):
    """Filter predicate on ``OCR`` rows (for queries returning ``OCR`` columns)."""
    if has_sqlite_ocr_fts(db):
        rowid_sel = ocr_fts_rowid_select(keyword)
        if rowid_sel is not None:
            return OCR.id.in_(rowid_sel)
    escaped = f"%{escape_like(keyword)}%"
    return OCR.text.ilike(escaped, escape="\\")


def ocr_matching_photo_ids_clause(db, keyword: str, photo_id_col=Photo.id):
    """Filter predicate on ``Photo`` matching any OCR row containing ``keyword``.

    On SQLite with ``ocr_fts``, uses a semi-join ``photo_id IN (SELECT photo_id
    FROM ocr_results WHERE id IN (SELECT rowid FROM ocr_fts WHERE ...))`` so
    SQLite probes the trigram index first and looks up ``photos`` by primary key
    instead of scanning 100k photo rows.
    """
    if has_sqlite_ocr_fts(db):
        rowid_sel = ocr_fts_rowid_select(keyword)
        if rowid_sel is not None:
            return photo_id_col.in_(select(OCR.photo_id).where(OCR.id.in_(rowid_sel)))
    escaped = f"%{escape_like(keyword)}%"
    return exists(
        select(OCR.photo_id).where(
            OCR.photo_id == photo_id_col,
            OCR.text.ilike(escaped, escape="\\"),
        )
    )
