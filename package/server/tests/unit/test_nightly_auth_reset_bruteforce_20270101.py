"""Unit tests for the password-reset brute-force protections in app/api/auth.py.

Covers the IP-level rate-limit window handling, forwarded-header parsing and
store eviction, plus the account-level attempt ceiling that refuses a reset
before the security answer is even verified. No DB / real state is touched.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.api import auth as auth_api


pytestmark = [pytest.mark.smoke, pytest.mark.module_user]


def _request(headers=None, client=None):
    return SimpleNamespace(headers=headers or {}, client=client)


# ----------------------- IP level rate limit -----------------------


def test_reset_ip_rate_limit_window_expires_and_resets_counter():
    """A full window elapsing resets the per-IP counter instead of blocking."""
    clock = [1000.0]
    request = _request(headers={"x-forwarded-for": "198.51.100.10"})

    auth_api._reset_ip_store.clear()
    try:
        with patch.object(auth_api, "time", SimpleNamespace(monotonic=lambda: clock[0])):
            for _ in range(auth_api.RESET_IP_CAPACITY):
                auth_api._check_reset_rate_limit(request)

            clock[0] += auth_api.RESET_IP_WINDOW_SECONDS
            # The counter restarted, so the next call is accepted again.
            auth_api._check_reset_rate_limit(request)

        assert auth_api._reset_ip_store["198.51.100.10"] == (1, clock[0])
    finally:
        auth_api._reset_ip_store.clear()


def test_reset_ip_rate_limit_uses_first_forwarded_hop_and_client_fallback():
    """X-Forwarded-For wins (first hop); otherwise the client host is used."""
    forwarded = _request(headers={"x-forwarded-for": "203.0.113.5, 70.41.3.18"})
    direct = _request(client=SimpleNamespace(host="192.0.2.44"))
    anonymous = _request()

    auth_api._reset_ip_store.clear()
    try:
        auth_api._check_reset_rate_limit(forwarded)
        auth_api._check_reset_rate_limit(direct)
        auth_api._check_reset_rate_limit(anonymous)

        assert "203.0.113.5" in auth_api._reset_ip_store
        assert "192.0.2.44" in auth_api._reset_ip_store
        assert "unknown" in auth_api._reset_ip_store
    finally:
        auth_api._reset_ip_store.clear()


def test_reset_ip_rate_limit_clears_store_when_it_grows_too_large():
    """An oversized IP store is dropped so it cannot grow without bound."""
    request = _request(headers={"x-forwarded-for": "203.0.113.77"})

    auth_api._reset_ip_store.clear()
    try:
        for index in range(auth_api.10001):
            auth_api._reset_ip_store[f"10.0.{index // 256}.{index % 256}"] = (1, 0.0)

        auth_api._check_reset_rate_limit(request)

        assert auth_api._reset_ip_store == {}
    finally:
        auth_api._reset_ip_store.clear()


# ----------------------- account level attempt ceiling -----------------------


def test_confirm_password_reset_refuses_when_attempts_already_at_limit():
    """At the attempt ceiling the answer is never verified and the account locks."""
    db = MagicMock()
    payload = SimpleNamespace(
        username_or_email="alice@example.com",
        security_answer="correct",
        new_password="newpw",
    )
    user = SimpleNamespace(failed_login_attempts=auth_api.MAX_SECURITY_ANSWER_ATTEMPTS,
                           lockout_until=None, last_failed_login=None)

    with patch.object(auth_api.crud_user, "get_by_username_or_email", return_value=user), \
         patch.object(auth_api.crud_user, "verify_security_answer", return_value=True) as verify:
        with pytest.raises(HTTPException) as exc_info:
            auth_api.confirm_password_reset(payload=payload, db=db, request=None)

    assert exc_info.value.status_code == 429
    verify.assert_not_called()
    assert user.lockout_until is not None
    db.commit.assert_called()


def test_confirm_password_reset_clears_attempt_counter_after_success():
    """A successful reset clears the failed-answer counter via crud_user."""
    db = MagicMock()
    payload = SimpleNamespace(
        username_or_email="alice@example.com",
        security_answer="correct",
        new_password="newpw",
    )
    user = SimpleNamespace(failed_login_attempts=2, lockout_until=None, last_failed_login=None)

    def _reset_password(_db, target_user, new_password):
        target_user.failed_login_attempts = 0
        target_user.lockout_until = None

    with patch.object(auth_api.crud_user, "get_by_username_or_email", return_value=user), \
         patch.object(auth_api.crud_user, "verify_security_answer", return_value=True), \
         patch.object(auth_api.crud_user, "reset_password", side_effect=_reset_password):
        result = auth_api.confirm_password_reset(payload=payload, db=db, request=None)

    assert result == {"detail": "Password reset successfully"}
    assert user.failed_login_attempts == 0
    assert user.lockout_until is None

