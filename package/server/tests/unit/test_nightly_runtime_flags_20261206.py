"""Nightly watch 2026-12-06 · 运行时开关与只读迁移探测盲区。

覆盖三个此前没有任何用例直接调用的入口：

- ``app.service.storage_paths.portable_enabled``：便携库模式必须同时满足
  ``TS_DESKTOP=1`` 与 ``TS_DESKTOP_PORTABLE=1``，缺一即回落旧语义。
- ``app.db.bootstrap.is_desktop_mode``：桌面模式只认 ``TS_DESKTOP=1``。
- ``app.utils.desktop_import.photo_count``：只读打开旧库统计照片数，数据库缺失
  时返回 0，统计过程不得写回旧库。
"""

from __future__ import annotations

import sqlite3

import pytest

from app.db import bootstrap
from app.service import storage_paths
from app.utils import desktop_import


pytestmark = [pytest.mark.smoke, pytest.mark.regression]


def test_portable_enabled_requires_both_switches(monkeypatch):
    """两个开关都打开才算便携模式。"""
    monkeypatch.setenv("TS_DESKTOP", "1")
    monkeypatch.setenv("TS_DESKTOP_PORTABLE", "1")
    assert storage_paths.portable_enabled() is True

    monkeypatch.delenv("TS_DESKTOP_PORTABLE")
    assert storage_paths.portable_enabled() is False

    monkeypatch.setenv("TS_DESKTOP_PORTABLE", "1")
    monkeypatch.delenv("TS_DESKTOP")
    assert storage_paths.portable_enabled() is False


def test_portable_enabled_is_false_without_any_switch(monkeypatch):
    """默认（非桌面）服务器永远不是便携模式。"""
    monkeypatch.delenv("TS_DESKTOP", raising=False)
    monkeypatch.delenv("TS_DESKTOP_PORTABLE", raising=False)
    assert storage_paths.portable_enabled() is False


def test_is_desktop_mode_only_reads_the_desktop_switch(monkeypatch):
    """桌面模式只看 TS_DESKTOP，与便携开关无关。"""
    monkeypatch.setenv("TS_DESKTOP", "1")
    assert bootstrap.is_desktop_mode() is True

    monkeypatch.setenv("TS_DESKTOP", "0")
    assert bootstrap.is_desktop_mode() is False

    monkeypatch.delenv("TS_DESKTOP", raising=False)
    assert bootstrap.is_desktop_mode() is False


def test_photo_count_returns_zero_without_a_legacy_database(tmp_path):
    """旧库不存在时返回 0，而不是抛错。"""
    root = tmp_path / "legacy"
    (root / "data").mkdir(parents=True)
    assert desktop_import.photo_count(root) == 0


def test_photo_count_reads_the_legacy_database_read_only(tmp_path):
    """只读统计照片数，且不会在旧库文件里写入任何内容。"""
    root = tmp_path / "legacy"
    (root / "data").mkdir(parents=True)
    database = root / "data" / "trailsnap.sqlite"
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE photos (id INTEGER PRIMARY KEY)")
        conn.executemany("INSERT INTO photos (id) VALUES (?)", [(1,), (2,), (3,)])
        conn.commit()

    before = database.read_bytes()
    assert desktop_import.photo_count(root) == 3
    assert database.read_bytes() == before
