"""Nightly watch 2026-12-15 - Windows legacy drive-letter mount upgrade (#617).

REQ-324 fixed a false "external gallery went offline" report: on Windows a
gallery mounted at a bare drive letter (``D:\\``) is later reported by
``os.listvolumes()`` as a Volume GUID (``\\\\?\\volume{...}``).  The state
file still stores the old bare drive identity, so a naive identity comparison
marks the mount as unavailable forever.

``app/service/gallery_availability.py`` grew the helpers
``is_windows_drive_root_device`` / ``is_windows_volume_guid`` /
``is_legacy_windows_drive_mount`` / ``mount_matches`` for that upgrade, but no
unit test asserted them directly; only the surrounding gallery-watch flow was
covered.  These tests pin the helper semantics (including the negative
branches) and the ``unavailable_mounts`` outcome.

``app/service/tasks/scan.py::_within_roots`` gained a ``commonpath``
``ValueError`` guard for the same cross-platform path-prefix comparison
(REQ-324 follow-up); that guard is exercised here too.

Everything here is offline and platform independent: only string/``os.path``
semantics are used, no filesystem or service access.
"""

from __future__ import annotations

import os

import pytest

from app.service import gallery_availability
from app.service.tasks import scan as scan_module

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]

DRIVE_KEY = "D:\\"
VOLUME_GUID = "\\\\?\\volume{01234567-89ab-cdef-0123-456789abcdef}"


@pytest.mark.parametrize("mount_key,device,expected", [
    ("D:\\", "D:", True),
    ("d:\\", "D:\\", True),
    ("D:\\", "d:/", True),
    ("D:\\", "D", False),
    ("D:\\", "DD:", False),
    ("D:\\", 42, False),
    ("D:", "D:", False),
    ("D:\\nas", "D:", False),
    ("\\\\?\\volume{guid}", "\\\\?\\volume{guid}", False),
    ("1:\\", "1:", False),
])
def test_is_windows_drive_root_device_detects_bare_drive_placeholders(mount_key, device, expected):
    assert gallery_availability.is_windows_drive_root_device(mount_key, device) is expected


@pytest.mark.parametrize("device,expected", [
    (VOLUME_GUID, True),
    ("\\\\?\\VOLUME{0123}", True),
    ("\\\\server\\share", False),
    ("D:", False),
    (None, False),
])
def test_is_windows_volume_guid_only_matches_volume_guids(device, expected):
    assert gallery_availability.is_windows_volume_guid(device) is expected


@pytest.mark.parametrize("mount_key,expected_identity,current_identity,expected", [
    # The bare drive entry upgraded to a Volume GUID of the same filesystem.
    (DRIVE_KEY, ["D:", "NTFS"], [VOLUME_GUID, "NTFS"], True),
    # Filesystem type changed -> a genuinely different volume.
    (DRIVE_KEY, ["D:", "NTFS"], [VOLUME_GUID, "exFAT"], False),
    # Filesystem unknown on either side -> still a legacy upgrade.
    (DRIVE_KEY, ["D:", ""], [VOLUME_GUID, "NTFS"], True),
    (DRIVE_KEY, ["D:", "NTFS"], [VOLUME_GUID, ""], True),
    # Current identity is not a Volume GUID -> not a legacy upgrade.
    (DRIVE_KEY, ["D:", "NTFS"], ["E:", "NTFS"], False),
    # The mount key is not a drive root -> not a legacy upgrade.
    ("D:\\nas", ["D:", "NTFS"], [VOLUME_GUID, "NTFS"], False),
    # Malformed identities are rejected.
    (DRIVE_KEY, "D:", [VOLUME_GUID, "NTFS"], False),
    (DRIVE_KEY, ["D:"], [VOLUME_GUID, "NTFS"], False),
    (DRIVE_KEY, ["D:", "NTFS"], VOLUME_GUID, False),
    (DRIVE_KEY, ["D:", "NTFS"], [VOLUME_GUID, "NTFS", "extra"], False),
])
def test_is_legacy_windows_drive_mount_requires_a_volume_guid_upgrade(mount_key, expected_identity, current_identity, expected):
    assert gallery_availability.is_legacy_windows_drive_mount(
        mount_key, expected_identity, current_identity,
    ) is expected


def test_mount_matches_accepts_identical_and_upgraded_identities():
    assert gallery_availability.mount_matches(DRIVE_KEY, ["D:", "NTFS"], ["D:", "NTFS"]) is True
    assert gallery_availability.mount_matches(DRIVE_KEY, ["D:", "NTFS"], [VOLUME_GUID, "NTFS"]) is True
    # A missing mount is never a match.
    assert gallery_availability.mount_matches(DRIVE_KEY, ["D:", "NTFS"], None) is False
    # A different volume on the same drive letter is not a match.
    assert gallery_availability.mount_matches(DRIVE_KEY, ["D:", "NTFS"], ["D:", "exFAT"]) is False


def test_unavailable_mounts_ignores_the_drive_letter_to_volume_guid_upgrade(tmp_path):
    root = str(tmp_path / "gallery")
    expected = {DRIVE_KEY: ["D:", "NTFS"]}
    upgraded = {DRIVE_KEY: [VOLUME_GUID, "NTFS"]}
    # The upgraded Volume GUID identity still counts as the same mount.
    assert gallery_availability.unavailable_mounts(root, expected, upgraded) == set()
    # A different filesystem behind the same drive letter is a real outage.
    assert gallery_availability.unavailable_mounts(root, expected, {DRIVE_KEY: [VOLUME_GUID, "exFAT"]}) == {DRIVE_KEY}
    # A completely missing mount stays unavailable.
    assert gallery_availability.unavailable_mounts(root, expected, {}) == {DRIVE_KEY}


def test_unavailable_mounts_still_reports_a_vanished_drive_root(tmp_path):
    root = gallery_availability.gallery_path_key(str(tmp_path / "gallery"))
    parent = gallery_availability.gallery_path_key(str(tmp_path))
    expected = {parent: ["D:", "NTFS"]}
    assert gallery_availability.unavailable_mounts(str(tmp_path / "gallery"), expected, {}) == {root}


def test_within_roots_skips_roots_that_raise_commonpath_value_error(monkeypatch):
    calls = []

    def _boom(paths):
        calls.append(paths)
        raise ValueError("paths do not have the same drive")

    monkeypatch.setattr(scan_module.os.path, "commonpath", _boom)
    monkeypatch.setattr(scan_module.os.path, "splitdrive", lambda path: ("C:", ""))
    # A ValueError must be swallowed instead of aborting the scan.
    assert scan_module._within_roots("C:\\gallery\\photo.jpg", ["C:\\gallery"]) is False
    assert calls == [["C:\\gallery", "C:\\gallery\\photo.jpg"]]


def test_within_roots_accepts_a_contained_path(monkeypatch):
    monkeypatch.setattr(scan_module.os.path, "splitdrive", lambda path: (path[0] + ":", ""))
    monkeypatch.setattr(scan_module.os.path, "commonpath", lambda paths: paths[0])
    assert scan_module._within_roots("C:\\gallery\\photo.jpg", ["C:\\gallery"]) is True
    assert scan_module._within_roots("C:\\gallery\\photo.jpg", ["D:\\gallery"]) is False

