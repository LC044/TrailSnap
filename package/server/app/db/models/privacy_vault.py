"""Private gallery ownership and short-lived unlocks."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from app.db.base import Base
from app.db.types import UUID


class PrivacyVault(Base):
    __tablename__ = "privacy_vaults"
    __table_args__ = (UniqueConstraint("owner_id", "id", name="uq_privacy_vault_owner_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=True)
    auth_version = Column(Integer, nullable=False, default=1, server_default="1")
    failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    retry_after = Column(DateTime, nullable=True)


class VaultUnlock(Base):
    __tablename__ = "vault_unlock_sessions"

    credential_digest = Column(String(64), primary_key=True)
    vault_id = Column(UUID(as_uuid=True), ForeignKey("privacy_vaults.id", ondelete="CASCADE"), nullable=False, index=True)
    login_digest = Column(String(64), nullable=False, index=True)
    auth_version = Column(Integer, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
