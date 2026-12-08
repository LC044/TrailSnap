"""Regression coverage for offline desktop library relocation."""

import json
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app.utils.desktop_data_migration import MARKER, migrate_data_directory, rebase_value

pytestmark = pytest.mark.smoke


def library(root):
    (root / "data/users/u/thumbnails").mkdir(parents=True)
    (root / "data/users/u/thumbnails/photo.jpg").write_bytes(b"thumbnail")
    (root / "models").mkdir()
    (root / "models/model.bin").write_bytes(b"model")
    (root / "runtime/llama.cpp").mkdir(parents=True)
    (root / "runtime/llama.cpp/llama-server.exe").write_bytes(b"runtime")
    (root / "ai-config.json").write_text(json.dumps({"model": str(root / "models/model.bin")}), encoding="utf-8")
    database = root / "data/trailsnap.sqlite"
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript('CREATE TABLE photos (id TEXT PRIMARY KEY, file_path TEXT); CREATE TABLE users (id TEXT PRIMARY KEY, settings JSON); CREATE TABLE system_state (key TEXT PRIMARY KEY, value TEXT);')
        db.executemany("INSERT INTO photos VALUES (?, ?)", [
            ("local", str(root / "data/users/u/uploads/photo.jpg")),
            ("external", str(root.parent / "external/photo.jpg")),
            ("similar", str(root.with_name(root.name + "-other") / "photo.jpg")),
        ])
        db.execute("INSERT INTO users VALUES ('u', ?)", (json.dumps({"storage": {"storage_path": str(root / "data"), "external_directories": [str(root.parent / "external")]}}),))
        db.execute("INSERT INTO system_state VALUES ('paths', ?)", (json.dumps({"paths": [str(root / "models")]}),))
        db.execute("INSERT INTO system_state VALUES ('plain', 'not json')")
    return database


def test_migration_rebases_managed_paths_and_preserves_original_and_external_files(tmp_path):
    source, target = tmp_path / "旧数据", tmp_path / "新数据"
    database = library(source)
    original = database.read_bytes()
    migrate_data_directory(source, target)
    assert database.read_bytes() == original
    assert (target / "data/users/u/thumbnails/photo.jpg").read_bytes() == b"thumbnail"
    assert (target / "models/model.bin").read_bytes() == b"model"
    assert (target / "runtime/llama.cpp/llama-server.exe").read_bytes() == b"runtime"
    with closing(sqlite3.connect(target / "data/trailsnap.sqlite")) as db:
        paths = dict(db.execute("SELECT id, file_path FROM photos"))
        assert paths["local"] == str(target / "data/users/u/uploads/photo.jpg")
        assert paths["external"] == str(tmp_path / "external/photo.jpg")
        assert paths["similar"] == str(source.with_name(source.name + "-other") / "photo.jpg")
        settings = json.loads(db.execute("SELECT settings FROM users").fetchone()[0])
        assert settings["storage"]["storage_path"] == str(target / "data")
        assert settings["storage"]["external_directories"] == [str(tmp_path / "external")]
        assert json.loads(db.execute("SELECT value FROM system_state WHERE key='paths'").fetchone()[0])["paths"] == [str(target / "models")]
    assert json.loads((target / "ai-config.json").read_text(encoding="utf-8"))["model"] == str(target / "models/model.bin")
    # Retry after a crash between publishing the directory and saving launcher config.
    migrate_data_directory(source, target)


@pytest.mark.parametrize("relation", ["same", "child", "parent"])
def test_migration_rejects_overlapping_paths(tmp_path, relation):
    source = tmp_path / "source"
    library(source)
    target = {"same": source, "child": source / "child", "parent": tmp_path}[relation]
    with pytest.raises(ValueError, match="互相包含"):
        migrate_data_directory(source, target)


