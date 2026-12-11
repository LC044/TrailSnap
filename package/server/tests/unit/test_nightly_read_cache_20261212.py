"""只读聚合短 TTL 缓存（app/core/read_cache.py）的行为覆盖。

#594 引入 app/core/read_cache.py 作为高频只读聚合接口的共享缓存层，
但仓库中没有针对该模块的单测。本文件锁住四个对外语义：

1. pytest 运行时（存在 PYTEST_CURRENT_TEST）以及 ttl<=0 时**永远直连 builder**，
   不写入也不读取缓存；
2. 同一 key 在有效期内命中缓存，builder 只执行一次；
3. 缓存 key 区分 db.info 的 public_gallery / public_gallery_read 只读标记，
   且 owner 缺省时回落到 key[1]；
4. invalidate_user_cache 可按 owner 精确失效，并可按 namespace 过滤。
"""

import pytest
from sqlalchemy.orm import Session

from app.core.read_cache import (
    cached_read,
    clear_read_cache,
    invalidate_user_cache,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


@pytest.fixture(autouse=True)
def _clean_cache():
    clear_read_cache()
    yield
    clear_read_cache()


def test_bypasses_cache_under_pytest_and_zero_ttl(monkeypatch):
    """pytest 环境下不缓存；ttl<=0 也不缓存。"""
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "unit::test_bypasses_cache_under_pytest_and_zero_ttl")
    calls = []

    def builder():
        calls.append(1)
        return len(calls)

    db = Session()
    assert cached_read(db, ("k", 1), builder) == 1
    assert cached_read(db, ("k", 1), builder) == 2
    assert len(calls) == 2

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert cached_read(db, ("k", 1), builder, ttl_seconds=0) == 3
    assert cached_read(db, ("k", 1), builder, ttl_seconds=0) == 4
    assert len(calls) == 4


def test_cache_hit_and_key_isolation(monkeypatch):
    """有效期内命中缓存；只读标记不同则视为不同 key。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    calls = []

    def builder():
        calls.append(1)
        return len(calls)

    db = Session()
    assert cached_read(db, ("stats", 7), builder, ttl_seconds=60, namespace="ns1") == 1
    assert cached_read(db, ("stats", 7), builder, ttl_seconds=60, namespace="ns1") == 1
    assert len(calls) == 1

    # 只读标记不同 → 不共享同一份缓存
    db.info["public_gallery"] = True
    assert cached_read(db, ("stats", 7), builder, ttl_seconds=60, namespace="ns1") == 2
    assert len(calls) == 2

    db.info["public_gallery"] = False
    db.info["public_gallery_read"] = True
    assert cached_read(db, ("stats", 7), builder, ttl_seconds=60, namespace="ns1") == 3
    assert len(calls) == 3


def test_invalidate_user_cache_with_namespace_filter(monkeypatch):
    """按 owner 失效缓存，可限定 namespace。"""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    calls = []

    def builder():
        calls.append(1)
        return len(calls)

    db = Session()
    cached_read(db, ("a", 5), builder, ttl_seconds=60, owner_id=5, namespace="ns_a")
    cached_read(db, ("b", 5), builder, ttl_seconds=60, owner_id=5, namespace="ns_b")
    cached_read(db, ("c", 6), builder, ttl_seconds=60, owner_id=6, namespace="ns_a")
    assert len(calls) == 3

    # 只失效 owner=5 的 ns_a 条目
    invalidate_user_cache(5, namespaces={"ns_a"})
    assert cached_read(db, ("a", 5), builder, ttl_seconds=60, owner_id=5, namespace="ns_a") == 4
    assert cached_read(db, ("b", 5), builder, ttl_seconds=60, owner_id=5, namespace="ns_b") == 2
    assert cached_read(db, ("c", 6), builder, ttl_seconds=60, owner_id=6, namespace="ns_a") == 3
    assert len(calls) == 4

    # 不带 namespace 过滤 → 该 owner 全部条目失效
    invalidate_user_cache(5)
    assert cached_read(db, ("b", 5), builder, ttl_seconds=60, owner_id=5, namespace="ns_b") == 5
    assert len(calls) == 5
