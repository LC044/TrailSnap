"""私密空间（保险箱）解锁策略（REQ-257, 2026-12-22）。

``app/api/privacy.py`` 是私密相册的唯一入口：只有空间所有者能解锁，
解锁凭证（grant）同时绑定登录会话与当前口令版本，口令错误达到阈值后
会锁定一段时间。这些策略此前没有任何单测，一旦回归就会直接暴露私密
照片，因此本轮用真实 SQLite 覆盖锁定、解锁与凭证失效行为。
"""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import privacy
from app.core.security import get_password_hash
from app.db.models.privacy_vault import PrivacyVault, VaultUnlock
from app.db.models.user import User


pytestmark = [pytest.mark.smoke]


def _user(db, name="vault-owner"):
    user = User(id=uuid4(), username=name, hashed_password="account-hash")
    db.add(user)
    db.commit()
    return user


def _vault(db, owner, password=None):
    vault = PrivacyVault(
        owner_id=owner.id,
        password_hash=get_password_hash(password) if password else None,
    )
    db.add(vault)
    db.commit()
    return vault


def _grant(db, vault, login, *, expires_in=timedelta(minutes=15), auth_version=None):
    """写入一条解锁凭证，返回凭证明文。"""
    token = "grant-token"
    db.add(VaultUnlock(
        credential_digest=privacy._digest(token),
        vault_id=vault.id,
        login_digest=login,
        auth_version=vault.auth_version if auth_version is None else auth_version,
        expires_at=privacy._now() + expires_in,
    ))
    db.commit()
    return token


def test_agent_tokens_can_never_act_as_a_vault_login():
    """``ts_`` 开头的是 Agent Token，不得被当成用户登录去解锁私密空间。"""
    with pytest.raises(HTTPException) as error:
        privacy._login_digest("ts_agent_token")
    assert error.value.status_code == 403

    digest = privacy._login_digest("jwt-access-token")
    assert len(digest) == 64
    assert digest == privacy._login_digest("jwt-access-token")
    assert digest != privacy._login_digest("another-login")


def test_five_wrong_passwords_lock_the_vault_for_five_minutes(face_sqlite_session):
    """连续 5 次口令错误后锁定 5 分钟，第 6 次直接返回 429。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner, "correct-horse")

    for _ in range(5):
        unlocked, error = privacy._verify(db, owner.id, "wrong-horse")
        assert unlocked is None
        assert error.code == 403
        assert error.msg == "私密空间口令错误"

    db.refresh(vault)
    assert vault.failed_attempts == 0
    assert vault.retry_after is not None

    unlocked, error = privacy._verify(db, owner.id, "correct-horse")
    assert unlocked is None
    assert error.code == 429
    assert error.msg == "私密空间不可解锁，请稍后再试"


def test_a_correct_password_clears_the_failed_attempts(face_sqlite_session):
    """成功解锁会清零失败计数与锁定时间。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner, "correct-horse")

    privacy._verify(db, owner.id, "wrong-horse")
    unlocked, error = privacy._verify(db, owner.id, "correct-horse")

    assert error is None
    assert unlocked.id == vault.id
    # 成功解锁会把失败计数清零并解除锁定（由 unlock 接口随凭证一起落库）。
    assert unlocked.failed_attempts == 0
    assert unlocked.retry_after is None


def test_a_grant_unlocks_the_vault_only_for_the_login_that_opened_it(face_sqlite_session):
    """解锁凭证绑定登录会话：别的登录、错的凭证都不能通过。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner, "correct-horse")
    login = privacy._login_digest("jwt-access-token")
    token = _grant(db, vault, login)

    unlocked = privacy._unlocked(db=db, credentials=(owner.id, login), grant=token)
    assert unlocked.id == vault.id

    with pytest.raises(HTTPException) as error:
        privacy._unlocked(
            db=db,
            credentials=(owner.id, privacy._login_digest("other-login")),
            grant=token,
        )
    assert error.value.status_code == 423

    with pytest.raises(HTTPException) as error:
        privacy._unlocked(db=db, credentials=(owner.id, login), grant="wrong-grant")
    assert error.value.status_code == 423


def test_an_expired_grant_no_longer_unlocks_the_vault(face_sqlite_session):
    """解锁凭证 15 分钟过期，过期后必须重新输入口令。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner, "correct-horse")
    login = privacy._login_digest("jwt-access-token")
    token = _grant(db, vault, login, expires_in=timedelta(seconds=-1))

    with pytest.raises(HTTPException) as error:
        privacy._unlocked(db=db, credentials=(owner.id, login), grant=token)
    assert error.value.status_code == 423


def test_changing_the_password_invalidates_open_grants(face_sqlite_session):
    """改口令会提升 auth_version 并清空已有凭证，旧凭证立刻失效。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner, "correct-horse")
    login = privacy._login_digest("jwt-access-token")
    token = _grant(db, vault, login)

    privacy._replace_password(db, vault, privacy.Password(password="new-secret-value"))

    db.refresh(vault)
    assert vault.auth_version == 2
    assert db.query(VaultUnlock).count() == 0

    with pytest.raises(HTTPException) as error:
        privacy._unlocked(db=db, credentials=(owner.id, login), grant=token)
    assert error.value.status_code == 423


def test_a_vault_without_a_password_is_unlocked_without_a_grant(face_sqlite_session):
    """未设置口令的空间不需要凭证，但只对空间所有者生效。"""
    db = face_sqlite_session
    owner = _user(db)
    stranger = _user(db, "vault-stranger")
    vault = _vault(db, owner)

    login = privacy._login_digest("jwt-access-token")
    unlocked = privacy._unlocked(db=db, credentials=(owner.id, login), grant="")
    assert unlocked.id == vault.id

    with pytest.raises(HTTPException) as error:
        privacy._unlocked(db=db, credentials=(stranger.id, login), grant="")
    assert error.value.status_code == 423
