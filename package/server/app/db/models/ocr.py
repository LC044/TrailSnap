from sqlalchemy import Column, Integer, String, Float, JSON, ForeignKey, DateTime, event
from app.db.types import UUID
from sqlalchemy.sql import func
from app.db.base import Base


OCR_FTS_TABLE_SQL = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS ocr_fts USING fts5("
    "text, content='ocr_results', content_rowid='id', tokenize='trigram')"
)
OCR_FTS_TRIGGERS_SQL = (
    "CREATE TRIGGER IF NOT EXISTS ocr_results_ai AFTER INSERT ON ocr_results BEGIN "
    "INSERT INTO ocr_fts(rowid, text) VALUES (new.id, COALESCE(new.text, '')); "
    "END",
    "CREATE TRIGGER IF NOT EXISTS ocr_results_ad AFTER DELETE ON ocr_results BEGIN "
    "INSERT INTO ocr_fts(ocr_fts, rowid, text) VALUES ('delete', old.id, COALESCE(old.text, '')); "
    "END",
    "CREATE TRIGGER IF NOT EXISTS ocr_results_au AFTER UPDATE OF text ON ocr_results BEGIN "
    "INSERT INTO ocr_fts(ocr_fts, rowid, text) VALUES ('delete', old.id, COALESCE(old.text, '')); "
    "INSERT INTO ocr_fts(rowid, text) VALUES (new.id, COALESCE(new.text, '')); "
    "END",
)


def ensure_sqlite_ocr_fts(connection, *, rebuild: bool = False) -> None:
    if connection.dialect.name != "sqlite":
        return
    connection.exec_driver_sql(OCR_FTS_TABLE_SQL)
    for trigger_sql in OCR_FTS_TRIGGERS_SQL:
        connection.exec_driver_sql(trigger_sql)
    if rebuild:
        connection.exec_driver_sql("INSERT INTO ocr_fts(ocr_fts) VALUES('rebuild')")


def drop_sqlite_ocr_fts(connection) -> None:
    if connection.dialect.name != "sqlite":
        return
    for trigger_name in ("ocr_results_ai", "ocr_results_ad", "ocr_results_au"):
        connection.exec_driver_sql(f"DROP TRIGGER IF EXISTS {trigger_name}")
    connection.exec_driver_sql("DROP TABLE IF EXISTS ocr_fts")


class OCR(Base):
    __tablename__ = "ocr_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    photo_id = Column(UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), nullable=False, index=True)
    text = Column(String)
    text_score = Column(Float)
    polygon = Column(JSON)  # [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), server_default=func.now())


@event.listens_for(OCR.__table__, "after_create")
def _create_sqlite_ocr_fts(_target, connection, **_kw):
    ensure_sqlite_ocr_fts(connection)


@event.listens_for(OCR.__table__, "before_drop")
def _drop_sqlite_ocr_fts(_target, connection, **_kw):
    drop_sqlite_ocr_fts(connection)
