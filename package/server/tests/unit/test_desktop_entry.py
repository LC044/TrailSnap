"""Fast-path checks for the frozen desktop sidecar bootstrap."""

import os
import errno
import json
import socket
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

import desktop_entry


@pytest.mark.smoke
@pytest.mark.module_system
def test_desktop_listener_reports_occupied_port(tmp_path, monkeypatch):
    monkeypatch.setenv('TS_DATA_DIR', str(tmp_path))
    with desktop_entry._bind_desktop_listener(0) as occupied:
        port = occupied.getsockname()[1]
        with pytest.raises(OSError):
            desktop_entry._bind_desktop_listener(port)
        error = json.loads((tmp_path / 'startup-error.json').read_text(encoding='utf-8'))
        assert error['code'] == 'port_bind_failed'
        assert error['port'] == port
        assert '占用' in error['message'] or '拒绝访问' in error['message']


@pytest.mark.smoke
@pytest.mark.module_system
@pytest.mark.parametrize('error,code', [(PermissionError(errno.EACCES, 'denied'), 'port_bind_failed'),
                                       (OSError(errno.ENOBUFS, 'resources'), 'port_listener_failed')])
def test_desktop_listener_classifies_errors_and_closes_socket(tmp_path, monkeypatch, error, code):
    from unittest.mock import Mock
    monkeypatch.setenv('TS_DATA_DIR', str(tmp_path))
    listener = Mock()
    listener.bind.side_effect = error
    monkeypatch.setattr(socket, 'socket', lambda *args: listener)
    with pytest.raises(OSError):
        desktop_entry._bind_desktop_listener(2688)
    listener.close.assert_called_once()
    result = json.loads((tmp_path / 'startup-error.json').read_text(encoding='utf-8'))
    assert result['code'] == code
    if isinstance(error, PermissionError):
        assert '保留端口' in result['message']


@pytest.mark.smoke
@pytest.mark.module_system
def test_desktop_startup_does_not_import_optional_processing_dependencies(tmp_path):
    # A fresh interpreter is essential: other tests may already import NumPy,
    # PostgreSQL types or LLM clients before this test is collected.
    environment = {
        **os.environ,
        "TS_DESKTOP": "1",
        "TS_DATA_DIR": str(tmp_path),
        "TS_DB_URL": f"sqlite:///{(tmp_path / 'trailsnap.sqlite').as_posix()}",
        "RAILWAY_DB_URL": f"sqlite:///{(tmp_path / 'railway.sqlite').as_posix()}",
    }
    result = subprocess.run(
        [sys.executable, "-c", """
import sys
import main
optional = ('numpy', 'cv2', 'pgvector', 'langchain_core', 'zeroconf', 'mcp', 'openai', 'scipy', 'sklearn')
loaded = [name for name in optional if name in sys.modules]
assert not loaded, f'Optional dependencies loaded during desktop startup: {loaded}'
assert '/auth/desktop-session' in main.app.openapi()['paths']
"""],
        cwd=Path(__file__).resolve().parents[2],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_database_is_current_for_bundled_schema(tmp_path):
    database = tmp_path / "trailsnap.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        connection.execute(
            "INSERT INTO alembic_version(version_num) VALUES (?)",
            (desktop_entry.DESKTOP_SCHEMA_REVISION,),
        )

    assert desktop_entry._database_is_current(database) is True


def test_database_is_current_rejects_missing_or_old_schema(tmp_path):
    assert desktop_entry._database_is_current(tmp_path / "missing.sqlite") is False

    database = tmp_path / "old.sqlite"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        connection.execute("INSERT INTO alembic_version(version_num) VALUES ('sqlite_0004')")

    assert desktop_entry._database_is_current(database) is False


def test_desktop_sidecar_accepts_frontend_api_prefix():
    app = FastAPI()

    @app.get("/health-check")
    def health_check():
        return {"status": "ok"}

    desktop_entry._apply_desktop_api_prefix(app)
    client = TestClient(app)

    assert client.get("/api/health-check").status_code == 200
    assert client.get("/health-check").status_code == 200


@pytest.mark.smoke
@pytest.mark.module_system
def test_desktop_session_returns_embedded_user_profile_and_Ensure_history_seed_skips_warm_projection(tmp_path, monkeypatch):
    monkeypatch.setenv("TS_DESKTOP", "1")
    monkeypatch.setenv("TS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TS_DESKTOP_SESSION_SECRET", "boot-secret")
    monkeypatch.setenv("RAILWAY_DB_URL", "sqlite:///:memory:")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.api import auth as auth_api
    from app.db.base import Base
    from railway import history_seed, history_sync
    from railway.db import session as railway_session
    from railway.db.models.models import Base as RailwayBase, Station
    engine = create_engine(f"sqlite:///{(tmp_path / 'auth.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    try:
        with Session() as db:
            resp = auth_api.create_desktop_session(db=db, desktop_secret="boot-secret")
        assert resp.code == 0
        assert resp.data["access_token"]
        assert resp.data["user"] is not None
        assert resp.data["user"].username == "desktop-admin"
    finally:
        engine.dispose()

    rail_engine = create_engine(f"sqlite:///{(tmp_path / 'rail.sqlite').as_posix()}")
    RailwayBase.metadata.create_all(rail_engine)
    RailSession = sessionmaker(bind=rail_engine)
    monkeypatch.setattr(railway_session, "SessionLocal", RailSession)
    try:
        class _FakeCache:
            def __init__(self):
                self._proj = 5

            def projected_sequence(self):
                return self._proj

            def mark_projected(self, seq):
                self._proj = seq

        fake_cache = _FakeCache()
        calls = []
        monkeypatch.setattr(history_seed, "HistoryCache", lambda: fake_cache)
        monkeypatch.setattr(history_seed, "import_history_seed", lambda _c: {"sequence": 5})
        monkeypatch.setattr(history_sync, "project_stations", lambda **kw: calls.append(True))

        # 1) Empty relational DB -> must project even when cache.projected_sequence() == 5
        history_seed.ensure_history_seed()
        assert len(calls) == 1

        # 2) Relational DB already populated and sequence unchanged -> 0 projections on warm launch!
        with RailSession() as rdb:
            rdb.add(Station(telecode="BJP", station_name="北京", station_pinyin="beijing", station_py="bj", city="北京"))
            rdb.commit()
        history_seed.ensure_history_seed()
        assert len(calls) == 1
    finally:
        rail_engine.dispose()
