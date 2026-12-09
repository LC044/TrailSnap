"""2026-12-10 nightly coverage for ``app/service/reference_data.py``.

The unified reference-data lifecycle fans out to two independent datasets
(scenes and railway).  A failure of one scheduler/waiter must never abort the
other, and the shared file lock must keep a stable name so concurrent workers
serialize on the same file.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.service import reference_data, scene_seed

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


def _fake_railway_module(**overrides):
    calls: dict[str, int] = {"start": 0, "wait": 0, "state": 0}
    module = SimpleNamespace(
        start_background_initialization=lambda: calls.__setitem__("start", calls["start"] + 1),
        wait_for_initialization=lambda: calls.__setitem__("wait", calls["wait"] + 1),
        get_initialization_state=lambda: "ready",
    )
    for name, value in overrides.items():
        setattr(module, name, value)
    return module, calls


def test_start_background_initialization_isolates_scenes_scheduler_failure(monkeypatch):
    """A scheduler that raises synchronously must not stop the railway dataset."""
    railway, calls = _fake_railway_module()
    monkeypatch.setattr(reference_data, "_railway_initialization_module", lambda: railway)
    monkeypatch.setattr(
        scene_seed,
        "start_background_initialization",
        lambda: (_ for _ in ()).throw(RuntimeError("scene scheduler unavailable")),
    )

    reference_data.start_background_initialization()

    assert calls["start"] == 1


def test_start_background_initialization_isolates_railway_scheduler_failure(monkeypatch):
    """The scenes dataset still starts even when the railway scheduler explodes."""
    railway, calls = _fake_railway_module(
        start_background_initialization=lambda: (_ for _ in ()).throw(RuntimeError("railway scheduler unavailable"))
    )
    monkeypatch.setattr(reference_data, "_railway_initialization_module", lambda: railway)
    scenes: list[int] = []
    monkeypatch.setattr(scene_seed, "start_background_initialization", lambda: scenes.append(1))

    reference_data.start_background_initialization()

    assert scenes == [1]
    assert calls["start"] == 0


def test_wait_for_initialization_isolates_waiter_failure(monkeypatch):
    """A failing waiter is logged and the remaining dataset is still awaited."""
    railway, calls = _fake_railway_module()
    monkeypatch.setattr(reference_data, "_railway_initialization_module", lambda: railway)
    monkeypatch.setattr(
        scene_seed,
        "wait_for_initialization",
        lambda: (_ for _ in ()).throw(RuntimeError("scene waiter failed")),
    )

    reference_data.wait_for_initialization()

    assert calls["wait"] == 1


def test_get_initialization_states_reports_every_dataset(monkeypatch):
    railway, _ = _fake_railway_module(get_initialization_state=lambda: "pending")
    monkeypatch.setattr(reference_data, "_railway_initialization_module", lambda: railway)
    monkeypatch.setattr(scene_seed, "get_initialization_state", lambda: "ready")

    assert reference_data.get_initialization_states() == {"scenes": "ready", "railway": "pending"}


def test_reference_file_lock_keeps_single_lock_suffix(tmp_path: Path):
    """A lock name already ending in ``.lock`` must not become ``.lock.lock``."""
    with reference_data.reference_file_lock("shared-seed.lock", data_dir=tmp_path) as lock_path:
        assert lock_path == tmp_path / "shared-seed.lock"
        assert lock_path.is_file()

    with reference_data.reference_file_lock("shared-seed", data_dir=tmp_path) as lock_path:
        assert lock_path == tmp_path / "shared-seed.lock"


def test_reference_file_lock_defaults_to_configured_data_dir(tmp_path: Path, monkeypatch):
    """Without an explicit data directory the lock follows the app data dir."""
    from app.core import paths

    monkeypatch.setattr(paths, "DATA_DIR", str(tmp_path / "app-data"))

    with reference_data.reference_file_lock("shared-seed") as lock_path:
        assert lock_path == tmp_path / "app-data" / "shared-seed.lock"
        assert lock_path.is_file()
