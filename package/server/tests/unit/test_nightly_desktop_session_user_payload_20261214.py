"""Unit tests for the desktop-session handshake user payload (REQ-321).

Covers ``app/api/auth.py::create_desktop_session`` returning the inline
``user`` object: the normal ``UserResponse.model_validate`` path and the
fallback branch used when the desktop session returns a lightweight user
stub that cannot be validated. ``app.schemas.token.DesktopSessionToken``
keeps ``user`` optional so older clients stay compatible.

No DB is touched: ``ensure_desktop_admin`` is patched.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.api import auth as auth_api
from app.schemas.token import DesktopSessionToken


pytestmark = [pytest.mark.smoke, pytest.mark.module_user]


def _full_user():
    """A desktop admin that satisfies ``UserResponse`` validation."""
    return SimpleNamespace(
        id=uuid4(),
        username="admin",
        email="admin@example.com",
        nickname="Admin",
        avatar=None,
        is_active=True,
        is_superuser=True,
        failed_login_attempts=0,
        last_failed_login=None,
        lockout_until=None,
        security_question=None,
    )


def _stub_user():
    """A lightweight stub: missing fields make model_validate fail."""
    return SimpleNamespace(id=uuid4(), username="admin", email="admin@example.com")


def _call_desktop_session(user):
    with patch.dict("os.environ", {"TS_DESKTOP_SESSION_SECRET": "HANDSHAKE"}), \
         patch("app.db.bootstrap.is_desktop_mode", return_value=True), \
         patch("app.db.bootstrap.ensure_desktop_admin", return_value=user), \
         patch.object(auth_api.security, "create_access_token", return_value="DESKTOP_JWT"):
        return auth_api.create_desktop_session(db=MagicMock(), desktop_secret="HANDSHAKE")


# ----------------------- inline user payload -----------------------


def test_desktop_session_includes_validated_user_payload():
    """A fully populated admin is validated into the response payload."""
    user = _full_user()

    response = _call_desktop_session(user)

    assert response.code == 0
    assert response.data["access_token"] == "DESKTOP_JWT"
    assert response.data["token_type"] == "bearer"
    payload = response.data["user"].model_dump()
    assert str(payload["id"]) == str(user.id)
    assert payload["username"] == "admin"
    assert payload["is_superuser"] is True


def test_desktop_session_falls_back_for_lightweight_user_stub():
    """A stub that fails validation still yields a usable user payload."""
    user = _stub_user()

    response = _call_desktop_session(user)

    payload = response.data["user"].model_dump()
    assert str(payload["id"]) == str(user.id)
    assert payload["username"] == "admin"
    assert payload["email"] == "admin@example.com"
    # Missing attributes fall back to documented defaults.
    assert payload["is_active"] is True
    assert payload["is_superuser"] is False
    assert payload["failed_login_attempts"] == 0
    assert payload["lockout_until"] is None


def test_desktop_session_fallback_coerces_login_failure_counter():
    """A stub whose counter is not an int is coerced by the fallback branch."""
    user = SimpleNamespace(
        id=uuid4(),
        username="admin",
        email="admin@example.com",
        failed_login_attempts="3",
    )

    response = _call_desktop_session(user)

    payload = response.data["user"].model_dump()
    assert payload["failed_login_attempts"] == 3
    assert payload["is_active"] is True


# ----------------------- DesktopSessionToken schema -----------------------


def test_desktop_session_token_user_is_optional():
    """``user`` stays optional so legacy clients can omit it."""
    token = DesktopSessionToken(access_token="JWT", token_type="bearer")

    assert token.user is None
    assert token.access_token == "JWT"


def test_desktop_session_token_carries_user_payload():
    token = DesktopSessionToken(
        access_token="JWT",
        token_type="bearer",
        user={"id": str(uuid4()), "username": "admin"},
    )

    assert token.user["username"] == "admin"


