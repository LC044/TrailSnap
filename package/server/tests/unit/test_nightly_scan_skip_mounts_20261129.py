"""Nightly watch 2026-11-29 - gallery scan skips offline mount points.

``app/service/tasks/scan.py`` gained the ``skip_mounts`` keyword after the
external-gallery auto-sync landed (#528).  A directory that lives on an
offline mount must never be descended into, and a file that is the mount point
itself must never be indexed, otherwise the gallery would index media the user
cannot reach.

Everything here is offline: tmp_path only, no service process.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.service.tasks.scan import scan_directory_recursive

pytestmark = [pytest.mark.smoke, pytest.mark.module_toolbox]


def _touch(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    return str(path)


def test_scan_directory_recursive_skips_a_file_that_is_an_offline_mount(tmp_path):
    # The mount point itself is a file on another volume; it must be ignored.
    keep = _touch(tmp_path / "keep.jpg")
    mount = _touch(tmp_path / "mnt.mount")

    found = scan_directory_recursive(
        str(tmp_path), {".jpg"}, skip_mounts=frozenset({os.path.normcase(mount)})
    )

    assert keep in found
    assert mount not in found


def test_scan_directory_recursive_does_not_descend_into_an_offline_mount(tmp_path):
    # The mount point is a directory: everything below it stays out of the result.
    keep = _touch(tmp_path / "keep.jpg")
    inside = _touch(tmp_path / "mnt" / "video.mp4")

    found = scan_directory_recursive(
        str(tmp_path), {".jpg", ".mp4"},
        skip_mounts=frozenset({os.path.normcase(str(tmp_path / "mnt"))}),
    )

    assert keep in found
    assert inside not in found


def test_scan_directory_recursive_passes_skip_mounts_into_subdirectories(tmp_path):
    # The mount point sits one level deep, so the recursive call has to keep
    # forwarding the skip set instead of falling back to the default.
    top = _touch(tmp_path / "top.jpg")
    nested_file = _touch(tmp_path / "sub" / "other.jpg")
    mount_dir = tmp_path / "sub" / "mnt"
    deep = _touch(mount_dir / "buried.jpg")

    found = scan_directory_recursive(
        str(tmp_path), {".jpg"},
        skip_mounts=frozenset({os.path.normcase(str(mount_dir))}),
    )

    assert top in found
    assert nested_file in found
    assert deep not in found