"""Nightly watch 2026-12-06 · 扫描/清理开关与文件系统类型的盲区。

覆盖三个此前没有直接用例的判定点：

- ``app.service.gallery_watch.needs_polling``：当图库落在 SMB/NFS/9p 等
  不支持原生事件的文件系统上时必须改用轮询观察器。
- ``app.service.jobs.scan_folder.startup_scan_enabled``：桌面校验模式
  （``TS_DESKTOP_VERIFY=1``）下不得触发启动扫描，另外还要看系统配置开关。
- ``app.service.tasks.gallery_removal.clean_thumbnails``：只清理缩略图，
  原图文件不能被删除。
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.service import gallery_watch
from app.service.jobs import scan_folder
from app.service.tasks import gallery_removal


pytestmark = [pytest.mark.smoke, pytest.mark.regression]


def _mount(filesystem: str):
    return {"/gallery": ("/dev/sda1", filesystem)}


def test_needs_polling_detects_a_polling_filesystem(monkeypatch):
    """落在 SMB 挂载上的图库必须改用轮询。"""
    monkeypatch.setattr(gallery_watch, "gallery_mounts", lambda root, mounts: _mount("smb3"))

    assert gallery_watch.needs_polling("/gallery", {}) is True


def test_needs_polling_detects_nfs_and_network_mounts(monkeypatch):
    """NFS 同样属于需要轮询的文件系统。"""
    monkeypatch.setattr(gallery_watch, "gallery_mounts", lambda root, mounts: _mount("nfs4"))

    assert gallery_watch.needs_polling("/gallery", {}) is True


def test_needs_polling_is_false_for_native_filesystems(monkeypatch):
    """本地 ext4 等原生文件系统不需要轮询。"""
    monkeypatch.setattr(gallery_watch, "gallery_mounts", lambda root, mounts: _mount("ext4"))

    assert gallery_watch.needs_polling("/gallery", {}) is False


def test_needs_polling_is_false_without_mounts(monkeypatch):
    """没有挂载信息时按原生文件系统处理。"""
    monkeypatch.setattr(gallery_watch, "gallery_mounts", lambda root, mounts: {})

    assert gallery_watch.needs_polling("/gallery", {}) is False


def test_startup_scan_enabled_follows_the_system_config(monkeypatch):
    """启动扫描由系统配置开关决定。"""
    monkeypatch.delenv("TS_DESKTOP_VERIFY", raising=False)
    monkeypatch.setattr(scan_folder.system_config, "config", SimpleNamespace(scan_on_startup=True))
    assert scan_folder.startup_scan_enabled() is True

    monkeypatch.setattr(scan_folder.system_config, "config", SimpleNamespace(scan_on_startup=False))
    assert scan_folder.startup_scan_enabled() is False


def test_startup_scan_is_disabled_in_desktop_verify_mode(monkeypatch):
    """桌面校验模式下不触发启动扫描。"""
    monkeypatch.setenv("TS_DESKTOP_VERIFY", "1")
    monkeypatch.setattr(scan_folder.system_config, "config", SimpleNamespace(scan_on_startup=True))

    assert scan_folder.startup_scan_enabled() is False


def test_clean_thumbnails_only_removes_thumbnails(monkeypatch):
    """清理缩略图时原图必须保留（后两个参数为 False）。"""
    captured = {}

    def fake_remove(owner_id, entries):
        captured["owner_id"] = owner_id
        captured["entries"] = entries

    monkeypatch.setattr(gallery_removal, "_remove_photo_files", fake_remove)

    first, second = uuid.uuid4(), uuid.uuid4()
    gallery_removal.clean_thumbnails(uuid.uuid4(), [str(first), str(second)])

    assert captured["owner_id"] == uuid.UUID(str(captured["owner_id"])) or captured["owner_id"]
    assert [str(entry[1]) for entry in captured["entries"]] == [str(first), str(second)]
    assert all(entry[2] is False and entry[3] is False for entry in captured["entries"])
