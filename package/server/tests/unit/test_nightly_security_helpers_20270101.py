"""Unit tests for the 2027-01-01 security-fix helpers.

Covers small, deterministic helpers introduced by the security batch
(PR #660):

* ``app.api.deps.get_current_superuser`` -> administrator gate
* ``app.api.settings._safe_map_data_path`` -> map CSV path-traversal guard
* ``app.utils.rg_country_names.localize_country_name`` -> ISO code -> 中文国名

These are pure helpers (no live Postgres / no network), so they are exercised
directly instead of through the HTTP layer.
"""

import os
import tempfile

# ``app.api.*`` imports ``app.db.session``, which requires a database URL at
# import time. Provide an inert SQLite URL when the environment does not
# already define one (no schema is ever created).
os.environ.setdefault(
    "TS_DB_URL",
    "sqlite:///" + os.path.join(tempfile.gettempdir(), "trailsnap_nightly_probe.db"),
)

import pytest
from fastapi import HTTPException

from app.api import deps as deps_api
from app.api import settings as settings_api
from app.utils.rg_country_names import localize_country_name


pytestmark = [pytest.mark.smoke]


# --------------------------- get_current_superuser ---------------------------


def _user(**kwargs):
    from types import SimpleNamespace

    return SimpleNamespace(**kwargs)


def test_get_current_superuser_returns_admin_unchanged():
    admin = _user(id="admin-1", is_superuser=True)
    assert deps_api.get_current_superuser(admin) is admin


def test_get_current_superuser_rejects_regular_user():
    with pytest.raises(HTTPException) as exc_info:
        deps_api.get_current_superuser(_user(id="u-1", is_superuser=False))
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Administrator privileges required"


def test_get_current_superuser_rejects_user_without_flag():
    # Users loaded from a payload without the flag must not be treated as admins.
    with pytest.raises(HTTPException) as exc_info:
        deps_api.get_current_superuser(_user(id="u-2"))
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Administrator privileges required"


# ----------------------------- _safe_map_data_path ---------------------------


@pytest.mark.parametrize(
    "evil_filename",
    [
        "",
        "..",
        "../outside.csv",
        "..\\outside.csv",
        "sub/CN.csv",
        "sub\\CN.csv",
        "/etc/evil.csv",
        "a\x00.csv",
        "a..b.csv",
    ],
)
def test_safe_map_data_path_rejects_unsafe_filenames(monkeypatch, tmp_path, evil_filename):
    data_dir = tmp_path / "rg_data"
    data_dir.mkdir()
    monkeypatch.setattr(settings_api, "RG_DATA_DIR", str(data_dir))

    with pytest.raises(HTTPException) as exc_info:
        settings_api._safe_map_data_path(evil_filename)
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Invalid filename"


def test_safe_map_data_path_returns_path_inside_data_dir(monkeypatch, tmp_path):
    data_dir = tmp_path / "rg_data"
    data_dir.mkdir()
    monkeypatch.setattr(settings_api, "RG_DATA_DIR", str(data_dir))

    resolved = settings_api._safe_map_data_path("CN.csv")
    assert resolved == os.path.realpath(os.path.join(str(data_dir), "CN.csv"))
    assert os.path.dirname(resolved) == os.path.realpath(str(data_dir))


def test_safe_map_data_path_rejects_symlink_escape(monkeypatch, tmp_path):
    import os as _os

    data_dir = tmp_path / "rg_data"
    data_dir.mkdir()
    outside = tmp_path / "outside.csv"
    outside.write_text("keep")
    monkeypatch.setattr(settings_api, "RG_DATA_DIR", str(data_dir))

    real_realpath = _os.path.realpath

    def _fake_realpath(path):
        if _os.path.basename(str(path)) == "link.csv":
            return str(outside)
        return real_realpath(path)

    monkeypatch.setattr(_os.path, "realpath", _fake_realpath)

    with pytest.raises(HTTPException) as exc_info:
        settings_api._safe_map_data_path("link.csv")
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Invalid filename"
    assert outside.read_text() == "keep"


def test_safe_map_data_path_allows_symlink_inside_data_dir(monkeypatch, tmp_path):
    data_dir = tmp_path / "rg_data"
    data_dir.mkdir()
    inner = data_dir / "inner.csv"
    inner.write_text("x")
    monkeypatch.setattr(settings_api, "RG_DATA_DIR", str(data_dir))

    resolved = settings_api._safe_map_data_path("inner.csv")
    assert resolved == os.path.realpath(str(inner))


# --------------------------- localize_country_name ---------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("KR", "韩国"),
        ("kr", "韩国"),
        ("  kr  ", "韩国"),
        ("CN", "中国"),
        ("KP", "朝鲜"),
    ],
)
def test_localize_country_name_maps_iso_codes(raw, expected):
    assert localize_country_name(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ZZ", "ZZ"),
        ("USA", "USA"),
        ("中国", "中国"),
        ("Germany", "Germany"),
        ("", ""),
        (None, ""),
    ],
)
def test_localize_country_name_keeps_unknown_and_non_code_values(raw, expected):
    assert localize_country_name(raw) == expected
