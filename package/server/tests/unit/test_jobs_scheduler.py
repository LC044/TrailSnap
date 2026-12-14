"""Unit tests for app/service/scheduler.py (JobScheduler).

JobScheduler is a thin wrapper over APScheduler. We don't let it actually
fire jobs in tests — instead we assert that the right trigger type is
registered with the right name, that disabled / invalid schedules are
skipped, and that start/stop transitions are safe.
"""

from unittest.mock import MagicMock, patch

import pytest

from app.service.scheduler import JobScheduler


pytestmark = [pytest.mark.smoke, pytest.mark.module_scheduler]


@pytest.fixture
def fresh_scheduler():
    """Build a JobScheduler but do NOT start it."""
    return JobScheduler()


def test_register_cron_job_with_empty_expr_is_skipped(fresh_scheduler):
    fn = MagicMock()
    assert fresh_scheduler.register_cron_job("noop", None, fn) is False
    assert fresh_scheduler.register_cron_job("noop", "", fn) is False
    # No jobs were added to the underlying scheduler.
    assert fresh_scheduler._scheduler.get_jobs() == []


def test_register_cron_job_with_invalid_expr_returns_false(fresh_scheduler):
    fn = MagicMock()
    # "not-a-cron" has the wrong number of fields and should fail.
    assert fresh_scheduler.register_cron_job("bad", "not-a-cron", fn) is False


def test_register_cron_job_with_valid_expr_returns_true(fresh_scheduler):
    fn = MagicMock()
    assert fresh_scheduler.register_cron_job("every-5m", "*/5 * * * *", fn) is True
    jobs = fresh_scheduler._scheduler.get_jobs()
    assert len(jobs) == 1
    assert jobs[0].id == "every-5m"


def test_register_cron_job_with_same_id_uses_replace_existing(fresh_scheduler):
    """Two registrations with the same id must not crash; replace_existing is on.

    We only assert the call returns True both times — APScheduler''s
    internal ``replace_existing`` behaviour depends on whether the
    scheduler is started yet, which is an implementation detail we
    don''t want to pin.
    """
    fn_a = MagicMock()
    fn_b = MagicMock()
    assert fresh_scheduler.register_cron_job("once", "0 * * * *", fn_a) is True
    assert fresh_scheduler.register_cron_job("once", "*/10 * * * *", fn_b) is True


def test_register_interval_job_returns_true(fresh_scheduler):
    fn = MagicMock()
    assert fresh_scheduler.register_interval_job("scan", seconds=60, fn=fn) is True
    jobs = fresh_scheduler._scheduler.get_jobs()
    assert len(jobs) == 1
    assert jobs[0].id == "scan"


def test_register_interval_job_with_next_run_time_passes_kwarg(fresh_scheduler):
    from datetime import datetime, timezone

    fn = MagicMock()
    nrt = datetime(2030, 1, 1, tzinfo=timezone.utc)
    assert fresh_scheduler.register_interval_job("scan", seconds=300, fn=fn, next_run_time=nrt) is True
    jobs = fresh_scheduler._scheduler.get_jobs()
    assert jobs[0].next_run_time == nrt


def test_register_once_job_uses_date_trigger(fresh_scheduler):
    from datetime import datetime, timezone
    from apscheduler.triggers.date import DateTrigger

    run_time = datetime(2030, 1, 1, tzinfo=timezone.utc)
    assert fresh_scheduler.register_once_job("color_reanalysis", run_time, MagicMock()) is True
    job = fresh_scheduler._scheduler.get_jobs()[0]
    assert job.id == "color_reanalysis"
    assert isinstance(job.trigger, DateTrigger)
    assert job.trigger.run_date == run_time


def test_start_is_idempotent(fresh_scheduler):
    with patch.object(fresh_scheduler._scheduler, "start") as start_call:
        fresh_scheduler.start()
        fresh_scheduler.start()  # second call is a no-op
    start_call.assert_called_once()
    assert fresh_scheduler._started is True


def test_stop_when_never_started_is_noop(fresh_scheduler):
    # Should not raise.
    fresh_scheduler.stop()
    assert fresh_scheduler._started is False


def test_stop_after_start_shuts_down_scheduler(fresh_scheduler):
    with patch.object(fresh_scheduler._scheduler, "start"):
        fresh_scheduler.start()
    with patch.object(fresh_scheduler._scheduler, "shutdown") as shutdown_call:
        fresh_scheduler.stop()
    shutdown_call.assert_called_once_with(wait=False)
    assert fresh_scheduler._started is False


def test_stop_swallows_shutdown_exception(fresh_scheduler):
    with patch.object(fresh_scheduler._scheduler, "start"):
        fresh_scheduler.start()
    with patch.object(fresh_scheduler._scheduler, "shutdown", side_effect=RuntimeError("boom")):
        # Must not raise.
        fresh_scheduler.stop()
    assert fresh_scheduler._started is False


def test_apscheduler_routine_info_logs_are_suppressed_while_warnings_remain(monkeypatch, tmp_path):
    import json
    import logging
    from app.core import logger as logger_module

    root = logging.getLogger()
    named = ["uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"]
    aps_names = ["apscheduler", "apscheduler.scheduler", "apscheduler.executors.default"]
    old_handlers = {name: list(logging.getLogger(name).handlers) for name in named}
    old_levels = {name: logging.getLogger(name).level for name in aps_names}
    old_root_handlers = list(root.handlers)
    monkeypatch.setattr(logger_module, "LOG_DIR", str(tmp_path))

    try:
        for name in aps_names:
            logging.getLogger(name).setLevel(logging.NOTSET)
        scheduler = JobScheduler()
        assert scheduler is not None
        assert logging.getLogger("apscheduler.executors.default").getEffectiveLevel() >= logging.WARNING

        listener = logger_module.setup_logging(filename="scheduler-noise")
        logging.getLogger("apscheduler.executors.default").info(
            'Running job "ExternalGalleryWatcher.tick (trigger: interval[0:00:02])"',
        )
        logging.getLogger("apscheduler.executors.default").info(
            'Job "ExternalGalleryWatcher.tick" executed successfully',
        )
        logging.getLogger("apscheduler.executors.default").warning(
            'Run time of job "ExternalGalleryWatcher.tick" was missed by 0:00:05',
        )
        logging.getLogger("app.service.scheduler").info("JobScheduler started.")
        listener.stop()

        log_files = list(tmp_path.glob("scheduler-noise-*.log"))
        assert len(log_files) == 1
        messages = [
            json.loads(line)["message"]
            for line in log_files[0].read_text(encoding="utf-8").splitlines()
        ]
        assert not any("Running job" in msg or "executed successfully" in msg for msg in messages)
        assert any("was missed by" in msg for msg in messages)
        assert "JobScheduler started." in messages
    finally:
        root.handlers = old_root_handlers
        for name, handlers in old_handlers.items():
            logging.getLogger(name).handlers = handlers
        for name, level in old_levels.items():
            logging.getLogger(name).setLevel(level)
