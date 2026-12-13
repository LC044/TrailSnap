"""Lightweight spawn target for TaskWorker so the API process never imports heavy ML strategies."""

from __future__ import annotations


def run_worker_entry(event_queue, stop_event, wake_event) -> None:
    from app.worker import run_worker

    run_worker(event_queue, stop_event, wake_event)
