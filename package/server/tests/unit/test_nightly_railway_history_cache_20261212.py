"""railway/history_cache 读会话与进程级缓存的分支覆盖。

关注 REQ-308 引入的 read_session 只读连接复用、查询记忆化，以及
_PROCESS_RESOLVE_CACHE 的清理与 pytest 旁路行为。
"""

import sqlite3

import pytest

from railway import history_cache
from railway.history_cache import HistoryCache


@pytest.fixture()
def cache(tmp_path):
    instance = HistoryCache(file=tmp_path / "railway-history.sqlite")
    yield instance
    history_cache.clear_history_process_cache()


def _trace(conn):
    statements = []
    conn.set_trace_callback(statements.append)
    return statements


def test_read_session_reuses_single_connection(cache):
    with cache.read_session():
        conn = cache._read_conn
        assert conn is not None
        with cache.read_session():
            assert cache._read_conn is conn
    assert cache._read_conn is None
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_read_session_connection_is_read_only(cache):
    with cache.read_session():
        with pytest.raises(sqlite3.OperationalError):
            cache._read_conn.execute("INSERT INTO meta VALUES ('x', 'y')")


def test_local_coordinates_memoized_inside_read_session(cache):
    cache.store_coordinates("AAA", 30.0, 120.0, "test", "WGS84")
    with cache.read_session():
        statements = _trace(cache._read_conn)
        assert cache.local_coordinates("AAA") == (30.0, 120.0)
        assert cache.local_coordinates("AAA") == (30.0, 120.0)
        selects = [s for s in statements if "FROM local_coordinates" in s]
        assert len(selects) == 1


def test_local_coordinates_not_cached_outside_read_session(cache):
    cache.store_coordinates("AAA", 30.0, 120.0, "test", "WGS84")
    assert cache.local_coordinates("AAA") == (30.0, 120.0)
    assert cache.local_coordinates("AAA") == (30.0, 120.0)
    assert cache.local_coordinates("ZZZ") is None


def test_distance_memoized_inside_read_session(cache):
    cache.store_coordinates("AAA", 30.0, 120.0, "test", "WGS84")
    cache.store_coordinates("BBB", 31.0, 121.0, "test", "WGS84")
    with cache.read_session():
        statements = _trace(cache._read_conn)
        first = cache.distance("AAA", "BBB")
        assert isinstance(first, float)
        assert first > 0
        after_first = len([s for s in statements if "FROM local_coordinates" in s])
        assert after_first == 2
        assert cache.distance("AAA", "BBB") == first
        assert len([s for s in statements if "FROM local_coordinates" in s]) == after_first


def test_distance_returns_none_without_coordinates(cache):
    with cache.read_session():
        assert cache.distance("AAA", "BBB") is None
        assert cache.distance("AAA", "BBB") is None


def test_store_coordinates_clears_process_resolve_cache(cache):
    history_cache._PROCESS_RESOLVE_CACHE[("probe", 0, "G1", "2026-01-01", None, None)] = (
        9e9,
        "AAA",
        "default",
        {},
    )
    cache.store_coordinates("AAA", 30.0, 120.0, "test", "WGS84")
    assert history_cache._PROCESS_RESOLVE_CACHE == {}


def test_resolve_skips_process_cache_under_pytest(cache):
    with cache.read_session():
        result = cache.resolve("G1", "2026-01-01")
        assert result["match"] == "endpoints"
        assert result["duration_minutes"] is None
        assert ("G1", "2026-01-01", None, None) in cache._read_cache["resolve"]
        assert history_cache._PROCESS_RESOLVE_CACHE == {}