"""Nightly watch 2026-12-15 - railway history seed projection gating (REQ-321).

REQ-321 stopped the server from re-projecting the (O(stations)) legacy station
table on every warm restart: ``railway/history_seed.py::ensure_history_seed``
now re-projects only when the feed sequence advanced
(``cache.projected_sequence() < result['sequence']``) or when the relational
volume was recreated independently of the history cache
(``not _has_projected_stations()``).

The existing coverage only asserted that a populated relational database
suppresses a redundant projection.  These tests pin the complementary
branches: an advanced feed sequence must re-project *and* advance the
projected marker, a missing station projection must re-project, a warm
restart must do nothing at all, and a failed projection must never mark the
sequence as projected (so the next start retries).

Everything here is offline: the history cache, the projection and the
relational probe are replaced by in-memory fakes.
"""

from __future__ import annotations

import pytest

from railway import history_seed
from railway import history_sync

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


class _FakeCache:
    def __init__(self, projected: int = 0) -> None:
        self._projected = projected
        self.marked: list[int] = []

    def projected_sequence(self) -> int:
        return self._projected

    def mark_projected(self, sequence: int) -> None:
        self.marked.append(sequence)
        self._projected = sequence


def _install(monkeypatch, cache, result, stations_present):
    """Replace the seed/projection collaborators and record projection calls."""
    calls: list[dict] = []

    monkeypatch.setattr(history_seed, "HistoryCache", lambda: cache)
    monkeypatch.setattr(history_seed, "import_history_seed", lambda _cache=None: result)
    monkeypatch.setattr(history_seed, "_has_projected_stations", lambda: stations_present)

    def _fake_project(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(history_sync, "project_stations", _fake_project)
    return calls


def test_advanced_feed_sequence_reprojects_and_advances_marker(monkeypatch):
    cache = _FakeCache(projected=5)
    calls = _install(monkeypatch, cache, {"sequence": 7}, stations_present=True)

    result = history_seed.ensure_history_seed()

    assert result == {"sequence": 7}
    assert len(calls) == 1
    assert calls[0].get("cache") is cache
    assert cache.marked == [7]


def test_warm_restart_without_changes_does_nothing(monkeypatch):
    cache = _FakeCache(projected=7)
    calls = _install(monkeypatch, cache, {"sequence": 7}, stations_present=True)

    result = history_seed.ensure_history_seed()

    assert result == {"sequence": 7}
    assert calls == []
    assert cache.marked == []


def test_missing_station_projection_triggers_reprojection(monkeypatch):
    cache = _FakeCache(projected=7)
    calls = _install(monkeypatch, cache, {"sequence": 7}, stations_present=False)

    history_seed.ensure_history_seed()

    assert len(calls) == 1
    assert cache.marked == [7]


def test_failed_projection_is_not_marked_as_projected(monkeypatch):
    cache = _FakeCache(projected=5)
    calls = _install(monkeypatch, cache, {"sequence": 7}, stations_present=True)

    def _boom(**kwargs):
        raise RuntimeError("projection failed")

    monkeypatch.setattr(history_sync, "project_stations", _boom)

    with pytest.raises(RuntimeError, match="projection failed"):
        history_seed.ensure_history_seed()

    assert calls == []
    assert cache.marked == []
    assert cache.projected_sequence() == 5
