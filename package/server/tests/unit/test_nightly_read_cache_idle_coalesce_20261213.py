"""只读聚合短 TTL 缓存（app/core/read_cache.py）剩余分支覆盖。

#595 已覆盖 cached_read 的 pytest 旁路、命中与 owner/namespace 失效主路径，
本文件补齐此前仍未被断言的分支：

1. 缓存容量上限（_MAX_ENTRIES）：过期条目优先清理；仍超限则整体清空；
2. invalidate_user_cache 的 coalesce_window 合并失效路径（首次立即失效、
   窗口内只封顶 TTL、窗口外再次失效）；
3. 空闲清理：_run_idle_cleanup 在「期间有活动」时改期而不清缓存，
   到期后清空缓存并执行注册回调（回调异常被吞、不影响其它回调）；
4. register_idle_cleanup 幂等注册，以及 active_cached_owners 的 owner 归集。
"""

import time

import pytest
from sqlalchemy.orm import Session

from app.core import read_cache
from app.core.read_cache import (
    active_cached_owners,
    cached_read,
    clear_read_cache,
    invalidate_user_cache,
    register_idle_cleanup,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


@pytest.fixture(autouse=True)
def _clean_cache():
    clear_read_cache()
    read_cache._IDLE_CALLBACKS.clear()
    yield
    clear_read_cache()
    read_cache._IDLE_CALLBACKS.clear()


def _entries_of_namespace(namespace):
    return [entry for entry in read_cache._CACHE.values() if entry[2] == namespace]


def test_capacity_limit_purges_expired_entries_first(monkeypatch):
    """达到容量上限时先清理过期条目，未超限则其余条目保留。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(read_cache, "_MAX_ENTRIES", 2)

    calls = []

    def builder(name):
        def _b():
            calls.append(name)
            return name

        return _b

    db = Session()
    assert cached_read(db, ("old", 1), builder("old"), ttl_seconds=0.05) == "old"
    assert cached_read(db, ("keep", 1), builder("keep"), ttl_seconds=60) == "keep"
    time.sleep(0.1)

    # 插入第三条时先清理过期条目，缓存未满 → "keep" 依然命中
    assert cached_read(db, ("new", 1), builder("new"), ttl_seconds=60) == "new"
    assert cached_read(db, ("keep", 1), builder("keep2"), ttl_seconds=60) == "keep"
    assert "keep2" not in calls
    # 过期的 "old" 已被清除，需要重新计算
    assert cached_read(db, ("old", 1), builder("old2"), ttl_seconds=60) == "old2"


def test_capacity_limit_clears_all_entries_when_still_full(monkeypatch):
    """清理过期条目后仍满 → 整体清空，旧条目不再命中。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(read_cache, "_MAX_ENTRIES", 2)

    calls = []

    def builder(name):
        def _b():
            calls.append(name)
            return name

        return _b

    db = Session()
    cached_read(db, ("a", 1), builder("a"), ttl_seconds=60)
    cached_read(db, ("b", 1), builder("b"), ttl_seconds=60)
    cached_read(db, ("c", 1), builder("c"), ttl_seconds=60)

    # 整体清空后 "a" 需要重新计算
    assert cached_read(db, ("a", 1), builder("a2"), ttl_seconds=60) == "a2"
    assert "a2" in calls


def test_invalidate_with_coalesce_window_caps_ttl_then_deletes(monkeypatch):
    """coalesce_window>0：首次立即失效，窗口内封顶 TTL，窗口外再次失效。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    calls = []

    def builder():
        calls.append(1)
        return len(calls)

    db = Session()
    cached_read(db, ("scan", 5), builder, ttl_seconds=600, owner_id=5, namespace="ns_a")
    cached_read(db, ("other", 5), builder, ttl_seconds=600, owner_id=5, namespace="ns_b")

    # 首次失效：立即删除并记录 last_evict
    invalidate_user_cache(5, namespaces={"ns_a"}, coalesce_window=30)
    assert len(_entries_of_namespace("ns_a")) == 0
    assert len(_entries_of_namespace("ns_b")) == 1
    assert cached_read(db, ("scan", 5), builder, ttl_seconds=600, owner_id=5, namespace="ns_a") == 3

    # 窗口内再次失效：只封顶 TTL（last_evict + 30），条目仍存在
    invalidate_user_cache(5, namespaces={"ns_a"}, coalesce_window=30)
    entries = _entries_of_namespace("ns_a")
    assert len(entries) == 1
    expires_at, owner, namespace, _value = entries[0]
    assert (owner, namespace) == ("5", "ns_a")
    now = time.monotonic()
    assert now < expires_at <= now + 60
    assert expires_at < now + 500  # 已被封顶，而非原始的 now+600

    # 窗口外再次失效：条目被删除
    time.sleep(0.02)
    invalidate_user_cache(5, namespaces={"ns_a"}, coalesce_window=0.001)
    assert len(_entries_of_namespace("ns_a")) == 0
    assert len(_entries_of_namespace("ns_b")) == 1


def test_idle_cleanup_reschedules_when_activity_happened(monkeypatch):
    """空闲期内仍有活动 → 定时器改期，缓存不被清空、回调不执行。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    calls = []
    register_idle_cleanup(lambda: calls.append("cb"))

    db = Session()
    cached_read(db, ("idle", 1), lambda: "v", ttl_seconds=600)

    read_cache._LAST_ACTIVITY_AT = time.monotonic() - 0.1
    read_cache._run_idle_cleanup(timeout=1.0)

    assert len(read_cache._CACHE) == 1  # 未清空
    assert calls == []  # 未到期，回调未执行


def test_idle_cleanup_clears_cache_and_swallows_callback_errors(monkeypatch):
    """到期后清空缓存并执行回调；单个回调异常不影响其它回调。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    calls = []

    def boom():
        calls.append("boom")
        raise RuntimeError("callback failed")

    register_idle_cleanup(boom)
    register_idle_cleanup(lambda: calls.append("ok"))
    register_idle_cleanup(boom)  # 幂等：重复注册不会执行两次

    db = Session()
    cached_read(db, ("idle", 1), lambda: "v", ttl_seconds=600)

    read_cache._LAST_ACTIVITY_AT = time.monotonic() - 100
    read_cache._run_idle_cleanup(timeout=1.0)

    assert len(read_cache._CACHE) == 0
    assert calls == ["boom", "ok"]


def test_active_cached_owners_collects_non_null_owners(monkeypatch):
    """active_cached_owners 只归集非空 owner，缺省 owner 回落 key[1]。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    db = Session()
    cached_read(db, ("k", 42), lambda: "v", ttl_seconds=600)
    cached_read(db, ("k2", 43), lambda: "v", ttl_seconds=600, owner_id=7)
    assert active_cached_owners() == {"42", "7"}

    # 非 Session 对象始终直连 builder，不进入缓存
    calls = []
    assert cached_read(object(), ("k3", 44), lambda: calls.append(1) or "v", ttl_seconds=600) == "v"
    assert len(calls) == 1
    assert active_cached_owners() == {"42", "7"}
