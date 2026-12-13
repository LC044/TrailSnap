"""Unit & SQLite query-plan tests for single identity detail, covering indexes, and migration 0033 (REQ-304)."""

from __future__ import annotations

from datetime import datetime, timedelta
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session

from app.api import face as face_api
from app.crud import face as crud_face
from app.db.base import Base
from app.db.models.face import Face, FaceIdentity
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User


pytestmark = [pytest.mark.smoke, pytest.mark.module_face]


def _make_user(session: Session, name: str) -> User:
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="unused")
    session.add(user)
    session.flush()
    return user


def _make_photo(
    session: Session,
    owner: User,
    name: str,
    *,
    photo_time: datetime | None = None,
    deleted: bool = False,
    hidden: bool = False,
    vault_id=None,
) -> Photo:
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        filename=f"{name}.jpg",
        file_path=f"/{name}.jpg",
        file_type=FileType.image,
        size=1024,
        photo_time=photo_time,
        is_deleted=deleted,
        is_hidden=hidden,
        vault_id=vault_id,
    )
    session.add(photo)
    session.flush()
    return photo


def _make_identity(
    session: Session,
    owner: User,
    name: str = "未命名",
    *,
    hidden: bool = False,
    deleted: bool = False,
) -> FaceIdentity:
    identity = FaceIdentity(
        id=uuid4(),
        owner_id=owner.id,
        identity_name=name,
        description="desc",
        tags=["家人"],
        is_hidden=hidden,
        is_deleted=deleted,
    )
    session.add(identity)
    session.flush()
    return identity


def _make_face(
    session: Session,
    photo: Photo,
    identity: FaceIdentity | None,
    *,
    deleted: bool = False,
) -> Face:
    face = Face(
        photo_id=photo.id,
        face_identity_id=identity.id if identity else None,
        face_feature=[0.05] * 512,
        face_rect=[0.2, 0.25, 0.6, 0.75],
        face_confidence=0.98,
        recognize_confidence=0.88,
        is_deleted=deleted,
    )
    session.add(face)
    session.flush()
    return face


def test_get_identity_with_details_supports_hidden_and_excludes_inactive_media(face_sqlite_session):
    """AC-01: Single identity lookup works for hidden/low-count people and filters deleted/hidden/vault media."""
    db = face_sqlite_session
    owner = _make_user(db, "detail-owner")
    other = _make_user(db, "detail-other")
    vault = PrivacyVault(id=uuid4(), owner_id=owner.id, password_hash=None)
    db.add(vault)
    db.flush()

    hidden_person = _make_identity(db, owner, "HiddenAlice", hidden=True)
    p_cover = _make_photo(db, owner, "cover", photo_time=datetime(2025, 5, 1))
    p_deleted = _make_photo(db, owner, "trashed", deleted=True)
    p_hidden = _make_photo(db, owner, "hidden-photo", hidden=True)
    p_vault = _make_photo(db, owner, "vault-photo", vault_id=vault.id)

    f_cover = _make_face(db, p_cover, hidden_person)
    _make_face(db, p_cover, hidden_person, deleted=True)
    _make_face(db, p_deleted, hidden_person)
    _make_face(db, p_hidden, hidden_person)
    _make_face(db, p_vault, hidden_person)
    hidden_person.default_face_id = f_cover.id
    db.commit()

    detail = crud_face.get_identity_with_details(db, hidden_person.id, owner_id=owner.id)
    assert detail is not None
    assert detail.id == hidden_person.id
    assert detail.is_hidden is True
    assert detail.face_count == 1
    assert detail.cover_photo is not None
    assert detail.cover_photo.photo_id == p_cover.id
    assert detail.tags == ["家人"]

    # Other owner or soft-deleted identity must return None
    assert crud_face.get_identity_with_details(db, hidden_person.id, owner_id=other.id) is None

    # If the cover photo moves to the recycle bin, cover_photo becomes None instead of leaking trashed media
    p_cover.is_deleted = True
    db.commit()
    after_trash = crud_face.get_identity_with_details(db, hidden_person.id, owner_id=owner.id)
    assert after_trash is not None
    assert after_trash.face_count == 0
    assert after_trash.cover_photo is None


