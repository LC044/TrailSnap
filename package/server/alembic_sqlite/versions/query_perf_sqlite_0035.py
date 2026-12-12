"""Add covering indexes for camera filter options, recycle bin, upload-time sorting, and filename search."""

from alembic import op
import sqlalchemy as sa


revision = "query_perf_sqlite_0035"
down_revision = "query_perf_sqlite_0034"
branch_labels = None
depends_on = None


def _index_names(bind, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table_name)}


def _drop_index_if_exists(bind, index_name: str, table_name: str) -> None:
    if index_name in _index_names(bind, table_name):
        op.drop_index(index_name, table_name=table_name)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("photo_metadata"):
        _drop_index_if_exists(bind, "ix_photo_metadata_make_model_photo", "photo_metadata")
        op.create_index(
            "ix_photo_metadata_make_model_photo",
            "photo_metadata",
            ["make", "model", "photo_id"],
            unique=False,
            sqlite_where=sa.text("make IS NOT NULL OR model IS NOT NULL"),
        )
        op.execute("ANALYZE ix_photo_metadata_make_model_photo")

    if inspector.has_table("photos"):
        _drop_index_if_exists(bind, "ix_photos_owner_deleted_at", "photos")
        op.create_index(
            "ix_photos_owner_deleted_at",
            "photos",
            ["owner_id", "deleted_at", "id", "is_hidden", "vault_id"],
            unique=False,
            sqlite_where=sa.text("is_deleted = true"),
        )

        _drop_index_if_exists(bind, "ix_photos_owner_upload_time_id", "photos")
        op.create_index(
            "ix_photos_owner_upload_time_id",
            "photos",
            ["owner_id", "is_deleted", "is_public", "upload_time", "id"],
            unique=False,
            sqlite_where=sa.text("is_public = 1"),
        )

        _drop_index_if_exists(bind, "ix_photos_owner_visible_filename", "photos")
        op.create_index(
            "ix_photos_owner_visible_filename",
            "photos",
            ["owner_id", "is_deleted", "is_hidden", "vault_id", "filename"],
            unique=False,
        )

        op.execute("ANALYZE ix_photos_owner_deleted_at")
        op.execute("ANALYZE ix_photos_owner_upload_time_id")
        op.execute("ANALYZE ix_photos_owner_visible_filename")

    if inspector.has_table("train_tickets"):
        _drop_index_if_exists(bind, "ix_train_tickets_owner_date", "train_tickets")
        op.create_index(
            "ix_train_tickets_owner_date",
            "train_tickets",
            ["owner_id", "date_time", "id"],
            unique=False,
        )
        op.execute("ANALYZE ix_train_tickets_owner_date")

    if inspector.has_table("flight_tickets"):
        _drop_index_if_exists(bind, "ix_flight_tickets_owner_date", "flight_tickets")
        op.create_index(
            "ix_flight_tickets_owner_date",
            "flight_tickets",
            ["owner_id", "date_time", "id"],
            unique=False,
        )
        op.execute("ANALYZE ix_flight_tickets_owner_date")


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("flight_tickets"):
        _drop_index_if_exists(bind, "ix_flight_tickets_owner_date", "flight_tickets")

    if inspector.has_table("train_tickets"):
        _drop_index_if_exists(bind, "ix_train_tickets_owner_date", "train_tickets")

    if inspector.has_table("photos"):
        _drop_index_if_exists(bind, "ix_photos_owner_visible_filename", "photos")
        _drop_index_if_exists(bind, "ix_photos_owner_upload_time_id", "photos")
        _drop_index_if_exists(bind, "ix_photos_owner_deleted_at", "photos")

    if inspector.has_table("photo_metadata"):
        _drop_index_if_exists(bind, "ix_photo_metadata_make_model_photo", "photo_metadata")
