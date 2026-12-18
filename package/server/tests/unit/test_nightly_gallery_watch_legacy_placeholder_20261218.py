"""Nightly watch 2026-12-18 - legacy mount placeholder handling in gallery watch.

REQ-324 (#617) added ``is_legacy_windows_drive_mount`` so a Windows gallery
rooted at a bare drive letter can survive the upgrade to a Volume GUID, and
#621 hardened the mount evidence bookkeeping in ``app/service/tasks/scan.py``.
``app/service/gallery_watch.py::refresh`` uses the same helper in two places
that had no direct unit coverage:

* the ``legacy_parent`` branch - a saved legacy placeholder must not be
  treated as a plain reconnect after the device number changed, so the watch
  stays offline until the indexed files actually reappear;
* the ``upgraded_legacy_mounts`` branch - once the placeholder is upgraded the
  refreshed state must remember the *new* identity instead of the stale one.

Only the mount bookkeeping is exercised here.  The Windows specific key
semantics are stubbed and the separate availability check is disabled, so the
tests are platform independent and focus on the identity bookkeeping.
"""

from __future__ import annotations

import os

import pytest

from app.service import gallery_availability
from app.service import gallery_watch as watcher

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]

OLD_DEVICE = "D:"
NEW_DEVICE = "\\\\?\\volume{01234567-89ab-cdef-0123-456789abcdef}"


@pytest.fixture(autouse=True)
def no_unavailable_mount_check(monkeypatch):
    """The mount availability check is covered elsewhere; isolate it here."""
    monkeypatch.setattr(watcher, "unavailable_mounts", lambda root, expected, current: set())


@pytest.fixture
def gallery_root(tmp_path):
    root = tmp_path / "gallery"
    root.mkdir()
    return root


def _legacy_stub(mount_key):
    """Pretend ``mount_key`` is a legacy Windows drive placeholder."""

    def _stub(mount_key_arg, expected_identity, current_identity):
        if mount_key_arg != mount_key:
            return False
        if not isinstance(expected_identity, (list, tuple)) or len(expected_identity) != 2:
            return False
        if not isinstance(current_identity, (list, tuple)) or len(current_identity) != 2:
            return False
        return expected_identity[0] != current_identity[0]

    return _stub


def test_legacy_placeholder_is_not_treated_as_a_plain_reconnect(gallery_root, monkeypatch):
    """A legacy placeholder with a changed device number must not reconnect silently."""
    parent_key = gallery_availability.gallery_path_key(str(gallery_root.parent))
    monkeypatch.setattr(watcher, "directory_identity", lambda path: (2, 100))
    monkeypatch.setattr(watcher, "is_legacy_windows_drive_mount", _legacy_stub(parent_key))

    watch = watcher.GalleryWatch(str(gallery_root))
    watch.state = {
        "identity": [1, 100],
        "mounts": {parent_key: [OLD_DEVICE, "nfs"]},
        "unverified": [],
    }
    watch.refresh(100.0, {parent_key: [NEW_DEVICE, "nfs"]}, gallery_root.parent / "state.json", lambda: [])

    # The saved placeholder is not a reconnect, so the watch reports offline
    # and keeps the previous state instead of overwriting the mount record.
    assert watch.online is False
    assert watch.state["mounts"] == {parent_key: [OLD_DEVICE, "nfs"]}


def test_same_mount_without_legacy_placeholder_reconnects(gallery_root, monkeypatch):
    """Control case: without the legacy placeholder the same mount reconnects."""
    parent_key = gallery_availability.gallery_path_key(str(gallery_root.parent))
    monkeypatch.setattr(watcher, "directory_identity", lambda path: (2, 100))
    monkeypatch.setattr(watcher, "is_legacy_windows_drive_mount", lambda *args: False)

    watch = watcher.GalleryWatch(str(gallery_root))
    watch.state = {
        "identity": [1, 100],
        "mounts": {parent_key: [OLD_DEVICE, "nfs"]},
        "unverified": [],
    }
    watch.refresh(100.0, {parent_key: [NEW_DEVICE, "nfs"]}, gallery_root.parent / "state.json", lambda: [])

    assert watch.online is True
    assert watch.identity == (2, 100)


def test_legacy_placeholder_is_accepted_once_indexed_files_reappear(gallery_root, monkeypatch):
    """A legacy placeholder may be replaced when the indexed files are back."""
    parent_key = gallery_availability.gallery_path_key(str(gallery_root.parent))
    indexed = gallery_root / "photo.jpg"
    indexed.write_bytes(b"x")
    indexed_key = gallery_availability.gallery_path_key(str(indexed))
    monkeypatch.setattr(watcher, "directory_identity", lambda path: (2, 100))
    monkeypatch.setattr(watcher, "is_legacy_windows_drive_mount", _legacy_stub(parent_key))

    watch = watcher.GalleryWatch(str(gallery_root))
    watch.state = {
        "identity": [1, 100],
        "mounts": {parent_key: [OLD_DEVICE, "nfs"]},
        "unverified": [indexed_key],
    }
    watch.refresh(100.0, {parent_key: [NEW_DEVICE, "nfs"]}, gallery_root.parent / "state.json", lambda: [])

    assert watch.online is True
    assert watch.state["unverified"] == []
    assert watch.dirty == {os.path.abspath(str(gallery_root))}


def test_upgraded_legacy_mount_is_stored_with_the_new_identity(gallery_root, monkeypatch):
    """The refreshed state must remember the upgraded identity of a legacy mount."""
    parent_key = gallery_availability.gallery_path_key(str(gallery_root.parent))
    monkeypatch.setattr(watcher, "directory_identity", lambda path: (2, 100))
    monkeypatch.setattr(watcher, "is_legacy_windows_drive_mount", _legacy_stub(parent_key))

    watch = watcher.GalleryWatch(str(gallery_root))
    watch.state = {
        "identity": [2, 100],
        "mounts": {parent_key: [OLD_DEVICE, "nfs"]},
        "unverified": [],
    }
    watch.refresh(100.0, {parent_key: [NEW_DEVICE, "nfs"]}, gallery_root.parent / "state.json", lambda: [])

    assert watch.online is True
    # The upgraded identity wins over the stale expected one.
    assert watch.state["mounts"][parent_key] == [NEW_DEVICE, "nfs"]
    # The upgrade itself schedules a rescan of the gallery.
    assert watch.dirty == {os.path.abspath(str(gallery_root))}
    # The refreshed state is persisted so the next start does not see the old identity.
    saved = gallery_availability.load_gallery_state(gallery_root.parent / "state.json")
    assert saved["mounts"][parent_key] == [NEW_DEVICE, "nfs"]


def test_mount_without_legacy_upgrade_keeps_the_expected_identity(gallery_root, monkeypatch):
    """Control case: without an upgrade the previously expected identity is kept."""
    parent_key = gallery_availability.gallery_path_key(str(gallery_root.parent))
    monkeypatch.setattr(watcher, "directory_identity", lambda path: (2, 100))
    monkeypatch.setattr(watcher, "is_legacy_windows_drive_mount", lambda *args: False)

    watch = watcher.GalleryWatch(str(gallery_root))
    watch.state = {
        "identity": [2, 100],
        "mounts": {parent_key: [OLD_DEVICE, "nfs"]},
        "unverified": [],
    }
    watch.refresh(100.0, {parent_key: [NEW_DEVICE, "nfs"]}, gallery_root.parent / "state.json", lambda: [])

    assert watch.online is True
    assert watch.state["mounts"][parent_key] == [OLD_DEVICE, "nfs"]