def test_get_identity_detail_api_route_contract():
    """AC-01: GET /api/faces/identities/{id} returns BaseResponse.success or raises 404."""
    user = SimpleNamespace(id=uuid4())
    db = MagicMock()
    ident_id = uuid4()
    schema_obj = SimpleNamespace(id=ident_id, identity_name="Alice", face_count=5)

    with patch.object(face_api.crud_face, "get_identity_with_details", return_value=schema_obj) as mocked:
        resp = face_api.get_identity_detail(id=ident_id, db=db, current_user=user)
    mocked.assert_called_once_with(db, ident_id, owner_id=user.id)
    assert resp.code == 0
    assert resp.data == schema_obj

    with patch.object(face_api.crud_face, "get_identity_with_details", return_value=None):
        with pytest.raises(HTTPException) as exc:
            face_api.get_identity_detail(id=ident_id, db=db, current_user=user)
    assert exc.value.status_code == 404


def test_get_identity_photos_excludes_soft_deleted_faces_and_sorts_by_photo_time(face_sqlite_session):
    """AC-04: Identity photo listing excludes soft-deleted faces, deduplicates multi-face photos, and sorts by photo_time DESC."""
    db = face_sqlite_session
    owner = _make_user(db, "photos-owner")
    person = _make_identity(db, owner, "ChronoPerson")

    older = _make_photo(db, owner, "older", photo_time=datetime(2024, 1, 10))
    newer = _make_photo(db, owner, "newer", photo_time=datetime(2026, 3, 15))
    no_time = _make_photo(db, owner, "notime", photo_time=None)
    detached = _make_photo(db, owner, "detached", photo_time=datetime(2026, 6, 1))

    # Two active faces on `newer` must still return `newer` once
    _make_face(db, newer, person)
    _make_face(db, newer, person)
    _make_face(db, older, person)
    _make_face(db, no_time, person)
    # Soft-deleted face must NOT appear in detail photos
    _make_face(db, detached, person, deleted=True)
    db.commit()

    photos = crud_face.get_identity_photos(db, person.id, skip=0, limit=50, owner_id=owner.id)
    assert [p.id for p in photos] == [newer.id, older.id, no_time.id]


def test_sqlite_face_queries_use_true_covering_indexes_under_public_gallery_read(tmp_path):
    """AC-03 & AC-04: Under public_gallery_read=True, counts, group albums, and detail photos use COVERING INDEXes."""
    db_file = tmp_path / "covering_check.sqlite"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.info["public_gallery"] = True
            db.info["public_gallery_read"] = True
            owner = _make_user(db, "cov-owner")
            alice = _make_identity(db, owner, "Alice")
            bob = _make_identity(db, owner, "Bob")

            base_time = datetime(2025, 1, 1)
            for idx in range(4):
                p = _make_photo(db, owner, f"group-{idx}", photo_time=base_time + timedelta(days=idx))
                f1 = _make_face(db, p, alice)
                f2 = _make_face(db, p, bob)
                if idx == 0:
                    alice.default_face_id = f1.id
                    bob.default_face_id = f2.id
            owner_id = owner.id
            alice_id = alice.id
            db.commit()
            db.execute(sa.text("ANALYZE"))
            db.commit()
            db.expunge_all()

            captured: list[tuple[str, object]] = []

            def _record(conn, cursor, sql, params, context, executemany):
                up = sql.lstrip().upper()
                if up.startswith(("SELECT", "WITH")):
                    captured.append((sql, params))

            event.listen(engine, "before_cursor_execute", _record)
            try:
                identities = crud_face.get_identities_with_details(db, min_photos=2, owner_id=owner_id)
                single = crud_face.get_identity_with_details(db, alice_id, owner_id=owner_id)
                groups = crud_face.get_group_albums(db, min_photos=2, owner_id=owner_id)
                detail_photos = crud_face.get_identity_photos(db, alice_id, owner_id=owner_id)
            finally:
                event.remove(engine, "before_cursor_execute", _record)

            assert len(identities) == 2 and all(item.face_count == 4 for item in identities)
            assert single is not None and single.face_count == 4
            assert len(groups) == 1 and groups[0].photo_count == 4
            assert len(detail_photos) == 4
            assert not any("face_feature" in sql for sql, _ in captured)

            plans = [
                " ".join(row[3] for row in db.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + sql, params))
                for sql, params in captured
            ]
            # 1) listIdentities: ix_faces_identity_alive, ix_photos_owner_visible_id, ix_face_identities_owner_list, and ix_faces_cover_sqlite are all true COVERING INDEXes
            assert "COVERING INDEX ix_faces_identity_alive" in plans[0], plans[0]
            assert "COVERING INDEX ix_photos_owner_visible_id" in plans[0], plans[0]
            assert "COVERING INDEX ix_face_identities_owner_list" in plans[0], plans[0]
            assert "COVERING INDEX ix_faces_cover_sqlite" in plans[0], plans[0]
            # 2) get_identity_with_details: covering index on ix_faces_identity_alive and ix_faces_cover_sqlite
            assert "COVERING INDEX ix_faces_identity_alive" in plans[1], plans[1]
            assert "COVERING INDEX ix_faces_cover_sqlite" in plans[1], plans[1]
            # 3) get_group_albums: covering indexes on displayable count & relation scan, no huge IN probe
            assert "COVERING INDEX ix_faces_identity_alive" in plans[2], plans[2]
            assert "COVERING INDEX ix_photos_owner_visible_id" in plans[3], plans[3]
            assert ("COVERING INDEX ix_faces_photo_identity" in plans[3]
                    or "COVERING INDEX ix_faces_identity_alive" in plans[3]), plans[3]
            # 4) get_identity_photos: covering index on ix_faces_identity_alive, no TEMP B-TREE FOR DISTINCT
            assert "COVERING INDEX ix_faces_identity_alive" in plans[-1], plans[-1]
            assert "TEMP B-TREE FOR DISTINCT" not in plans[-1], plans[-1]
    finally:
        engine.dispose()


