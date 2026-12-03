"""REQ-257: private vault lifecycle edges not covered by the visibility suite.

Covered here: duplicate setup conflict, unlock without vault / with retry
backoff, failed-attempt counting, lock revocation and agent-token rejection.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api import privacy
from app.core.security import get_password_hash
from app.db.models.privacy_vault import PrivacyVault, VaultUnlock
from app.db.models.user import User


pytestmark = [pytest.mark.smoke, pytest.mark.module_album]

VAULT_PASSWORD = "vault-pass-1"
NEW_PASSWORD = "vault-pass-2"
LOGIN_TOKEN = "user-login-token"


def _owner(db, name):
    owner = User(username=name, hashed_password=get_password_hash("account-pass-1"))
    db.add(owner)
    db.commit()
    return owner


def _credentials(owner):
    return owner.id, privacy._login_digest(LOGIN_TOKEN)


def _vault(db, owner_id):
    return db.scalar(select(PrivacyVault).where(PrivacyVault.owner_id == owner_id))


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_duplicate_setup_is_rejected_and_status_reports_password_requirement(face_sqlite_session):
    db = face_sqlite_session
    owner = _owner(db, "privacy-setup-owner")
    credentials = _credentials(owner)

    created = privacy.setup_vault(privacy.VaultSetup(password=VAULT_PASSWORD), db=db, credentials=credentials)
    assert created.code == 0

    status = privacy.vault_status(db=db, credentials=credentials)
    assert status.data.exists is True
    assert status.data.password_required is True

    duplicate = privacy.setup_vault(privacy.VaultSetup(password=NEW_PASSWORD), db=db, credentials=credentials)
    assert duplicate.code == 409
    assert duplicate.data is None
    # The rejected setup must not replace the working password.
    assert privacy.unlock_vault(privacy.Password(password=VAULT_PASSWORD), db=db, credentials=credentials).code == 0


def test_unlock_without_vault_or_with_retry_backoff_is_refused(face_sqlite_session):
    db = face_sqlite_session
    owner = _owner(db, "privacy-backoff-owner")
    credentials = _credentials(owner)

    # No vault yet: the guard cannot be satisfied.
    assert privacy.unlock_vault(privacy.Password(password=VAULT_PASSWORD), db=db, credentials=credentials).code == 429

    privacy.setup_vault(privacy.VaultSetup(password=VAULT_PASSWORD), db=db, credentials=credentials)
    wrong = privacy.unlock_vault(privacy.Password(password="wrong-pass"), db=db, credentials=credentials)
    assert wrong.code == 403
    db.expire_all()
    assert _vault(db, owner.id).failed_attempts == 1

    # A pending retry window locks the vault even for the correct password.
    vault = _vault(db, owner.id)
    vault.retry_after = _utcnow() + timedelta(minutes=5)
    db.commit()
    blocked = privacy.unlock_vault(privacy.Password(password=VAULT_PASSWORD), db=db, credentials=credentials)
    assert blocked.code == 429


def test_lock_revokes_the_unlocked_grant(face_sqlite_session):
    db = face_sqlite_session
    owner = _owner(db, "privacy-lock-owner")
    credentials = _credentials(owner)
    privacy.setup_vault(privacy.VaultSetup(password=VAULT_PASSWORD), db=db, credentials=credentials)
    grant = privacy.unlock_vault(privacy.Password(password=VAULT_PASSWORD), db=db, credentials=credentials).data
    assert grant
    assert db.scalar(select(VaultUnlock).where(VaultUnlock.credential_digest == privacy._digest(grant))) is not None

    assert privacy._unlocked(db=db, credentials=credentials, grant=grant).owner_id == owner.id
    assert privacy.lock_vault(db=db, credentials=credentials).code == 0
    assert db.scalar(select(VaultUnlock).where(VaultUnlock.credential_digest == privacy._digest(grant))) is None
    with pytest.raises(HTTPException) as error:
        privacy._unlocked(db=db, credentials=credentials, grant=grant)
    assert error.value.status_code == 423


def test_password_change_rotates_auth_version_and_drops_grants(face_sqlite_session):
    db = face_sqlite_session
    owner = _owner(db, "privacy-rotate-owner")
    credentials = _credentials(owner)
    privacy.setup_vault(privacy.VaultSetup(password=VAULT_PASSWORD), db=db, credentials=credentials)
    grant = privacy.unlock_vault(privacy.Password(password=VAULT_PASSWORD), db=db, credentials=credentials).data
    before = _vault(db, owner.id).auth_version

    changed = privacy.change_password(
        privacy.PasswordChange(password=VAULT_PASSWORD, new_password=privacy.Password(password=NEW_PASSWORD)),
        db=db,
        credentials=credentials,
    )
    assert changed.code == 0
    db.expire_all()
    assert _vault(db, owner.id).auth_version == before + 1
    assert db.scalar(select(VaultUnlock).where(VaultUnlock.vault_id == _vault(db, owner.id).id)) is None
    with pytest.raises(HTTPException) as error:
        privacy._unlocked(db=db, credentials=credentials, grant=grant)
    assert error.value.status_code == 423
    assert privacy.unlock_vault(privacy.Password(password=VAULT_PASSWORD), db=db, credentials=credentials).code == 403
    assert privacy.unlock_vault(privacy.Password(password=NEW_PASSWORD), db=db, credentials=credentials).code == 0


def test_agent_token_cannot_use_vault_routes(face_sqlite_session):
    with pytest.raises(HTTPException) as error:
        privacy._login_digest("ts_agent-token")
    assert error.value.status_code == 403
