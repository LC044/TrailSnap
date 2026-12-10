"""Regression & query-plan tests for SQLite 100k-scale P0 and P1 optimizations."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401
from app.api import photo as photo_api
from app.api import search as search_api
from app.crud import album as crud_album
from app.crud import annual_report as crud_annual_report
from app.crud import face as crud_face
from app.crud import photo as crud_photo
from app.db.base import Base
from app.db.models.album import Album, AlbumPhoto
from app.db.models.face import Face, FaceIdentity
from app.db.models.image_vector import ImageVector
from app.db.models.ocr import OCR
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_metadata import PhotoExif, PhotoMetadata
from app.db.models.storage_root import StorageRoot
from app.db.models.user import User
from app.db.sql import in_uuid_values, year_range_condition
from app.schemas.metadata import PhotoMetadataCreate
from app.schemas.photo import PhotoCreate
from app.service import storage_paths
from app.service.agent.photo_search import search_photo_ids
from app.service.sqlite_vector_cache import sqlite_vector_cache


pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]
SERVER_ROOT = Path(__file__).parents[2]


def _make_vec(dim: int, hot_idx: int) -> list[float]:
    vec = [0.0] * dim
    vec[hot_idx] = 1.0
    return vec


@pytest.fixture()
def sqlite_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'p0_p1.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    sqlite_vector_cache.clear()
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        sqlite_vector_cache.clear()
        session.close()
        engine.dispose()


def _seed_user(db: Session, name: str = "owner") -> User:
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="x")
    db.add(user)
    db.flush()
    return user


# ---------------------------------------------------------------------------
# P0-A: Vector cache integration, cold-write fast path & >32,766 IN safety
# ---------------------------------------------------------------------------


def test_smart_album_incremental_update_does_not_warm_cache_on_single_photo(sqlite_db):
    db = sqlite_db
    owner = _seed_user(db, "smart-owner")
    album = Album(
        id=uuid4(),
        owner_id=owner.id,
        name="Dogs",
        type="smart",
        query_embedding=_make_vec(512, 0),
        threshold=0.5,
    )
    p_match = Photo(
        id=uuid4(), owner_id=owner.id, filename="dog.jpg", file_path="/p/dog.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 5, 1), is_deleted=False,
    )
    p_other = Photo(
        id=uuid4(), owner_id=owner.id, filename="cat.jpg", file_path="/p/cat.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 5, 2), is_deleted=False,
    )
    db.add_all([album, p_match, p_other])
    db.flush()
    db.add_all([
        ImageVector(photo_id=p_match.id, embedding=_make_vec(512, 0)),
        ImageVector(photo_id=p_other.id, embedding=_make_vec(512, 1)),
    ])
    db.commit()

    sqlite_vector_cache.clear()
    # Non-matching photo update on cold cache: should NOT warm full cache matrix.
    crud_album.trigger_conditional_albums_update(db, owner.id, [p_other.id])
    assert sqlite_vector_cache.stats()["entries"] == 0
    assert db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).count() == 0

    # Matching photo update adds it to album_photos and updates num_photos.
    crud_album.trigger_conditional_albums_update(db, owner.id, [p_match.id])
    assert db.query(AlbumPhoto).filter(AlbumPhoto.album_id == album.id).count() == 1
    db.refresh(album)
    assert album.num_photos == 1

    # get_photos paginates via sqlite_vector_cache in distance order.
    photos = crud_photo.get_photos(db, album.id, skip=0, limit=10, user_id=owner.id)
    assert [p.id for p in photos] == [p_match.id]


def test_in_uuid_values_handles_over_35000_ids_without_sqlite_variable_error(sqlite_db):
    db = sqlite_db
    owner = _seed_user(db, "many-ids")
    target = Photo(
        id=uuid4(), owner_id=owner.id, filename="hit.jpg", file_path="/p/hit.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 1, 1), is_deleted=False,
    )
    db.add(target)
    db.commit()

    # 35,000 UUIDs exceeds SQLite's 32,766 SQLITE_MAX_VARIABLE_NUMBER limit.
    huge_ids = [uuid4() for _ in range(34999)] + [target.id]
    found = db.query(Photo.id).filter(in_uuid_values(db, Photo.id, huge_ids)).all()
    assert [r[0] for r in found] == [target.id]


def test_annual_report_and_agent_search_use_sqlite_vector_cache(sqlite_db):
    db = sqlite_db
    owner = _seed_user(db, "vec-owner")
    p1 = Photo(
        id=uuid4(), owner_id=owner.id, filename="spring.jpg", file_path="/p/spring.jpg",
        file_type=FileType.image, image_type=ImageType.CAMERA,
        photo_time=datetime(2025, 4, 15), is_deleted=False,
    )
    p2 = Photo(
        id=uuid4(), owner_id=owner.id, filename="winter.jpg", file_path="/p/winter.jpg",
        file_type=FileType.image, image_type=ImageType.CAMERA,
        photo_time=datetime(2025, 4, 16), is_deleted=False,
    )
    db.add_all([p1, p2])
    db.flush()
    db.add_all([
        ImageVector(photo_id=p1.id, embedding=_make_vec(512, 2)),
        ImageVector(photo_id=p2.id, embedding=_make_vec(512, 3)),
    ])
    db.commit()

    best = crud_annual_report.find_best_match_photo(
        db,
        datetime(2025, 1, 1),
        datetime(2025, 12, 31, 23, 59, 59),
        _make_vec(512, 2),
        months=[3, 4, 5],
        user_id=owner.id,
    )
    assert best is not None and best.id == p1.id

    with patch("app.service.agent.photo_search.get_embedding", return_value=_make_vec(512, 3)):
        ranked_ids = search_photo_ids(db, str(owner.id), description="winter", threshold=0.5)
    assert ranked_ids == [str(p2.id)]


# ---------------------------------------------------------------------------
# P0-B: OCR FTS5 trigram triggers, exact queries & non-blocking suggestions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ocr_fts5_triggers_queries_and_suggestions(sqlite_db):
    db = sqlite_db
    owner = _seed_user(db, "ocr-owner")
    p_ticket = Photo(
        id=uuid4(), owner_id=owner.id, filename="ticket.jpg", file_path="/p/ticket.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 6, 1), is_deleted=False,
    )
    p_deleted = Photo(
        id=uuid4(), owner_id=owner.id, filename="del.jpg", file_path="/p/del.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 6, 2), is_deleted=True,
    )
    p_pct = Photo(
        id=uuid4(), owner_id=owner.id, filename="pct.jpg", file_path="/p/pct.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 6, 3), is_deleted=False,
    )
    p_fen = Photo(
        id=uuid4(), owner_id=owner.id, filename="fen.jpg", file_path="/p/fen.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 6, 4), is_deleted=False,
    )
    db.add_all([p_ticket, p_deleted, p_pct, p_fen])
    db.flush()
    db.add_all([
        OCR(photo_id=p_ticket.id, text="北京西站 G1024 发票"),
        OCR(photo_id=p_deleted.id, text="北京西站 已删除"),
        OCR(photo_id=p_pct.id, text="100%完成 SUNSET"),
        OCR(photo_id=p_fen.id, text="100分完成"),
    ])
    db.commit()

    # 1-char, 2-char, 3+-char, case-insensitive, and literal '%' wildcard
    assert [p.id for p in crud_photo.get_all_photos(db, user_id=owner.id, search_type="ocr", search_text="票")] == [p_ticket.id]
    assert [p.id for p in crud_photo.get_all_photos(db, user_id=owner.id, search_type="ocr", search_text="发票")] == [p_ticket.id]
    assert [p.id for p in crud_photo.get_all_photos(db, user_id=owner.id, search_type="ocr", search_text="北京西")] == [p_ticket.id]
    assert [p.id for p in crud_photo.get_all_photos(db, user_id=owner.id, search_type="ocr", search_text="sunset")] == [p_pct.id]
    assert [p.id for p in crud_photo.get_all_photos(db, user_id=owner.id, search_type="ocr", search_text="100%")] == [p_pct.id]

    # Verify EXPLAIN QUERY PLAN hits ocr_fts virtual table index for >=3-char query
    from app.crud.ocr_search import ocr_matching_photo_ids_clause

    stmt = db.query(Photo.id).filter(
        Photo.owner_id == owner.id,
        Photo.is_deleted.is_(False),
        ocr_matching_photo_ids_clause(db, "北京西"),
    ).statement
    compiled = stmt.compile(db.get_bind(), compile_kwargs={"literal_binds": True})
    plan = " ".join(
        row[3]
        for row in db.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + str(compiled)).fetchall()
    )
    assert "VIRTUAL TABLE INDEX" in plan

    # Suggestions endpoint runs in threadpool and excludes soft-deleted photos
    resp = await search_api.get_search_suggestions(q="北京西", db=db, user=owner)
    ocr_values = [item.value for item in resp.data if item.type == "ocr"]
    assert ocr_values == ["北京西站 G1024 发票"]

    # Cascade delete keeps ocr_fts in sync
    db.execute(text("DELETE FROM photos WHERE id = :pid"), {"pid": str(p_ticket.id)})
    db.commit()
    assert crud_photo.get_all_photos(db, user_id=owner.id, search_type="ocr", search_text="北京西") == []


# ---------------------------------------------------------------------------
# P1-A: Cold photo_exif table, 0032 upgrade/downgrade & year range seeks
# ---------------------------------------------------------------------------


def test_photo_exif_cold_table_and_batch_create_and_year_range_plan(sqlite_db):
    db = sqlite_db
    owner = _seed_user(db, "exif-owner")

    meta_cols = {c["name"] for c in inspect(db.get_bind()).get_columns("photo_metadata")}
    assert "exif_info" not in meta_cols

    pid = uuid4()
    created = crud_photo.batch_create_photos(
        db,
        [
            {
                "photo_id": pid,
                "file_path": "/photos/2025/a.jpg",
                "photo": PhotoCreate(
                    filename="a.jpg",
                    file_type=FileType.image,
                    size=100,
                    photo_time=datetime(2025, 7, 1),
                ),
                "metadata": PhotoMetadataCreate(exif_info='{"Make":"Canon"}'),
            }
        ],
        user_id=owner.id,
    )
    assert created == [pid]
    assert db.query(PhotoExif).filter(PhotoExif.photo_id == pid).one().exif_info == '{"Make":"Canon"}'
    assert db.query(PhotoMetadata).filter(PhotoMetadata.exif_info.isnot(None)).count() == 1

    # Year range filter uses photo_time range seek without STRFTIME
    stmt = db.query(Photo.id).filter(
        Photo.owner_id == owner.id,
        Photo.is_deleted == False,
        Photo.is_public == True,
        year_range_condition(Photo.photo_time, [2025]),
    ).statement
    compiled = stmt.compile(db.get_bind(), compile_kwargs={"literal_binds": True})
    sql_str = str(compiled)
    assert "strftime" not in sql_str.lower()
    plan = " ".join(
        row[3]
        for row in db.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + sql_str).fetchall()
    )
    assert "ix_photos_visible_owner_time" in plan or "ix_photos_owner_deleted_time_id" in plan


def test_sqlite_0032_migration_roundtrip_preserves_exif_and_ocr(tmp_path, monkeypatch):
    db_file = tmp_path / "roundtrip.sqlite"
    url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("TS_DB_URL", url)
    cfg = Config()
    cfg.set_main_option("script_location", str(SERVER_ROOT / "alembic_sqlite"))
    cfg.set_main_option("sqlalchemy.url", url)

    command.upgrade(cfg, "vault_password_sqlite_0031")
    engine = create_engine(url)
    pid = str(uuid4())
    uid = str(uuid4())
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users(id,username,hashed_password) VALUES (:u,'u','x')"), {"u": uid})
        conn.execute(
            text("INSERT INTO photos(id,owner_id,file_path,file_type,is_deleted) VALUES (:p,:u,'/a.jpg','image',0)"),
            {"p": pid, "u": uid},
        )
        conn.execute(
            text("INSERT INTO photo_metadata(photo_id,city,exif_info) VALUES (:p,'北京',:e)"),
            {"p": pid, "e": '{"Make":"Sony"}'},
        )
        conn.execute(
            text("INSERT INTO ocr_results(photo_id,text) VALUES (:p,'历史火车票G88')"),
            {"p": pid},
        )
    engine.dispose()

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT exif_info FROM photo_exif WHERE photo_id=:p"), {"p": pid}).scalar_one() == '{"Make":"Sony"}'
        fts_hits = conn.execute(text("SELECT rowid FROM ocr_fts WHERE ocr_fts MATCH '\"火车票\"'")).fetchall()
        assert len(fts_hits) == 1
    engine.dispose()

    command.downgrade(cfg, "vault_password_sqlite_0031")
    engine = create_engine(url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT exif_info FROM photo_metadata WHERE photo_id=:p"), {"p": pid}).scalar_one() == '{"Make":"Sony"}'
        assert not inspect(conn).has_table("photo_exif")
    engine.dispose()

    command.upgrade(cfg, "head")
    engine = create_engine(url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT exif_info FROM photo_exif WHERE photo_id=:p"), {"p": pid}).scalar_one() == '{"Make":"Sony"}'
    engine.dispose()


# ---------------------------------------------------------------------------
# P1-B: Portable folder tree & folder filter use ix_photos_storage_reference
# ---------------------------------------------------------------------------


def test_portable_folders_and_filter_use_storage_reference_covering_index(sqlite_db, tmp_path, monkeypatch):
    db = sqlite_db
    owner = _seed_user(db, "folder-owner")

    gallery = tmp_path / "ExternalGallery"
    (gallery / "2024" / "Trips").mkdir(parents=True)
    (gallery / "2025").mkdir(parents=True)

    monkeypatch.setenv("TS_DESKTOP", "1")
    monkeypatch.setenv("TS_DESKTOP_PORTABLE", "1")
    monkeypatch.setenv("TS_DESKTOP_ROOT", str(tmp_path))
    monkeypatch.setattr(storage_paths, "_roots", {})

    root = StorageRoot(
        id=uuid4(),
        owner_id=owner.id,
        name="ExternalGallery",
        kind="external",
        location=str(gallery),
    )
    db.add(root)
    db.flush()

    p_root = Photo(
        id=uuid4(), owner_id=owner.id, filename="top.jpg", file_path=str(gallery / "top.jpg"),
        storage_root_id=root.id, storage_relative_path="top.jpg",
        file_type=FileType.image, photo_time=datetime(2024, 1, 1), is_deleted=False,
    )
    p_2024_direct = Photo(
        id=uuid4(), owner_id=owner.id, filename="a.jpg", file_path=str(gallery / "2024/a.jpg"),
        storage_root_id=root.id, storage_relative_path="2024/a.jpg",
        file_type=FileType.image, photo_time=datetime(2024, 2, 1), is_deleted=False,
    )
    p_2024_deep = Photo(
        id=uuid4(), owner_id=owner.id, filename="b.jpg", file_path=str(gallery / "2024/Trips/b.jpg"),
        storage_root_id=root.id, storage_relative_path="2024/Trips/b.jpg",
        file_type=FileType.image, photo_time=datetime(2024, 3, 1), is_deleted=False,
    )
    p_2025 = Photo(
        id=uuid4(), owner_id=owner.id, filename="c.jpg", file_path=str(gallery / "2025/c.jpg"),
        storage_root_id=root.id, storage_relative_path="2025/c.jpg",
        file_type=FileType.image, photo_time=datetime(2025, 1, 1), is_deleted=False,
    )
    db.add_all([p_root, p_2024_direct, p_2024_deep, p_2025])
    db.commit()

    with patch("app.utils.path.get_user_roots", return_value=[str(gallery)]):
        # 1. Root layer count
        root_resp = photo_api.read_photo_folders(parent="", db=db, current_user=owner)
        assert root_resp.data["children"] == [
            {"name": "ExternalGallery", "path": "ExternalGallery", "count": 4, "has_children": True}
        ]

        # 2. Subdirectory expansion (SQL GROUP BY on covering index)
        sub_resp = photo_api.read_photo_folders(parent="ExternalGallery", db=db, current_user=owner)
        assert sub_resp.data["own_count"] == 1
        by_name = {c["name"]: c["count"] for c in sub_resp.data["children"]}
        assert by_name == {"2024": 2, "2025": 1}

        # 3. Folder filter (recursive & direct)
        rec = crud_photo.get_all_photos(db, user_id=owner.id, folder="ExternalGallery/2024", folder_direct=False)
        assert {p.id for p in rec} == {p_2024_direct.id, p_2024_deep.id}

        direct = crud_photo.get_all_photos(db, user_id=owner.id, folder="ExternalGallery/2024", folder_direct=True)
        assert {p.id for p in direct} == {p_2024_direct.id}

        # 4. EXPLAIN QUERY PLAN verifies covering index ix_photos_storage_reference
        from app.crud.photo_paths import build_indexed_folder_filter

        clause = build_indexed_folder_filter(db, owner.id, "ExternalGallery/2024", folder_direct=False)
        stmt = db.query(Photo.id).filter(
            Photo.owner_id == owner.id,
            Photo.is_deleted == False,
            clause,
        ).statement
        compiled = stmt.compile(db.get_bind(), compile_kwargs={"literal_binds": True})
        plan = " ".join(
            row[3]
            for row in db.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + str(compiled)).fetchall()
        )
        assert "ix_photos_storage_reference" in plan