def test_nonempty_destination_is_never_overwritten(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    library(source)
    target.mkdir()
    (target / "keep.txt").write_text("keep")
    with pytest.raises(ValueError, match="空文件夹"):
        migrate_data_directory(source, target)
    assert (target / "keep.txt").read_text() == "keep"


def test_corrupt_database_rolls_back_without_publishing_copy(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    database = library(source)
    database.write_bytes(b"corrupt database")
    target.mkdir()
    with pytest.raises(sqlite3.DatabaseError):
        migrate_data_directory(source, target)
    assert database.read_bytes() == b"corrupt database"
    assert list(target.iterdir()) == []
    assert not list(tmp_path.glob(".trailsnap-migration-*"))


def test_insufficient_disk_space_leaves_original_untouched(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    library(source)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(100, 100, 0))
    with pytest.raises(ValueError, match="空间不足"):
        migrate_data_directory(source, target)
    assert (source / "models/model.bin").read_bytes() == b"model"
    assert not target.exists()


def test_wal_database_is_recovered_and_rebased(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    database = library(source)
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("INSERT INTO photos VALUES ('wal', ?)", (str(source / "data/wal.jpg"),))
        connection.commit()
        assert database.with_name(database.name + "-wal").exists()
        migrate_data_directory(source, target)
        with closing(sqlite3.connect(target / "data/trailsnap.sqlite")) as db:
            assert db.execute("SELECT file_path FROM photos WHERE id='wal'").fetchone()[0] == str(target / "data/wal.jpg")
    finally:
        connection.close()


def test_rebase_handles_slashes_and_path_boundaries(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    assert rebase_value((source / "photo.jpg").as_posix(), source, target) == str(target / "photo.jpg")
    assert rebase_value(str(source) + "-other/photo.jpg", source, target) == str(source) + "-other/photo.jpg"


def test_frozen_entry_cli_migrates_without_starting_server(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    library(source)
    entry = Path(__file__).resolve().parents[2] / "desktop_entry.py"
    result = subprocess.run(
        [sys.executable, str(entry), "--migrate-data", str(source), str(target), "--parent-pid", str(os.getpid())],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 0, result.stderr
    assert (target / MARKER).is_file()
    assert not (target / "data/desktop_session.secret").exists()


def test_unreadable_source_directory_does_not_publish_incomplete_copy(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    library(source)
    def denied_walk(root, *, onerror):
        onerror(PermissionError("unreadable source"))
        yield
    monkeypatch.setattr(os, "walk", denied_walk)
    with pytest.raises(PermissionError, match="unreadable"):
        migrate_data_directory(source, target)
    assert not target.exists()


def test_active_old_sidecar_prevents_migration(tmp_path, monkeypatch):
    import psutil
    from app.utils import desktop_data_migration as migration

    source, target = tmp_path / "source", tmp_path / "target"
    library(source)
    clock = iter([0, 6])
    monkeypatch.setattr(migration, "time", SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _: None))
    process = SimpleNamespace(info={"pid": 99999999, "name": "trailsnap-server.exe", "cwd": str(source / "data")})
    monkeypatch.setattr(psutil, "process_iter", lambda _: [process])
    with pytest.raises(ValueError, match="后台服务"):
        migrate_data_directory(source, target)
    assert not target.exists()


def test_rejects_smb_and_network_mounts_without_creating_target(tmp_path, monkeypatch):
    import psutil
    from app.utils import desktop_data_migration as migration

    assert migration.classify_network_filesystem("smbfs") == "SMB 网络共享盘"
    assert migration.classify_network_filesystem("cifs") == "SMB 网络共享盘"
    assert migration.classify_network_filesystem("nfs4") == "NFS 网络共享盘"
    assert migration.classify_network_filesystem("apfs") is None
    assert migration.classify_network_filesystem("exfat") is None

    source = tmp_path / "source"
    smb_mount = tmp_path / "smb_mount"
    smb_mount.mkdir()
    target = smb_mount / "TrailSnap库"
    library(source)
    monkeypatch.setattr(
        psutil,
        "disk_partitions",
        lambda all=False: [
            SimpleNamespace(device="//nas/photos", mountpoint=str(smb_mount.resolve()), fstype="smbfs", opts="rw"),
            SimpleNamespace(device="/dev/disk0", mountpoint=str(tmp_path.resolve()), fstype="apfs", opts="rw,local"),
        ],
    )
    with pytest.raises(ValueError, match="SMB 网络共享盘.*照片目录"):
        migrate_data_directory(source, target)
    assert not target.exists()
    assert not list(smb_mount.glob(".trailsnap-migration-*"))


def test_rewrites_wal_database_on_local_temp_without_opening_sqlite_on_target(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "external_ssd" / "target"
    database = library(source)
    conn = sqlite3.connect(database)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("INSERT INTO photos VALUES ('wal2', ?)", (str(source / "data/wal2.jpg"),))
        conn.commit()
    finally:
        conn.close()

    real_connect = sqlite3.connect
    opened_paths = []

    def guarded_connect(db_arg, *args, **kwargs):
        opened_paths.append(Path(db_arg).resolve())
        return real_connect(db_arg, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", guarded_connect)
    migrate_data_directory(source, target)

    external_root = (tmp_path / "external_ssd").resolve()
    assert opened_paths, "expected local database preparation to open sqlite"
    assert all(not p.is_relative_to(external_root) for p in opened_paths), opened_paths
    assert not (target / "data/trailsnap.sqlite-wal").exists()
    assert not (target / "data/trailsnap.sqlite-shm").exists()
    with closing(real_connect(target / "data/trailsnap.sqlite")) as db:
        row = db.execute("SELECT file_path FROM photos WHERE id='wal2'").fetchone()
        assert row == (str(target / "data/wal2.jpg"),)


def test_copystat_enotsup_falls_back_cleanly_on_external_filesystem(tmp_path, monkeypatch):
    import errno

    source, target = tmp_path / "source", tmp_path / "target"
    library(source)

    def enotsup_copystat(_src, _dst):
        raise OSError(errno.ENOTSUP, "Operation not supported")

    monkeypatch.setattr(shutil, "copystat", enotsup_copystat)
    migrate_data_directory(source, target, checkpoint=lambda: None)
    assert (target / "models/model.bin").read_bytes() == b"model"


def test_cli_emits_progress_writes_migration_log_and_cleans_staging_on_interrupt(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    library(source)
    entry = Path(__file__).resolve().parents[2] / "desktop_entry.py"
    result = subprocess.run(
        [sys.executable, str(entry), "--migrate-data", str(source), str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "TS_MIGRATION_PROGRESS": "1"},
    )
    assert result.returncode == 0, result.stderr
    progress_events = [
        json.loads(line)
        for line in result.stderr.splitlines()
        if line.startswith("{") and json.loads(line).get("migrationProgress") is True
    ]
    assert any(event["stage"] == "copying" for event in progress_events)
    assert any(event.get("staging") for event in progress_events)
    log_text = (source / "logs/migration.log").read_text(encoding="utf-8")
    assert "开始迁移数据目录" in log_text
    assert "数据目录迁移完成" in log_text

    # Verify interrupted checkpoint cleans up hidden staging folder on target parent.
    interrupted_target = tmp_path / "interrupted_target"

    class _Cancel(Exception):
        pass

    seen_staging = []
    with pytest.raises(_Cancel):
        migrate_data_directory(
            source,
            interrupted_target,
            staging_callback=lambda p: seen_staging.append(p),
            progress=lambda _done, _total: (_ for _ in ()).throw(_Cancel()),
        )
    assert seen_staging and not seen_staging[0].exists()
    assert not interrupted_target.exists()
