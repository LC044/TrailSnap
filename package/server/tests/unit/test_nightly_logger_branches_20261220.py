"""Coverage for the ``app/core/logger.py`` branch gaps (REQ-324).

The daily-size rotating file handler plus the JSON formatter are the
observability backbone of the server, and REQ-324 reworked the logging setup
to silence the high-frequency APScheduler ticks while keeping the missed-run
warnings.  Before this module only the happy path was pinned, so the branches
that decide *how* a log record is rendered and *which* logger is called were
uncovered:

* ``JSONFormatter`` defaults, ``extra`` overrides and ``exc_info`` payloads;
* ``log_operation`` level dispatch (info/warn/warning/debug/error), the
  case-insensitive level, the unknown-level no-op and the ``exc_info`` path;
* ``DailySizeRotatingFileHandler`` filename derivation, retention cleanup and
  the date rollover that swaps the active file;
* ``setup_logging`` handler wiring (root queue handler, uvicorn/fastapi
  loggers re-pointed at the queue, APScheduler demoted to WARNING).
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
import time
from datetime import date, timedelta

import pytest

from app.core import logger as logger_module


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


def _record(level: int = logging.INFO, msg: str = "hello", args=None, exc_info=None):
    return logging.LogRecord("app", level, __file__, 1, msg, args or (), exc_info)


def test_json_formatter_uses_defaults_without_extra():
    formatter = logger_module.JSONFormatter()

    payload = json.loads(formatter.format(_record(msg="plain message")))

    assert payload["message"] == "plain message"
    assert payload["level"] == "INFO"
    assert payload["operation"] == "N/A"
    assert payload["params"] == {}
    assert payload["result"] == "N/A"
    assert "stack_trace" not in payload
    # "YYYY-MM-DD HH:MM:SS.mmm"
    assert len(payload["timestamp"]) == len("2026-01-01 00:00:00.000")


def test_json_formatter_prefers_extra_fields_and_keeps_unicode():
    formatter = logger_module.JSONFormatter()

    record = _record(level=logging.WARNING, msg="rich %s", args=("消息",))
    record.operation = "sync"
    record.params = {"a": 1}
    record.result = "ok"

    raw = formatter.format(record)
    payload = json.loads(raw)

    assert payload["operation"] == "sync"
    assert payload["params"] == {"a": 1}
    assert payload["result"] == "ok"
    assert payload["level"] == "WARNING"
    assert payload["message"] == "rich 消息"
    # ensure_ascii=False keeps the CJK payload readable in the log file
    assert "消息" in raw


def test_json_formatter_adds_stack_trace_for_exceptions():
    formatter = logger_module.JSONFormatter()

    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()

    payload = json.loads(formatter.format(_record(exc_info=exc_info)))

    assert "stack_trace" in payload
    assert "ValueError: boom" in payload["stack_trace"]


@pytest.fixture()
def app_logger_calls(monkeypatch):
    """Capture the logger calls issued by ``log_operation``."""
    logger = logging.getLogger("app")
    calls: list[tuple[str, str, tuple, dict]] = []

    def _make(method_name):
        def _recorder(message, *args, **kwargs):
            calls.append((method_name, message, args, kwargs))

        return _recorder

    for method_name in ("info", "warning", "debug", "error"):
        monkeypatch.setattr(logger, method_name, _make(method_name))

    return calls


def test_log_operation_dispatches_each_level(app_logger_calls):
    logger_module.log_operation("info", "i", operation="op", params={"x": 1}, result=2)
    logger_module.log_operation("warn", "w")
    logger_module.log_operation("warning", "ww")
    logger_module.log_operation("debug", "d")
    logger_module.log_operation("error", "e")

    assert [call[0] for call in app_logger_calls] == [
        "info",
        "warning",
        "warning",
        "debug",
        "error",
    ]
    assert [call[1] for call in app_logger_calls] == ["i", "w", "ww", "d", "e"]


def test_log_operation_is_case_insensitive_and_normalises_extra(app_logger_calls):
    logger_module.log_operation("INFO", "shout", operation="op")

    method, message, args, kwargs = app_logger_calls[0]
    assert method == "info"
    assert message == "shout"
    assert args == ()
    assert kwargs["extra"] == {"operation": "op", "params": {}, "result": "N/A"}


def test_log_operation_stringifies_result_and_defaults_params(app_logger_calls):
    logger_module.log_operation("info", "m", params=None, result={"k": "v"})

    extra = app_logger_calls[0][3]["extra"]
    assert extra["params"] == {}
    assert extra["result"] == "{'k': 'v'}"


def test_log_operation_unknown_level_is_a_noop(app_logger_calls):
    logger_module.log_operation("trace", "ignored")
    logger_module.log_operation("", "ignored too")

    assert app_logger_calls == []


def test_log_operation_error_carries_exc_info(app_logger_calls):
    boom = ValueError("kaboom")

    logger_module.log_operation("error", "failed", error=boom)

    method, _message, _args, kwargs = app_logger_calls[0]
    assert method == "error"
    assert kwargs["exc_info"] is boom


def test_log_operation_error_without_exception_has_no_exc_info(app_logger_calls):
    logger_module.log_operation("error", "failed")

    method, _message, _args, kwargs = app_logger_calls[0]
    assert method == "error"
    assert "exc_info" not in kwargs


def test_daily_handler_filename_uses_the_recorded_date(tmp_path):
    handler = logger_module.DailySizeRotatingFileHandler(
        filename="main", log_dir=str(tmp_path), maxBytes=1024, backupCount=3
    )
    try:
        assert handler._get_filename(date(2026, 12, 20)) == str(
            tmp_path / "main-2026-12-20.log"
        )
        assert handler.current_date == date.today()
    finally:
        handler.close()


def test_daily_handler_cleanup_drops_the_oldest_logs(tmp_path):
    handler = logger_module.DailySizeRotatingFileHandler(
        filename="main", log_dir=str(tmp_path), maxBytes=1024, backupCount=2
    )
    try:
        base = time.time()
        for index, name in enumerate(["a.log", "b.log", "c.log"]):
            stale = tmp_path / name
            stale.write_text("x", encoding="utf-8")
            os.utime(stale, (base + index, base + index))

        # keep the handler's own file the newest one so the retention rule
        # only has to drop the two stale files we created above
        os.utime(handler.baseFilename, (base + 10, base + 10))

        handler._cleanup_logs()

        assert not (tmp_path / "a.log").exists()
        assert not (tmp_path / "b.log").exists()
        assert (tmp_path / "c.log").exists()
        assert len(list(tmp_path.glob("*.log*"))) == 2
    finally:
        handler.close()


def test_daily_handler_rolls_over_when_the_date_changes(tmp_path):
    handler = logger_module.DailySizeRotatingFileHandler(
        filename="main", log_dir=str(tmp_path), maxBytes=1024, backupCount=5
    )
    try:
        handler.current_date = date.today() - timedelta(days=3)

        handler.emit(_record(msg="after rollover"))

        today = date.today()
        expected = tmp_path / f"main-{today.strftime('%Y-%m-%d')}.log"
        assert handler.current_date == today
        assert handler.baseFilename == str(expected)
        assert expected.exists()
        assert "after rollover" in expected.read_text(encoding="utf-8")
    finally:
        handler.close()


def test_setup_logging_wires_queue_handlers_and_demotes_apscheduler(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(logger_module, "LOG_DIR", str(tmp_path))
    root = logging.getLogger()
    original_handlers = root.handlers[:]
    original_level = root.level

    try:
        listener = logger_module.setup_logging("nightly")
        try:
            assert len(root.handlers) == 1
            queue_handler = root.handlers[0]
            assert isinstance(queue_handler, logging.handlers.QueueHandler)
            assert root.level == logging.INFO

            for logger_name in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
                target = logging.getLogger(logger_name)
                assert target.handlers == [queue_handler]
                assert target.propagate is False

            for logger_name in (
                "apscheduler",
                "apscheduler.scheduler",
                "apscheduler.executors.default",
            ):
                assert logging.getLogger(logger_name).level == logging.WARNING
        finally:
            listener.stop()
    finally:
        root.handlers = original_handlers
        root.setLevel(original_level)