def test_sqlite_migration_0033_upgrade_and_downgrade_roundtrip(tmp_path):
    """AC-05: SQLite 0033 migration upgrades face/photo covering indexes, drops idx_face_feature, and downgrades cleanly."""
    migration_path = Path(__file__).parents[2] / "alembic_sqlite/versions/face_query_sqlite_0033.py"
    spec = importlib.util.spec_from_file_location("face_query_sqlite_0033", migration_path)
    migration = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(migration)

    engine = create_engine(f"sqlite:///{(tmp_path / 'mig0033.sqlite').as_posix()}")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE photos ("
                "id CHAR(36) PRIMARY KEY, owner_id CHAR(36), is_deleted BOOLEAN NOT NULL DEFAULT 0, "
                "is_hidden BOOLEAN NOT NULL DEFAULT 0, vault_id CHAR(36), photo_time DATETIME)"
            )
            conn.exec_driver_sql(
                "CREATE TABLE faces ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, photo_id CHAR(36) NOT NULL, "
                "face_identity_id CHAR(36), face_feature BLOB, is_deleted BOOLEAN DEFAULT 0)"
            )
            conn.exec_driver_sql("CREATE INDEX idx_face_feature ON faces (face_feature)")
            conn.exec_driver_sql("CREATE INDEX idx_face_photo_id ON faces (photo_id)")
            conn.exec_driver_sql("CREATE INDEX ix_faces_photo_identity ON faces (photo_id, face_identity_id)")
            conn.exec_driver_sql(
                "CREATE INDEX ix_faces_identity_alive ON faces (face_identity_id, photo_id) WHERE is_deleted = false"
            )

            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                face_indexes = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("faces")}
                photo_indexes = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("photos")}

                assert "idx_face_feature" not in face_indexes
                assert "idx_face_photo_id" not in face_indexes
                assert face_indexes["ix_faces_photo_identity"] == ["photo_id", "face_identity_id", "is_deleted"]
                assert face_indexes["ix_faces_identity_alive"] == ["face_identity_id", "photo_id", "is_deleted"]
                assert photo_indexes["ix_photos_owner_visible_id"] == [
                    "owner_id", "is_deleted", "is_hidden", "vault_id", "id", "photo_time",
                ]

                migration.downgrade()
                restored_face = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("faces")}
                restored_photo = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("photos")}
                assert "ix_photos_owner_visible_id" not in restored_photo
                assert "idx_face_feature" in restored_face
                assert "idx_face_photo_id" in restored_face
                assert restored_face["ix_faces_photo_identity"] == ["photo_id", "face_identity_id"]
                assert restored_face["ix_faces_identity_alive"] == ["face_identity_id", "photo_id"]
    finally:
        engine.dispose()


