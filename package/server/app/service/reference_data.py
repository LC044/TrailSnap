"""Unified lifecycle and cross-platform locking for bundled reference datasets."""

from __future__ import annotations

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import time
from typing import Iterator

logger = logging.getLogger(__name__)


@contextmanager
def reference_file_lock(lock_name: str, data_dir: str | Path | None = None) -> Iterator[Path]:
    """Serialize workers sharing a writable data directory using an OS file lock.

    OS locks are automatically released if a process exits midway through an
    import, and closing the file handle upon exit avoids holding open Windows
    handles during offline desktop data-directory migrations.
    """
    from app.core import paths

    base_dir = Path(data_dir) if data_dir is not None else Path(paths.DATA_DIR)
    filename = lock_name if lock_name.endswith(".lock") else f"{lock_name}.lock"
    lock_path = base_dir / filename
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with lock_path.open("a+b") as lock_file:
        if os.name == "nt":
            import msvcrt

            lock_file.write(b"\0")
            lock_file.flush()
            while True:
                lock_file.seek(0)
                try:
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.2)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)

        try:
            yield lock_path
        finally:
            if os.name == "nt":
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _railway_initialization_module():
    import importlib

    return importlib.import_module("railway.initialization")


def start_background_initialization() -> None:
    """Start background seeding/projection for all bundled reference datasets."""
    from app.service import scene_seed

    railway_initialization = _railway_initialization_module()
    for name, starter in (
        ("scenes", scene_seed.start_background_initialization),
        ("railway", railway_initialization.start_background_initialization),
    ):
        try:
            starter()
        except Exception:
            logger.exception("Failed to schedule %s reference data initialization", name)


def wait_for_initialization() -> None:
    """Block until all active reference-data seed/backfill threads finish."""
    from app.service import scene_seed

    railway_initialization = _railway_initialization_module()
    for name, waiter in (
        ("scenes", scene_seed.wait_for_initialization),
        ("railway", railway_initialization.wait_for_initialization),
    ):
        try:
            waiter()
        except Exception:
            logger.exception("Error while waiting for %s reference data initialization", name)


def get_initialization_states() -> dict[str, str]:
    """Return current initialization status across all bundled reference datasets."""
    from app.service import scene_seed

    railway_initialization = _railway_initialization_module()
    return {
        "scenes": scene_seed.get_initialization_state(),
        "railway": railway_initialization.get_initialization_state(),
    }
