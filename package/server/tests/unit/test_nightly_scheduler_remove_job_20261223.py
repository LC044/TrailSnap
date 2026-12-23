"""Nightly coverage for ``app.service.scheduler.JobScheduler`` gaps.

REQ-324 (#617) added an APScheduler log-noise guard to ``JobScheduler.__init__``
and the wrapper exposes a ``remove_job`` helper that was never exercised by any
existing test file.  Two behaviours are pinned here:

1. ``remove_job`` is a no-op (``False``) for an unknown job, removes a known
   job (``True``), and swallows an APScheduler-side failure (``False``) so a
   stale job name can never crash the caller.
2. ``JobScheduler.__init__`` only *raises* the APScheduler logger level when it
   is still ``NOTSET``.  An operator (or another library) that already picked a
   level keeps it -- the scheduler must not silently re-raise ``ERROR`` to
   ``WARNING`` or, worse, demote an explicit ``DEBUG``.
"""

import logging
from unittest.mock import MagicMock, patch

import pytest

from app.service.scheduler import JobScheduler


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


APS_LOGGER_NAMES = ("apscheduler", "apscheduler.scheduler", "apscheduler.executors.default")


@pytest.fixture
def scheduler():
    """A JobScheduler that was never started (no APScheduler threads)."""
    return JobScheduler()


# --- remove_job -----------------------------------------------------------

def test_remove_job_returns_false_when_job_is_absent(scheduler):
    """Removing an unknown job id is a no-op that reports ``False``."""
    with patch.object(scheduler._scheduler, "remove_job") as remove:
        assert scheduler.remove_job("never-registered") is False
    remove.assert_not_called()


def test_remove_job_removes_a_registered_job(scheduler):
    """A registered job is dropped from APScheduler and reported as removed."""
    assert scheduler.register_cron_job("scan", "*/5 * * * *", MagicMock()) is True
    assert scheduler.remove_job("scan") is True
    assert scheduler._scheduler.get_job("scan") is None


def test_remove_job_swallows_scheduler_failure(scheduler):
    """An APScheduler-side failure is logged, never raised at the caller."""
    assert scheduler.register_cron_job("scan", "*/5 * * * *", MagicMock()) is True
    with patch.object(scheduler._scheduler, "remove_job", side_effect=RuntimeError("boom")):
        assert scheduler.remove_job("scan") is False


# --- APScheduler logger level guard ---------------------------------------

def test_init_raises_notset_apscheduler_loggers_to_warning():
    """Loggers left at ``NOTSET`` are raised to ``WARNING``."""
    old_levels = {name: logging.getLogger(name).level for name in APS_LOGGER_NAMES}
    try:
        for name in APS_LOGGER_NAMES:
            logging.getLogger(name).setLevel(logging.NOTSET)
        JobScheduler()
        for name in APS_LOGGER_NAMES:
            assert logging.getLogger(name).level == logging.WARNING
    finally:
        for name, level in old_levels.items():
            logging.getLogger(name).setLevel(level)


def test_init_keeps_an_explicitly_configured_apscheduler_level():
    """An explicitly chosen level survives ``JobScheduler()`` construction."""
    old_levels = {name: logging.getLogger(name).level for name in APS_LOGGER_NAMES}
    try:
        for name in APS_LOGGER_NAMES:
            logging.getLogger(name).setLevel(logging.ERROR)
        JobScheduler()
        for name in APS_LOGGER_NAMES:
            assert logging.getLogger(name).level == logging.ERROR
    finally:
        for name, level in old_levels.items():
            logging.getLogger(name).setLevel(level)

