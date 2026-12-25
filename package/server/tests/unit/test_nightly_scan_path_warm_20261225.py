"""Unit tests for scan path warming and scan filtering (nightly 2026-12-25).

Covers app/service/tasks/scan.py:
- _warm_paths batching remote path resolution off the event loop
- _warm_paths progress reporting on the worker scan_status
- _scan_filter root scoping with canonical keys and prefix-similar paths
"""

from __future__ import annotations

import pytest

from app.service.tasks.scan import _scan_filter, _warm_paths


pytestmark = [pytest.mark.smoke]


class _RecordingStatus(dict):
    """dict that keeps every message written to it, in order."""

    def __init__(self) -> None:
        super().__init__()
        self.written: list[str] = []

    def __setitem__(self, key, value) -> None:
        super().__setitem__(key, value)
        self.written.append(str(value))


class _FakeWorker:
    """Minimal stand-in exposing the scan_status dict used for progress messages."""

    def __init__(self) -> None:
        self.scan_status = _RecordingStatus()


@pytest.mark.asyncio
async def test_warm_paths_resolves_every_path_once():
    """_warm_paths resolves each path exactly once."""
    paths = [f"/lib/photos/{index}.jpg" for index in range(2500)]
    resolved: list[str] = []

    def resolve(path: str) -> str:
        resolved.append(path)
        return path.upper()

    await _warm_paths(paths, resolve)

    assert len(resolved) == 2500
    assert sorted(resolved) == sorted(paths)


@pytest.mark.asyncio
async def test_warm_paths_reports_progress_on_worker_status():
    """_warm_paths reports each batch offset and the final total on worker.scan_status."""
    paths = [f"/lib/photos/{index}.jpg" for index in range(2500)]
    resolved: list[str] = []

    def resolve(path: str) -> str:
        resolved.append(path)
        return path

    worker = _FakeWorker()
    await _warm_paths(paths, resolve, worker)

    assert len(resolved) == 2500
    messages = worker.scan_status.written
    # One progress message per 1000-path batch plus the final summary.
    assert messages[:3] == [
        "正在核对图库路径 0/2500",
        "正在核对图库路径 1000/2500",
        "正在核对图库路径 2000/2500",
    ]
    assert messages[-1] == "已核对图库路径 2500/2500"
    assert worker.scan_status["message"] == "已核对图库路径 2500/2500"


@pytest.mark.asyncio
async def test_warm_paths_without_worker_still_resolves_all_paths():
    """_warm_paths works without a worker (no progress reporting)."""
    paths = [f"/lib/photos/{index}.jpg" for index in range(5)]
    resolved: list[str] = []

    def resolve(path: str) -> str:
        resolved.append(path)
        return path

    await _warm_paths(paths, resolve)

    assert resolved == paths


def test_scan_filter_limits_paths_to_configured_roots():
    """_scan_filter keeps paths under a root and drops paths outside of it."""
    calls: list[str] = []

    def resolve(path: str) -> str:
        calls.append(path)
        return path.replace("\\", "/")

    in_scope = _scan_filter(["/lib/photos"], resolve)

    assert in_scope("/lib/photos/2024/a.jpg") is True
    assert in_scope("/lib/photos") is True
    assert in_scope("/lib/other/a.jpg") is False
    assert in_scope("/other/a.jpg") is False
    # A sibling directory sharing the prefix is not inside the root.
    assert in_scope("/lib/photos2/a.jpg") is False


def test_scan_filter_resolves_root_and_every_checked_path():
    """_scan_filter resolves the roots once and every path passed to the filter."""
    calls: list[str] = []

    def resolve(path: str) -> str:
        calls.append(path)
        return path

    in_scope = _scan_filter(["/lib/photos"], resolve)

    # The roots are resolved when the filter is built.
    assert calls == ["/lib/photos"]

    assert in_scope("/lib/photos/a.jpg") is True
    assert in_scope("/lib/photos/a.jpg") is True
    # Each checked path is resolved; the containment decision is cached afterwards.
    assert calls == ["/lib/photos", "/lib/photos/a.jpg", "/lib/photos/a.jpg"]
