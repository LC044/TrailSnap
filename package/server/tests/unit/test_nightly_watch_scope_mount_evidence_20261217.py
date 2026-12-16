"""Nightly watch 2026-12-17 - watch scope mount evidence branches (REQ-324 follow-up).

REQ-324 / #617 reworked the external-gallery reconciliation so that a scan
never removes indexed records while the underlying mount is missing or its
identity changed.  Two branches of ``app/service/tasks/scan.py`` were still
without a direct assertion:

* ``_scan_for_user`` treats a watch scope persisted by an *older* server
  (no ``mounts`` key in the scope payload) as lacking mount evidence, so
  every already indexed path is treated as unverified and no record is
  deleted.  A scope that does carry ``mounts`` keeps the normal behaviour
  and still removes stale records.
* A mount that disappears *after* the directory enumeration but *before* the
  reconciliation pass must keep its indexed records and must not queue new
  imports for that subtree, while the rest of the gallery is reconciled
  normally.

The tests below use a real SQLite session and a real temporary directory, the
same way ``test_gallery_reconciliation.py`` exercises the surrounding flow.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config_manager import config_manager
from app.db.models.photo import FileType, Photo
from app.db.models.task import Task, TaskType
from app.db.models.user import User
from app.service import gallery_sync
from app.service.gallery_availability import directory_identity
from app.service.tasks.scan import ScanFolderStrategy

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture
def library(face_sqlite_session, tmp_path, monkeypatch):
    db = face_sqlite_session
    db.connection().exec_driver_sql('PRAGMA foreign_keys=ON')
    root = tmp_path / 'family'
    root.mkdir()
    sibling = tmp_path / 'family2'
    sibling.mkdir()
    user = User(id=uuid4(), username=str(uuid4()), settings={
        'storage': {'external_directories': [str(root), str(sibling)],
                    'photo_storage_path': str(tmp_path / 'managed')},
        'filter': {'enable': False},
    })
    db.add(user)
    db.commit()
    monkeypatch.setattr('app.service.user_storage.write_user_config', lambda *args: None)
    monkeypatch.setattr('app.service.storage.delete_thumbnails', lambda *args: None)
    config_manager._user_cache.clear()
    yield db, user, root, sibling
    config_manager._user_cache.clear()


def photo(db, user, path):
    row = Photo(id=uuid4(), owner_id=user.id, file_path=str(path), filename=path.name,
                file_type=FileType.image, photo_time=datetime.now())
    db.add(row)
    db.commit()
    return row


def worker():
    return SimpleNamespace(scan_status={'message': '', 'total_files': 0, 'deleted': 0, 'added': 0, 'processed_files': 0})


def watched_scan(db, user, root, folders, identity, *, mounts=None, unverified=(), include_mounts=True):
    """Run a watched gallery scan, optionally with the legacy scope shape."""
    scope = {'root': str(root), 'identity': list(identity), 'unverified': list(unverified)}
    if include_mounts:
        # A scope written by the current server always carries mount evidence.
        scope['mounts'] = mounts or {}
    scopes = {str(folder): dict(scope) for folder in folders}
    task = SimpleNamespace(payload={'user_id': str(user.id), 'scan_roots': list(scopes), 'watch_scopes': scopes})
    return asyncio.run(ScanFolderStrategy().process(worker(), task, db))


@pytest.mark.parametrize('include_mounts,expected_deleted', [(True, 1), (False, 0)])
def test_watched_scan_mount_evidence_decides_whether_stale_records_are_removed(
    library, include_mounts, expected_deleted,
):
    """A scope without mount evidence must not delete any indexed record."""
    db, user, root, _ = library
    (root / 'added.jpg').write_bytes(b'new')
    stale_id = photo(db, user, root / 'stale.jpg').id

    result = watched_scan(
        db, user, root, [root], directory_identity(str(root)), include_mounts=include_mounts,
    )

    assert result['deleted_files'] == expected_deleted
    db.expire_all()
    assert (db.get(Photo, stale_id) is None) is (expected_deleted == 1)
    # New files are imported either way; missing mount evidence only protects
    # the already indexed records.
    assert result['new_files'] == 1
    queued = db.query(Task).filter(Task.type == TaskType.PROCESS_BASIC).all()
    assert [task.payload['file_path'] for task in queued] == [str(root / 'added.jpg')]


def test_watched_scan_keeps_records_when_mount_disappears_before_reconciliation(library, monkeypatch):
    """A mount that vanishes mid-scan keeps its records and queues nothing for it."""
    from app.service.tasks import scan as scanner

    db, user, root, _ = library
    child = root / 'mount'
    child.mkdir()
    (child / 'added.jpg').write_bytes(b'new')
    (root / 'added.jpg').write_bytes(b'new')
    child_stale_id = photo(db, user, child / 'stale.jpg').id
    root_stale_id = photo(db, user, root / 'stale.jpg').id
    mount_key = gallery_sync.path_key(str(child))
    mounts = {mount_key: ['nas:/gallery', 'nfs']}
    # The mount is visible while the directories are enumerated and gone when
    # the reconciliation pass re-checks the mount inventory.
    observations = iter([mounts, {}])
    monkeypatch.setattr(scanner, 'mount_inventory', lambda: next(observations))

    result = watched_scan(
        db, user, root, [root], directory_identity(str(root)), mounts=mounts,
    )

    assert result['new_files'] == 1
    assert result['deleted_files'] == 1
    skipped = result['skipped_roots']
    assert mount_key in {item['path'] for item in skipped}
    assert {item['reason'] for item in skipped} == {'registered gallery mount is unavailable'}
    db.expire_all()
    # The vanished mount keeps its records, the healthy part is reconciled.
    assert db.get(Photo, child_stale_id) is not None
    assert db.get(Photo, root_stale_id) is None
    queued = db.query(Task).filter(Task.type == TaskType.PROCESS_BASIC).all()
    assert [task.payload['file_path'] for task in queued] == [str(root / 'added.jpg')]
