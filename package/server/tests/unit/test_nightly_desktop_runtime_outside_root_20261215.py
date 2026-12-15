"""Nightly coverage for the ``/desktop/runtime`` sample guard (REQ-321).

``app/api/system.py::desktop_runtime_identity`` samples a few photos to prove
the portable library is readable.  The sample loop must never touch
``Path.resolve()`` for photos that live outside the library root: on Windows
``resolve()`` calls ``GetFinalPathNameByHandleW`` which blocks on sleeping
HDDs / NAS mounts and freezes the desktop launch.

The fast path added by REQ-321 therefore compares ``os.path.abspath`` first
and only falls back to ``resolve()`` for candidates that are inside the root.
These tests pin that ordering:

* a photo on an external drive is skipped without any ``resolve()`` call;
* a photo whose ``resolve()`` escapes the root (junction / symlink) is skipped;
* a genuine file inside the root is still counted as available.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


pytestmark = [pytest.mark.smoke]


class _PhotoQuery:
    def __init__(self, photos):
        self._photos = photos

    def limit(self, _count):
        return self

    def all(self):
        return self._photos


class _Session:
    def __init__(self, photos):
        self._photos = photos

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def query(self, _model):
        return _PhotoQuery(self._photos)


def _prepare_library(tmp_path):
    root = tmp_path / "library"
    data_dir = root / "uploads"
    data_dir.mkdir(parents=True)
    (root / "library.json").write_text(
        json.dumps({"libraryId": "lib-1", "pathFormat": 2}), encoding="utf-8"
    )
    return root, data_dir


def _desktop_env(monkeypatch, secret="s3cret"):
    monkeypatch.setenv("TS_DESKTOP", "1")
    monkeypatch.setenv("TS_DESKTOP_SESSION_SECRET", secret)


def _resolve_recorder(monkeypatch, escape_paths=None):
    """Patch ``Path.resolve`` so every call is recorded.

    Paths listed in ``escape_paths`` resolve to a directory outside the library
    root, simulating a junction / symlink that points at another volume.
    """
    real_resolve = Path.resolve
    calls = []
    escape_paths = escape_paths or {}

    def _fake_resolve(self, *args, **kwargs):
        calls.append(str(self))
        for raw, escaped in escape_paths.items():
            if os.path.normcase(str(self)) == os.path.normcase(raw):
                return Path(escaped)
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", _fake_resolve)
    return calls


def test_external_drive_photo_is_skipped_without_resolving_it(monkeypatch, tmp_path):
    """A photo on a sleeping external drive must not trigger ``resolve()``."""
    from app.api import system

    root, data_dir = _prepare_library(tmp_path)
    _desktop_env(monkeypatch)
    monkeypatch.setenv("TS_DATA_DIR", str(data_dir))

    external = "Z:\\external-library\\photo.jpg"
    calls = _resolve_recorder(monkeypatch)

    photos = [SimpleNamespace(file_path=external)]
    with patch("app.db.session.SessionLocal", return_value=_Session(photos)):
        response = system.desktop_runtime_identity(secret="s3cret")

    assert response.code == 0
    assert response.data["sampleAvailable"] == 0
    # The only resolve() allowed here is the library root itself.
    assert external not in calls
    assert not [c for c in calls if "photo.jpg" in c]


def test_photo_inside_root_but_resolving_outside_is_skipped(monkeypatch, tmp_path):
    """A link inside the root that points to another volume stays uncounted."""
    from app.api import system

    root, data_dir = _prepare_library(tmp_path)
    _desktop_env(monkeypatch)
    monkeypatch.setenv("TS_DATA_DIR", str(data_dir))

    outside = tmp_path / "elsewhere" / "photo.jpg"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")

    linked = data_dir / "linked.jpg"
    linked.write_bytes(b"x")

    calls = _resolve_recorder(monkeypatch, escape_paths={str(linked): str(outside)})

    photos = [SimpleNamespace(file_path=str(linked))]
    with patch("app.db.session.SessionLocal", return_value=_Session(photos)):
        response = system.desktop_runtime_identity(secret="s3cret")

    assert response.code == 0
    assert response.data["sampleAvailable"] == 0
    assert str(linked) in calls  # inside the root, so resolve() is still used


def test_photo_inside_the_root_is_still_counted(monkeypatch, tmp_path):
    """The fast path must not skip genuine library files."""
    from app.api import system

    root, data_dir = _prepare_library(tmp_path)
    sample = data_dir / "a.jpg"
    sample.write_bytes(b"x")

    _desktop_env(monkeypatch)
    monkeypatch.setenv("TS_DATA_DIR", str(data_dir))

    photos = [SimpleNamespace(file_path=str(sample))]
    with patch("app.db.session.SessionLocal", return_value=_Session(photos)):
        response = system.desktop_runtime_identity(secret="s3cret")

    assert response.code == 0
    assert response.data["sampleAvailable"] == 1

