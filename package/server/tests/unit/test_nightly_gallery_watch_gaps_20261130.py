import os
import time
from unittest.mock import MagicMock

import pytest

from app.service import gallery_availability
from app.service import gallery_watch as watcher

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture
def isolated_watch(monkeypatch):
    """Avoid touching the real observer threads and the real session factory."""
    monkeypatch.setattr(watcher, "Observer", MagicMock())
    monkeypatch.setattr(watcher, "PollingObserver", MagicMock())
    db = MagicMock()
    db.__enter__.return_value = db
    monkeypatch.setattr(watcher, "SessionLocal", lambda: db)
    enqueue = MagicMock(return_value=True)
    manager = MagicMock()
    manager.try_enqueue_gallery_scan = enqueue
    monkeypatch.setattr(watcher.TaskManager, "get_instance", lambda: manager)
    return enqueue


def test_flush_skips_watch_when_directory_identity_changed(tmp_path, monkeypatch, isolated_watch):
    enqueue = isolated_watch
    watch = watcher.GalleryWatch(str(tmp_path))
    watch.online = True
    watch.identity = (1, 1)
    watch.state = {"identity": [1, 1], "mounts": {}, "unverified": []}
    watch.mark(str(tmp_path))

    monkeypatch.setattr(watcher, "directory_identity", lambda path: (2, 2))
    service = watcher.ExternalGalleryWatcher()
    service.watches[("owner", os.path.normcase(str(tmp_path)))] = watch
    try:
        service._flush(time.monotonic() + watcher.DEBOUNCE + 1)
        enqueue.assert_not_called()
    finally:
        service.close()


def test_flush_skips_watch_when_identity_is_unreadable(tmp_path, monkeypatch, isolated_watch):
    enqueue = isolated_watch
    watch = watcher.GalleryWatch(str(tmp_path))
    watch.online = True
    watch.identity = (1, 1)
    watch.state = {"identity": [1, 1], "mounts": {}, "unverified": []}
    watch.mark(str(tmp_path))

    def boom(path):
        raise OSError("directory vanished")

    monkeypatch.setattr(watcher, "directory_identity", boom)
    service = watcher.ExternalGalleryWatcher()
    service.watches[("owner", os.path.normcase(str(tmp_path)))] = watch
    try:
        service._flush(time.monotonic() + watcher.DEBOUNCE + 1)
        enqueue.assert_not_called()
    finally:
        service.close()


def test_identity_change_without_reconnect_marks_watch_offline(tmp_path, monkeypatch, isolated_watch):
    identities = [(1, 100)]
    monkeypatch.setattr(watcher, "directory_identity", lambda path: identities[0])
    watch = watcher.GalleryWatch(str(tmp_path))
    watch.refresh(100.0, {}, tmp_path / "state.json", lambda: [])
    assert watch.online is True
    assert watch.state["mounts"] == {}

    identities[0] = (2, 101)
    watch.refresh(200.0, {}, tmp_path / "state.json", lambda: [])
    assert watch.online is False
    assert watch.observer is None


def test_reconnected_mount_keeps_watch_online(tmp_path, monkeypatch, isolated_watch):
    identities = [(1, 100)]
    monkeypatch.setattr(watcher, "directory_identity", lambda path: identities[0])
    root_key = gallery_availability.gallery_path_key(str(tmp_path))
    inventory = {root_key: ["nas:/gallery", "nfs"]}
    watch = watcher.GalleryWatch(str(tmp_path))
    watch.refresh(100.0, inventory, tmp_path / "state.json", lambda: [])
    assert watch.online is True

    identities[0] = (2, 100)
    watch.refresh(200.0, inventory, tmp_path / "state.json", lambda: [])
    assert watch.online is True
    assert watch.identity == (2, 100)


def test_new_child_mount_promotes_indexed_paths_to_unverified(tmp_path, monkeypatch, isolated_watch):
    root = tmp_path / "gallery"
    child = root / "sub"
    child.mkdir(parents=True)
    indexed = child / "missing.jpg"
    watch = watcher.GalleryWatch(str(root))
    watch.refresh(100.0, {}, tmp_path / "state.json", lambda: [])
    assert watch.state["unverified"] == []

    child_key = gallery_availability.gallery_path_key(str(child))
    inventory = {child_key: ["volume-guid", "nfs"]}
    watch.refresh(200.0, inventory, tmp_path / "state.json", lambda: [str(indexed)])
    assert watch.state["unverified"] == [gallery_availability.gallery_path_key(str(indexed))]
    assert watch.dirty == {os.path.abspath(str(root))}
