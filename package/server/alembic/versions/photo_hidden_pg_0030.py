"""Store manual visibility and add owner-scoped private galleries."""

from alembic import op
import sqlalchemy as sa

from app.db.types import UUID


revision = "photo_hidden_pg_0030"
down_revision = "gallery_delete_pg_0029"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "photos",
        sa.Column("is_hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "privacy_vaults",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), unique=True, nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=True),
        sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_after", sa.DateTime()),
        sa.UniqueConstraint("owner_id", "id", name="uq_privacy_vault_owner_id"),
    )
    op.create_table(
        "vault_unlock_sessions",
        sa.Column("credential_digest", sa.String(64), primary_key=True),
        sa.Column("vault_id", UUID(as_uuid=True), sa.ForeignKey("privacy_vaults.id", ondelete="CASCADE"), nullable=False),
        sa.Column("login_digest", sa.String(64), nullable=False),
        sa.Column("auth_version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    for key in ("vault_id", "login_digest", "expires_at"):
        op.create_index(f"ix_vault_unlock_sessions_{key}", "vault_unlock_sessions", [key])
    for table in ("photos", "albums"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("vault_id", UUID(as_uuid=True)))
            batch.create_check_constraint(f"ck_{table}_vault_owner", "vault_id IS NULL OR owner_id IS NOT NULL")
            batch.create_foreign_key(
                f"fk_{table}_privacy_vault", "privacy_vaults",
                ["owner_id", "vault_id"], ["owner_id", "id"], ondelete="RESTRICT",
            )
    op.create_index("ix_photos_vault_time", "photos", ["vault_id", "photo_time", "id"],
                    postgresql_where=sa.text("vault_id IS NOT NULL"))

    op.create_index("ix_photos_legacy_hidden_time", "photos", ["owner_id", "photo_time", "id"],
                    postgresql_where=sa.text("vault_id IS NULL AND is_hidden = true"),
                    postgresql_ops={"photo_time": "DESC NULLS LAST", "id": "DESC"})

    op.add_column("photos", sa.Column(
        "is_public", sa.Boolean(), sa.Computed("vault_id IS NULL AND NOT is_hidden"),
    ))
    op.create_index(
        "ix_photos_visible_owner_time",
        "photos",
        ["owner_id", "is_deleted", "is_public", "photo_time", "id"],
        postgresql_where=sa.text("is_public = true"),
        postgresql_ops={"photo_time": "DESC NULLS LAST", "id": "DESC"},
    )


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 WHERE EXISTS (SELECT 1 FROM photos WHERE vault_id IS NOT NULL OR is_hidden = true) "
        "OR EXISTS (SELECT 1 FROM albums WHERE vault_id IS NOT NULL)"
    )).scalar():
        raise RuntimeError("Remove private albums and move their photos out of the vault before downgrading")
    op.drop_index("ix_photos_vault_time", table_name="photos")
    op.drop_index("ix_photos_legacy_hidden_time", table_name="photos")
    op.drop_index("ix_photos_visible_owner_time", table_name="photos")
    op.drop_column("photos", "is_public")
    for table in ("albums", "photos"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_privacy_vault", type_="foreignkey")
            batch.drop_constraint(f"ck_{table}_vault_owner", type_="check")
            batch.drop_column("vault_id")
    op.drop_table("vault_unlock_sessions")
    op.drop_table("privacy_vaults")
    op.drop_column("photos", "is_hidden")
