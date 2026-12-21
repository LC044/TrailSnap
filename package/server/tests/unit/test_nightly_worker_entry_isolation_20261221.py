"""Nightly coverage for the zero-dependency worker entry point.

Introduced by #612 (REQ-321): ``app/worker_entry.py`` is the spawn target for
the background worker so the API process never imports the heavy ML task
strategy chain (``app.worker`` -> ``app.service.task_worker`` -> sklearn /
scipy / torch). The module must therefore import nothing heavy at module
level and only pull ``app.worker`` in when the entry function actually runs.

GitHub PR CI executes this file; no local test run is required.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pytest


pytestmark = [pytest.mark.smoke]

SERVER_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# app/worker_entry.py -- module import isolation
# ---------------------------------------------------------------------------


def test_worker_entry_import_does_not_pull_the_heavy_worker_chain():
    """Importing the spawn target must not import ``app.worker`` or ML deps.

    The spawn target is imported by the API process to build the worker
    process. If it imported ``app.worker`` eagerly, the API process would pay
    the sklearn/scipy import cost (and the fork deadlock risk) on every
    startup, which is exactly what REQ-321 removed.
    """
    code = (
        "import sys\n"
        "import app.worker_entry as entry\n"
        "heavy = sorted(\n"
        "    m for m in sys.modules\n"
        "    if m == 'app.worker' or m.startswith('app.worker.')\n"
        "    or m in ('sklearn', 'scipy', 'torch')\n"
        ")\n"
        "assert not heavy, heavy\n"
        "assert not hasattr(entry, 'run_worker')\n"
        "print('OK')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(SERVER_ROOT),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, (
        f"worker_entry import pulled heavy modules\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert "OK" in result.stdout


# ---------------------------------------------------------------------------
# app/worker_entry.py -- lazy delegation
# ---------------------------------------------------------------------------


def test_run_worker_entry_delegates_to_worker_run_worker(monkeypatch):
    """The entry forwards the queue/stop/wake objects to ``run_worker``."""
    from app import worker_entry

    calls = []

    def fake_run_worker(event_queue=None, shutdown_event=None, wake_event=None):
        calls.append((event_queue, shutdown_event, wake_event))

    fake_module = ModuleType("app.worker")
    fake_module.run_worker = fake_run_worker
    monkeypatch.setitem(sys.modules, "app.worker", fake_module)

    event_queue = MagicMock(name="event_queue")
    stop_event = MagicMock(name="stop_event")
    wake_event = MagicMock(name="wake_event")

    worker_entry.run_worker_entry(event_queue, stop_event, wake_event)

    assert calls == [(event_queue, stop_event, wake_event)]


def test_run_worker_entry_propagates_worker_failure(monkeypatch):
    """A failing worker must not be silently swallowed by the entry point."""
    from app import worker_entry

    def boom(event_queue=None, shutdown_event=None, wake_event=None):
        raise RuntimeError("worker crashed")

    fake_module = ModuleType("app.worker")
    fake_module.run_worker = boom
    monkeypatch.setitem(sys.modules, "app.worker", fake_module)

    with pytest.raises(RuntimeError, match="worker crashed"):
        worker_entry.run_worker_entry(MagicMock(), MagicMock(), MagicMock())