@pytest.mark.postgres
def test_pg_migration_0033_upgrade_and_downgrade_roundtrip(request):
    """AC-05: PostgreSQL 0033 migration upgrades covering indexes and downgrades cleanly in a rolled-back schema."""
    import os

    if "postgres" not in request.config.getoption("markexpr"):
        pytest.skip("Select postgres explicitly to use the test server")
    url = os.environ.get("TS_DB_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("PostgreSQL test server required")

    migration_path = Path(__file__).parents[2] / "alembic/versions/face_query_pg_0033.py"
    spec = importlib.util.spec_from_file_location("face_query_pg_0033", migration_path)
    migration = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(migration)

    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                schema = "face_pg0033_test_" + uuid4().hex[:8]
                conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                conn.exec_driver_sql(
                    "CREATE TABLE photos ("
                    "id uuid PRIMARY KEY, owner_id uuid, is_deleted boolean DEFAULT false, "
                    "is_hidden boolean DEFAULT false, vault_id uuid, photo_time timestamp)"
                )
                conn.exec_driver_sql(
                    "CREATE TABLE faces ("
                    "id serial PRIMARY KEY, photo_id uuid, face_identity_id uuid, is_deleted boolean DEFAULT false)"
                )
                conn.exec_driver_sql("CREATE INDEX idx_face_photo_id ON faces (photo_id)")
                conn.exec_driver_sql("CREATE INDEX ix_faces_photo_identity ON faces (photo_id, face_identity_id)")
                conn.exec_driver_sql(
                    "CREATE INDEX ix_faces_identity_alive ON faces (face_identity_id, photo_id) WHERE is_deleted = false"
                )

                with Operations.context(MigrationContext.configure(conn)):
                    migration.upgrade()
                    face_indexes = {
                        idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("faces", schema=schema)
                    }
                    photo_indexes = {
                        idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("photos", schema=schema)
                    }
                    assert "idx_face_photo_id" not in face_indexes
                    assert face_indexes["ix_faces_photo_identity"] == ["photo_id", "face_identity_id", "is_deleted"]
                    assert face_indexes["ix_faces_identity_alive"] == ["face_identity_id", "photo_id", "is_deleted"]
                    assert photo_indexes["ix_photos_owner_visible_id"] == [
                        "owner_id", "is_deleted", "is_hidden", "vault_id", "id", "photo_time",
                    ]

                    migration.downgrade()
                    restored_face = {
                        idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("faces", schema=schema)
                    }
                    restored_photo = {
                        idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("photos", schema=schema)
                    }
                    assert "ix_photos_owner_visible_id" not in restored_photo
                    assert "idx_face_photo_id" in restored_face
                    assert restored_face["ix_faces_photo_identity"] == ["photo_id", "face_identity_id"]
                    assert restored_face["ix_faces_identity_alive"] == ["face_identity_id", "photo_id"]
            finally:
                tx.rollback()
    finally:
        engine.dispose()


def test_sqlite_migration_0036_and_tasks_grouped_status_covering_index(tmp_path):
    """0036 SQLite migration upgrades face & task covering indexes and makes grouped-status waiting scan covering."""
    from app.crud import task as crud_task
    from app.db.models.task import Task, TaskStatus, TaskType

    migration_path = Path(__file__).parents[2] / "alembic_sqlite/versions/query_perf_sqlite_0036.py"
    spec = importlib.util.spec_from_file_location("query_perf_sqlite_0036", migration_path)
    migration = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(migration)

    engine = create_engine(f"sqlite:///{(tmp_path / 'mig0036.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with engine.begin() as conn:
            # Simulate pre-0036 state
            conn.exec_driver_sql("DROP INDEX IF EXISTS ix_face_identities_owner_list")
            conn.exec_driver_sql("DROP INDEX IF EXISTS ix_faces_cover_sqlite")
            conn.exec_driver_sql("DROP INDEX IF EXISTS ix_tasks_pending_error_type")
            conn.exec_driver_sql(
                "CREATE INDEX ix_tasks_pending_error_type ON tasks (type, status) WHERE status = 'pending' AND error IS NOT NULL"
            )
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                fi_idx = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("face_identities")}
                f_idx = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("faces")}
                t_idx = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("tasks")}
                assert fi_idx["ix_face_identities_owner_list"] == [
                    "owner_id", "is_deleted", "is_hidden", "identity_name", "default_face_id", "id",
                ]
                assert f_idx["ix_faces_cover_sqlite"] == [
                    "id", "photo_id", "face_rect", "face_confidence", "recognize_confidence", "is_deleted",
                ]
                assert t_idx["ix_tasks_pending_error_type"] == ["type", "status", "error", "next_retry_at"]

                migration.downgrade()
                restored_t = {idx["name"]: idx["column_names"] for idx in inspect(conn).get_indexes("tasks")}
                assert restored_t["ix_tasks_pending_error_type"] == ["type", "status"]
                migration.upgrade()

        with Session(engine) as db:
            db.add(
                Task(
                    id=uuid4(),
                    type=TaskType.VISUAL_DESCRIPTION,
                    status=TaskStatus.PENDING,
                    priority=5,
                    error="等待 AI 模型：尚未下载",
                )
            )
            db.commit()
            captured: list[tuple[str, object]] = []
            event.listen(
                engine,
                "before_cursor_execute",
                lambda c, cur, s, p, ctx, m: captured.append((s, p)) if s.lstrip().upper().startswith("SELECT") else None,
            )
            groups = crud_task.get_grouped_status(db, set())
            vd = next(item for item in groups if item["category"] == TaskType.VISUAL_DESCRIPTION)
            assert vd["waiting_reason"] == "等待 AI 模型：尚未下载"
            plans = [
                " ".join(row[3] for row in db.connection().exec_driver_sql("EXPLAIN QUERY PLAN " + sql, params))
                for sql, params in captured
            ]
            assert any("COVERING INDEX ix_tasks_pending_error_type" in p for p in plans), plans
            assert any("COVERING INDEX ix_tasks_type_status" in p for p in plans), plans
    finally:
        engine.dispose()


