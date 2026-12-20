"""Unit tests for app/service/tasks/scan.py ``_warm_paths``.

REQ-327 (master c6d13886) moved gallery path canonicalisation off the
event loop: every batch of remote paths is resolved inside
``asyncio.to_thread`` so a slow SMB share cannot stall the API, and the
scan worker reports progress between batches so the task can be
cancelled while a batch is in flight.

This file pins the observable contract of that helper:

  * every path is resolved exactly once, in order
  * resolution happens off the event loop thread
  * paths are resolved in batches of at most 1000
  * the worker message advances once per batch and ends with the
    "已核对" summary line
  * an empty path list is a no-op that still reports the summary
  * resolver errors surface instead of being swallowed
"""

import asyncio
import threading
from types import SimpleNamespace

import pytest

from app.service.tasks.scan import _warm_paths


pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


class _Status(dict):
    """``worker.scan_status`` that records every message assignment."""

    def __init__(self):
        super().__init__()
        self.messages = []

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key == "message":
            self.messages.append(value)


def _worker():
    status = _Status()
    return SimpleNamespace(scan_status=status), status


class TestWarmPaths:
    @pytest.mark.asyncio
    async def test_resolves_every_path_once_in_order(self):
        seen = []

        await _warm_paths([f"E:/p/{i}.jpg" for i in range(5)], seen.append)

        assert seen == [f"E:/p/{i}.jpg" for i in range(5)]

    @pytest.mark.asyncio
    async def test_resolution_runs_off_the_event_loop_thread(self):
        """A blocking SMB resolve must not run on the loop thread."""
        loop_thread = threading.get_ident()
        threads = []

        await _warm_paths(["E:/p/a.jpg"], lambda p: threads.append(threading.get_ident()))

        assert threads and all(tid != loop_thread for tid in threads)

    @pytest.mark.asyncio
    async def test_paths_are_resolved_in_batches_of_at_most_1000(self):
        batches = []
        original_to_thread = asyncio.to_thread

        async def spy(func, *args, **kwargs):
            batches.append(list(args[0]))
            return await original_to_thread(func, *args, **kwargs)

        paths = [f"E:/p/{i}.jpg" for i in range(2500)]

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(asyncio, "to_thread", spy)
            await _warm_paths(paths, lambda p: None)

        assert [len(b) for b in batches] == [1000, 1000, 500]
        assert [p for b in batches for p in b] == paths

    @pytest.mark.asyncio
    async def test_worker_message_advances_per_batch_and_finishes(self):
        worker, status = _worker()
        paths = [f"E:/p/{i}.jpg" for i in range(2500)]

        await _warm_paths(paths, lambda p: None, worker)

        assert status.messages == [
            "正在核对图库路径 0/2500",
            "正在核对图库路径 1000/2500",
            "正在核对图库路径 2000/2500",
            "已核对图库路径 2500/2500",
        ]

    @pytest.mark.asyncio
    async def test_worker_is_optional(self):
        seen = []

        await _warm_paths(["E:/p/a.jpg"], seen.append, None)

        assert seen == ["E:/p/a.jpg"]

    @pytest.mark.asyncio
    async def test_empty_paths_still_reports_summary(self):
        worker, status = _worker()
        resolved = []

        await _warm_paths([], resolved.append, worker)

        assert resolved == []
        assert status.messages == ["已核对图库路径 0/0"]

    @pytest.mark.asyncio
    async def test_resolver_error_propagates(self):
        def boom(path):
            raise OSError("SMB unavailable")

        with pytest.raises(OSError):
            await _warm_paths(["E:/p/a.jpg"], boom)

    @pytest.mark.asyncio
    async def test_duplicate_paths_are_resolved_each_time(self):
        """The helper performs a warm-up pass; de-duplication is the
        caller's job (it owns the cached resolver)."""
        seen = []

        await _warm_paths(["E:/p/a.jpg", "E:/p/a.jpg"], seen.append)

        assert seen == ["E:/p/a.jpg", "E:/p/a.jpg"]
