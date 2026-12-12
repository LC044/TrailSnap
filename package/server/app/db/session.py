"""Shared SQLAlchemy engine configuration for server and desktop runtimes."""

import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, with_loader_criteria

from app.core.paths import DATA_DIR

DATABASE_URL = os.environ.get("TS_DB_URL") or os.environ.get("DB_URL")
if not DATABASE_URL:
    if os.environ.get("TS_DESKTOP") == "1":
        DATABASE_URL = f"sqlite:///{os.path.join(DATA_DIR, 'trailsnap.sqlite')}"
    else:
        raise ValueError("DB_URL or TS_DB_URL environment variable is not set")

IS_SQLITE = DATABASE_URL.startswith("sqlite:")

if IS_SQLITE:
    # 显式放大连接池，避免 SQLAlchemy 默认（pool_size=5, max_overflow=10）
    # 在 PROCESS_BASIC 等批量 CPU 任务并发时被打爆，导致 QueuePool 超时并连锁
    # 拖垮 generate_thumbnail → NoneType 崩溃。SQLite 启用 WAL + busy_timeout
    # 后可稳定承受数十个并发连接。
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=False,
        pool_size=20,
        max_overflow=40,
        pool_timeout=30,
        pool_recycle=1800,
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA cache_size=-65536")
        cursor.execute("PRAGMA mmap_size=268435456")
        cursor.close()
else:
    engine = create_engine(
        DATABASE_URL,
        pool_size=10,
        max_overflow=50,
        pool_timeout=30,
        pool_recycle=1800,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 10,
            "keepalives": 1,
            "keepalives_idle": 60,
            "keepalives_interval": 10,
        },
    )

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


@event.listens_for(SessionLocal, "before_flush")
def _track_dirty_domains_before_flush(session, _context, _instances):
    info = getattr(session, "info", None)
    if info is None:
        return
    from app.core.domain_revision import domains_for_table, extract_entity_owner_id, record_dirty_domains

    for item in getattr(session, "new", ()):
        domains = domains_for_table(getattr(item, "__tablename__", None))
        if domains:
            record_dirty_domains(info, extract_entity_owner_id(item), domains)
    for item in getattr(session, "dirty", ()):
        domains = domains_for_table(getattr(item, "__tablename__", None))
        if domains and session.is_modified(item, include_collections=False):
            record_dirty_domains(info, extract_entity_owner_id(item), domains)
    for item in getattr(session, "deleted", ()):
        domains = domains_for_table(getattr(item, "__tablename__", None))
        if domains:
            record_dirty_domains(info, extract_entity_owner_id(item), domains)


@event.listens_for(SessionLocal, "before_flush")
def _encode_portable_photo_paths(session, _context, _instances):
    from app.service.storage_paths import portable_enabled, apply_photo_reference
    if not portable_enabled():
        return
    from app.db.models.photo import Photo
    for item in session.new.union(session.dirty):
        if isinstance(item, Photo) and item._file_path and item.storage_root_id is None:
            apply_photo_reference(item, session)


@event.listens_for(SessionLocal, "after_commit")
def _invalidate_caches_after_commit(session):
    info = getattr(session, "info", None)
    if not info:
        return
    dirty_map = info.pop("_dirty_domain_owners", None)
    if not dirty_map:
        return
    try:
        from app.core.domain_revision import flush_committed_domain_owners

        flush_committed_domain_owners(dirty_map, source="rest")
    except Exception:
        pass


@event.listens_for(SessionLocal, "after_rollback")
def _discard_dirty_domains_after_rollback(session):
    info = getattr(session, "info", None)
    if info is not None:
        info.pop("_dirty_domain_owners", None)


@event.listens_for(SessionLocal, "after_rollback")
def _clear_rolled_back_storage_roots(session):
    # Root registration shares the photo transaction. Do not reuse a cached FK
    # after a failed upload rolled back the corresponding storage_roots insert.
    from app.service.storage_paths import portable_enabled, _roots
    if portable_enabled():
        _roots.clear()


def dispose_inherited_connections() -> None:
    """Replace the current process' pool without touching parent connections.

    ``TaskManager`` starts its worker with ``multiprocessing``.  On POSIX this
    uses ``fork`` by default, so every DBAPI connection already present in the
    API process' pool is inherited by the child.  Letting both processes use
    the same PostgreSQL socket corrupts the wire protocol under concurrent
    load (for example, when a mobile backup starts OCR tasks).

    ``close=False`` is important: the child must forget the inherited file
    descriptors, but must not actively close connections still owned by the
    API parent process.
    """
    engine.dispose(close=False)


@event.listens_for(SessionLocal, "do_orm_execute")
def _exclude_private_gallery_rows(execution):
    if execution.is_update or execution.is_delete or execution.is_insert:
        table = getattr(execution.statement, "table", None)
        table_name = getattr(table, "name", None)
        if table_name:
            from app.core.domain_revision import domains_for_table, record_dirty_domains

            domains = domains_for_table(table_name)
            if domains:
                owner_val = None
                params = execution.parameters
                if isinstance(params, dict):
                    owner_val = (
                        params.get("owner_id")
                        or params.get("owner_id_1")
                        or params.get("user_id")
                        or params.get("user_id_1")
                    )
                record_dirty_domains(execution.session.info, owner_val, domains)
        return

    if not (execution.is_select and execution.session.info.get("public_gallery")):
        return
    if execution.is_column_load or not execution.is_orm_statement:
        return

    from app.db.models.album import Album
    from app.db.models.photo import Photo

    photo_rule = Photo.vault_id.is_(None)
    if execution.session.info.get("public_gallery_read"):
        from app.crud.photo_visibility import visible_photo

        photo_rule = visible_photo()
    execution.statement = execution.statement.options(
        with_loader_criteria(Photo, photo_rule, include_aliases=True),
        with_loader_criteria(Album, Album.vault_id.is_(None), include_aliases=True),
    )