@pytest.mark.postgres
def test_pg_migration_0036_upgrade_and_downgrade_roundtrip(request):
    """Paired PostgreSQL 0036 migration upgrades face_identities & tasks covering indexes and downgrades cleanly."""
    import os

    if "postgres" not in request.config.getoption("markexpr"):
        pytest.skip("Select postgres explicitly to use the test server")
    url = os.environ.get("TS_DB_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("PostgreSQL test server required")

    migration_path = Path(__file__).parents[2] / "alembic/versions/query_perf_pg_0036.py"
    spec = importlib.util.spec_from_file_location("query_perf_pg_0036", migration_path)
    migration = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(migration)

    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                schema = "face_pg0036_test_" + uuid4().hex[:8]
                conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
                conn.exec_driver_sql(
                    "CREATE TABLE face_identities ("
                    "id uuid PRIMARY KEY, owner_id uuid, is_deleted boolean DEFAULT false, "
                    "is_hidden boolean DEFAULT false, identity_name varchar(500), default_face_id integer)"
                )
                conn.exec_driver_sql(
                    "CREATE TABLE tasks ("
                    "id uuid PRIMARY KEY, type varchar(50) NOT NULL, status varchar(20), "
                    "error text, next_retry_at timestamptz)"
                )
                conn.exec_driver_sql(
                    "CREATE INDEX ix_tasks_pending_error_type ON tasks (type, status) "
                    "WHERE status = 'pending' AND error IS NOT NULL"
                )
                with Operations.context(MigrationContext.configure(conn)):
                    migration.upgrade()
                    fi_idx = {
                        idx["name"]: idx["column_names"]
                        for idx in inspect(conn).get_indexes("face_identities", schema=schema)
                    }
                    t_idx = {
                        idx["name"]: idx["column_names"]
                        for idx in inspect(conn).get_indexes("tasks", schema=schema)
                    }
                    assert fi_idx["ix_face_identities_owner_list"] == [
                        "owner_id", "is_deleted", "is_hidden", "identity_name", "default_face_id", "id",
                    ]
                    assert t_idx["ix_tasks_pending_error_type"] == ["type", "status", "error", "next_retry_at"]

                    migration.downgrade()
                    restored_t = {
                        idx["name"]: idx["column_names"]
                        for idx in inspect(conn).get_indexes("tasks", schema=schema)
                    }
                    assert restored_t["ix_tasks_pending_error_type"] == ["type", "status"]
            finally:
                tx.rollback()
    finally:
        engine.dispose()

