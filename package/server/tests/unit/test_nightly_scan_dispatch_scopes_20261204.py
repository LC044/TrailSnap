"""覆盖 app/service/tasks/scan.py 的扫描调度分支（import_only / watch_scopes / 跳过目录）。

外部图库自动同步（#528）引入了 ``watch_scopes`` 与 ``import_only`` 两种任务负载，
调度入口 ``ScanFolderStrategy.process`` 决定把哪种参数传给真正的扫描实现：

1. ``import_only`` 优先于 ``watch_scopes``——只要声明了 import_only，
   就不应再附带监听范围，否则导入任务会被当成增量监听执行；
2. ``watch_scopes`` 会与 ``watch_guards`` 按 scope 的 ``root`` 合并，
   守卫字段覆盖 scope 字段（例如守卫禁止递归时不能仍按 scope 递归）；
3. 守卫只作用于自己对应的 root，不能串到别的监听目录上；
4. 扫描返回的不可读目录要汇总到任务结果里，并更新任务状态文案。
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.service.tasks import scan as scan_module
from app.service.tasks.scan import ScanFolderStrategy


def _worker():
    return MagicMock(scan_status={"message": "", "total_files": 0, "deleted": 0})


def _task(payload):
    task = MagicMock()
    task.payload = payload
    task.owner_id = "user-a"
    return task


def _db_with_user():
    db = MagicMock()
    user = MagicMock()
    user.id = "user-a"
    db.query.return_value.filter.return_value.first.return_value = user
    return db


def _capture_scan(monkeypatch):
    """替换真正的扫描实现，只记录调度入口传下来的参数。"""
    calls = []

    async def _fake_scan_for_user(self, worker, db, user, roots, **kwargs):
        calls.append({"roots": roots, "user": user, **kwargs})
        return {"new_files": 1, "deleted_files": 0}

    monkeypatch.setattr(ScanFolderStrategy, "_scan_for_user", _fake_scan_for_user)
    return calls


def test_import_only_wins_over_watch_scopes(monkeypatch):
    """声明 import_only 时不再传监听范围，只做一次性导入。"""
    calls = _capture_scan(monkeypatch)
    payload = {
        "scan_roots": ["/data/photos"],
        "import_only": True,
        "watch_scopes": {"/data/photos": {"root": "/data/photos", "recursive": True}},
    }

    result = asyncio.run(ScanFolderStrategy().process(_worker(), _task(payload), _db_with_user()))

    assert len(calls) == 1
    assert calls[0]["import_only"] is True
    assert calls[0].get("watch_scopes") is None
    assert result == {"new_files": 1, "deleted_files": 0}


def test_watch_scopes_are_merged_with_their_guards(monkeypatch):
    """watch_guards 按 scope 的 root 覆盖 scope 自身的字段。"""
    calls = _capture_scan(monkeypatch)
    payload = {
        "scan_roots": ["/data/photos"],
        "watch_scopes": {"/data/photos": {"root": "/data/photos", "recursive": True}},
        "watch_guards": {"/data/photos": {"recursive": False, "guard": "locked"}},
    }

    asyncio.run(ScanFolderStrategy().process(_worker(), _task(payload), _db_with_user()))

    scopes = calls[0]["watch_scopes"]
    assert scopes == {"/data/photos": {"root": "/data/photos", "recursive": False, "guard": "locked"}}


def test_guard_of_another_root_does_not_leak(monkeypatch):
    """别的监听目录的守卫不能被合并进来。"""
    calls = _capture_scan(monkeypatch)
    payload = {
        "scan_roots": ["/data/photos"],
        "watch_scopes": {"/data/photos": {"root": "/data/photos", "recursive": True}},
        "watch_guards": {"/other": {"recursive": False, "guard": "locked"}},
    }

    asyncio.run(ScanFolderStrategy().process(_worker(), _task(payload), _db_with_user()))

    scopes = calls[0]["watch_scopes"]
    assert scopes == {"/data/photos": {"root": "/data/photos", "recursive": True}}


def test_skipped_roots_are_summarised_in_the_result(monkeypatch):
    """不可读目录要汇总到结果并写进任务状态文案。"""
    async def _fake_scan_for_user(self, worker, db, user, roots, **kwargs):
        return {"new_files": 2, "deleted_files": 1, "skipped_roots": ["/data/broken"]}

    monkeypatch.setattr(ScanFolderStrategy, "_scan_for_user", _fake_scan_for_user)
    worker = _worker()

    result = asyncio.run(
        ScanFolderStrategy().process(worker, _task({"scan_roots": ["/data/photos"]}), _db_with_user())
    )

    assert result["skipped_roots"] == ["/data/broken"]
    assert result["new_files"] == 2
    assert "扫描完成" in worker.scan_status["message"]


def test_empty_configured_roots_skip_the_scan(monkeypatch):
    """既没有任务目录也没有配置目录时，不发起任何扫描。"""
    calls = _capture_scan(monkeypatch)
    monkeypatch.setattr(
        scan_module,
        "config_manager",
        SimpleNamespace(get_user_config=lambda _user_id, _db: SimpleNamespace(
            storage=SimpleNamespace(external_directories=[]))),
    )

    result = asyncio.run(ScanFolderStrategy().process(_worker(), _task({}), _db_with_user()))

    assert calls == []
    assert result == {"new_files": 0, "deleted_files": 0}
