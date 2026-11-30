"""Allow passwordless vaults on databases upgraded from the original 0030."""

from alembic import op
import sqlalchemy as sa


revision = "vault_password_pg_0031"
down_revision = "photo_hidden_pg_0030"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("privacy_vaults", "password_hash", existing_type=sa.String(255), nullable=True)


def downgrade():
    # The current 0030 already permits passwordless vaults.
    pass
