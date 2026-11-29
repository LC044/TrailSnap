"""Allow passwordless vaults on databases upgraded from the original 0030."""

from alembic import op
import sqlalchemy as sa


revision = "vault_password_sqlite_0031"
down_revision = "photo_hidden_sqlite_0030"
branch_labels = None
depends_on = None


def upgrade():
    columns = sa.inspect(op.get_bind()).get_columns("privacy_vaults")
    if next(column["nullable"] for column in columns if column["name"] == "password_hash"):
        return
    with op.batch_alter_table("privacy_vaults") as batch:
        batch.alter_column("password_hash", existing_type=sa.String(255), nullable=True)


def downgrade():
    # The current 0030 already permits passwordless vaults.
    pass
