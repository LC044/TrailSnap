"""2026-12-23 nightly coverage for the network-target guard of the desktop migration.

``app/utils/desktop_data_migration.py`` refuses to relocate the offline library
onto network storage (SMB/NFS/WebDAV/...).  The guard was implemented but had
no direct unit coverage; this file locks the behaviour down:

* ``network_target_error`` renders an actionable message for the given kind;
* ``ensure_local_migration_target`` raises on a network target and stays
  silent for a local one;
* ``detect_network_filesystem`` recognises UNC/remote Windows paths, maps a
  mount point to its filesystem kind, prefers the most specific mount and
  degrades safely when ``psutil`` is unavailable.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from app.utils import desktop_data_migration as migration


pytestmark = [pytest.mark.smoke]


def _partition(mountpoint: str, fstype: str = "ext4", opts: str = "") -> SimpleNamespace:
    return SimpleNamespace(mountpoint=mountpoint, fstype=fstype, opts=opts)


def test_network_target_error_names_the_storage_kind():
    message = migration.network_target_error("NFS 网络共享盘")
    assert "NFS 网络共享盘" in message
    assert "不支持" in message
    # The hint must point users at the supported alternative.
    assert "照片目录" in message


def test_ensure_local_migration_target_rejects_network_storage(monkeypatch):
    monkeypatch.setattr(
        migration, "detect_network_filesystem", lambda target: "SMB 网络共享盘"
    )
    with pytest.raises(ValueError) as excinfo:
        migration.ensure_local_migration_target(Path("/data/library"))
    assert "SMB 网络共享盘" in str(excinfo.value)


def test_ensure_local_migration_target_accepts_local_storage(monkeypatch):
    monkeypatch.setattr(migration, "detect_network_filesystem", lambda target: None)
    assert migration.ensure_local_migration_target(Path("/data/library")) is None


def test_detect_network_filesystem_reports_unc_share(monkeypatch):
    monkeypatch.setattr(
        migration, "_is_windows_unc_or_remote_drive", lambda path: True
    )
    assert (
        migration.detect_network_filesystem(Path("/data/library"))
        == "SMB/UNC 网络共享盘"
    )


def test_detect_network_filesystem_maps_mount_point_kind(monkeypatch, tmp_path):
    monkeypatch.setattr(
        psutil,
        "disk_partitions",
        lambda all=False: [_partition(str(tmp_path), fstype="nfs4")],
    )
    assert migration.detect_network_filesystem(tmp_path) == "NFS 网络共享盘"


def test_detect_network_filesystem_prefers_the_most_specific_mount(monkeypatch, tmp_path):
    monkeypatch.setattr(
        psutil,
        "disk_partitions",
        lambda all=False: [
            _partition(str(tmp_path.parent), fstype="ext4"),
            _partition(str(tmp_path), fstype="smbfs"),
        ],
    )
    assert migration.detect_network_filesystem(tmp_path) == "SMB 网络共享盘"


def test_detect_network_filesystem_uses_remote_option(monkeypatch, tmp_path):
    monkeypatch.setattr(
        psutil,
        "disk_partitions",
        lambda all=False: [
            _partition(str(tmp_path), fstype="fuseblk", opts="rw,remote")
        ],
    )
    assert migration.detect_network_filesystem(tmp_path) == "网络共享盘"


def test_detect_network_filesystem_returns_none_for_local_disk(monkeypatch, tmp_path):
    monkeypatch.setattr(
        psutil,
        "disk_partitions",
        lambda all=False: [_partition("/mnt/other", fstype="ext4")],
    )
    assert migration.detect_network_filesystem(tmp_path) is None


def test_detect_network_filesystem_survives_missing_psutil(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "psutil", None)
    assert migration.detect_network_filesystem(tmp_path) is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX-only UNC detection branch")
def test_is_windows_unc_or_remote_drive_detects_unc_prefix(monkeypatch):
    monkeypatch.setattr(migration.os, "name", "nt")
    assert migration._is_windows_unc_or_remote_drive(Path("\\\\server\\share\\data")) is True
    assert migration._is_windows_unc_or_remote_drive(Path("/tmp/local")) is False
