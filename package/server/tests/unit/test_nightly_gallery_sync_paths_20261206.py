"""Nightly watch 2026-12-06 · 图库同步路径判定的盲区。

``app/service/gallery_sync.py`` 的路径包含判定是「移除外部图库」与「导入相册」
两端的共同安全边界，但这些辅助函数此前没有直接用例：

- ``contains`` / ``contains_key``：子目录、兄弟目录与跨盘符的差异
- ``ensure_removable``：待移除路径与受保护目录互相包含时都必须拒绝
- ``external_roots`` / ``import_allowed``：只有落在外部图库或主存储内的文件才允许导入
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from app.db.models.user import User
from app.service import gallery_sync


pytestmark = [pytest.mark.smoke, pytest.mark.regression]


def _user(settings: dict | None = None) -> User:
    user = User(username="gallery-sync", email="gallery-sync@example.com", hashed_password="x")
    user.id = uuid.uuid4()
    user.settings = settings or {}
    return user


def test_path_key_normalises_case_and_trailing_separator(tmp_path):
    """路径键统一成规范形式，尾部分隔符与大小写不影响结果。"""
    raw = str(tmp_path / "Sub" / "dir")
    expected = os.path.normcase(os.path.realpath(raw))

    assert gallery_sync.path_key(raw) == expected
    assert gallery_sync.path_key(raw + os.sep) == expected
    if os.path.normcase("A") == "a":
        # 只有大小写不敏感的平台（Windows）才会折叠大小写
        assert gallery_sync.path_key(raw.upper()) == expected


def test_contains_accepts_children_and_rejects_siblings(tmp_path):
    """子目录属于根目录，兄弟目录不属于。"""
    root = str(tmp_path / "root")
    child = str(Path(root) / "child")
    sibling = str(tmp_path / "other")
    Path(root).mkdir(parents=True, exist_ok=True)

    assert gallery_sync.contains(root, child) is True
    assert gallery_sync.contains(root, sibling) is False


def test_contains_rejects_empty_inputs(tmp_path):
    """空路径一律判定为不包含，避免把根目录整体纳入。"""
    root = str(tmp_path)
    assert gallery_sync.contains("", root) is False
    assert gallery_sync.contains(root, "") is False


def test_contains_key_handles_different_drives():
    """跨盘符比较时 commonpath 会抛 ValueError，必须降级为 False。"""
    assert gallery_sync.contains_key("C:/data", "D:/data/photo.jpg") is False


def test_ensure_removable_rejects_overlapping_roots(tmp_path):
    """待移除目录与受保护目录互相包含时都要拒绝。"""
    protected = str(tmp_path / "protected")
    child = str(Path(protected) / "inner")
    Path(protected).mkdir(parents=True, exist_ok=True)

    with pytest.raises(ValueError):
        gallery_sync.ensure_removable(child, [protected])
    with pytest.raises(ValueError):
        gallery_sync.ensure_removable(protected, [child])


def test_ensure_removable_allows_unrelated_directories(tmp_path):
    """互不包含的两个目录可以共存。"""
    protected = str(tmp_path / "protected")
    other = str(tmp_path / "other")
    Path(protected).mkdir(parents=True, exist_ok=True)
    Path(other).mkdir(parents=True, exist_ok=True)

    gallery_sync.ensure_removable(other, [protected])


def test_external_roots_reads_the_user_settings():
    """外部图库目录从用户设置里读取，缺省时为空列表。"""
    user = _user({"storage": {"external_directories": ["/data/gallery"]}})
    assert gallery_sync.external_roots(user) == ["/data/gallery"]
    assert gallery_sync.external_roots(_user()) == []
    assert gallery_sync.external_roots(_user({"storage": {}})) == []


def test_import_allowed_follows_external_and_managed_roots(tmp_path, monkeypatch):
    """导入只允许落在外部图库或主存储内的文件。"""
    external = tmp_path / "external"
    external.mkdir(parents=True, exist_ok=True)
    # 便携模式会走 instance_root()，CI 里没有配置根目录，这里显式关闭
    monkeypatch.setenv("TS_DESKTOP", "0")
    monkeypatch.setenv("TS_DESKTOP_PORTABLE", "0")

    user = _user({"storage": {"external_directories": [str(external)]}})
    inside = str(external / "photo.jpg")
    outside = str(tmp_path / "outside.jpg")

    assert gallery_sync.import_allowed(user, inside) is True
    assert gallery_sync.import_allowed(user, outside) is False
