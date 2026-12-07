"""Initialize optional railway reference data without blocking authentication."""

import logging
import threading

from fastapi import HTTPException

from app.service.reference_data import reference_file_lock

logger = logging.getLogger(__name__)
_state = "pending"
_thread = None
_lock = threading.Lock()


def get_initialization_state():
    return _state


def require_ready():
    if _state != "ready":
        message = (
            "铁路数据初始化失败，请检查服务器日志并重启服务重试"
            if _state == "failed" else "铁路数据正在初始化，请稍后重试"
        )
        raise HTTPException(status_code=503, detail=message, headers={"Retry-After": "5"})


def _initialize():
    global _state
    try:
        with reference_file_lock("railway-seed"):
            from railway.start import create_database
            create_database()
            from railway.history_seed import ensure_history_seed
            ensure_history_seed()
        _state = "ready"
        logger.info("Railway reference data is ready")
    except Exception:
        _state = "failed"
        logger.exception("Railway initialization failed; authentication remains available")


def start_background_initialization():
    global _thread, _state
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        if _state == "ready":
            return
        _state = "pending"
        _thread = threading.Thread(target=_initialize, name="railway-initialization", daemon=True)
        _thread.start()


def wait_for_initialization():
    """Finish database writes before the desktop data directory is copied."""
    with _lock:
        thread = _thread
    if thread is not None:
        thread.join()
