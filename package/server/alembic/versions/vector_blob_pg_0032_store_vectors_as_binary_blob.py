"""Paired PostgreSQL revision: split photo_exif cold table and clean up redundant indexes (pgvector is already binary)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "vector_blob_pg_0032"
down_revision = "vault_password_pg_0031"
branch_labels = None
depends_on = None


def _index_names(bind, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table_name)}


def _column_names(bind, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def _drop_index_if_exists(bind, index_name: str, table_name: str) -> None:
    if index_name in _index_names(bind, table_name):
        op.drop_index(index_name, table_name=table_name)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. Split raw exif_info out of photo_metadata into cold table photo_exif
    if not inspector.has_table("photo_exif"):
        op.create_table(
            "photo_exif",
            sa.Column(
                "photo_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("photo_metadata.photo_id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("exif_info", sa.Text(), nullable=True),
        )

    if "exif_info" in _column_names(bind, "photo_metadata"):
        bind.execute(
            sa.text(
                "INSERT INTO photo_exif (photo_id, exif_info) "
                "SELECT photo_id, exif_info FROM photo_metadata "
                "WHERE exif_info IS NOT NULL "
                "ON CONFLICT (photo_id) DO NOTHING"
            )
        )
        op.drop_column("photo_metadata", "exif_info")

    # 2. Drop duplicate / bloated photo_metadata indexes
    for idx_name in (
        "idx_location_city",
        "ix_photo_metadata_city",
        "idx_location_province",
        "idx_location_country",
        "ix_photo_metadata_address",
    ):
        _drop_index_if_exists(bind, idx_name, "photo_metadata")

    # 3. Drop redundant photos indexes & convert sparse / storage indexes
    for idx_name in (
        "ix_photos_owner_id",
        "ix_photos_is_deleted",
        "ix_photos_photo_time",
        "ix_photos_owner_deleted_id",
    ):
        _drop_index_if_exists(bind, idx_name, "photos")

    _drop_index_if_exists(bind, "ix_photos_panorama_projection", "photos")
    op.create_index(
        "ix_photos_panorama_projection",
        "photos",
        ["panorama_projection"],
        unique=False,
        postgresql_where=sa.text("panorama_projection IS NOT NULL"),
    )

    _drop_index_if_exists(bind, "ix_photos_deleted_at", "photos")
    op.create_index(
        "ix_photos_deleted_at",
        "photos",
        ["deleted_at"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NOT NULL"),
    )

    _drop_index_if_exists(bind, "ix_photos_storage_reference", "photos")
    op.create_index(
        "ix_photos_storage_reference",
        "photos",
        ["owner_id", "storage_root_id", "is_deleted", "storage_relative_path"],
        unique=False,
        postgresql_where=sa.text("storage_root_id IS NOT NULL AND length(storage_relative_path) <= 2048"),
    )

    # 4. Drop unused B-tree index on ocr_results.text
    _drop_index_if_exists(bind, "ix_ocr_results_text", "ocr_results")


def downgrade():
    bind = op.get_bind()

    if "ix_ocr_results_text" not in _index_names(bind, "ocr_results"):
        op.create_index("ix_ocr_results_text", "ocr_results", ["text"], unique=False)

    _drop_index_if_exists(bind, "ix_photos_storage_reference", "photos")
    op.create_index(
        "ix_photos_storage_reference",
        "photos",
        ["owner_id", "storage_root_id"],
        unique=False,
    )

    _drop_index_if_exists(bind, "ix_photos_deleted_at", "photos")
    op.create_index("ix_photos_deleted_at", "photos", ["deleted_at"], unique=False)

    _drop_index_if_exists(bind, "ix_photos_panorama_projection", "photos")
    op.create_index(
        "ix_photos_panorama_projection",
        "photos",
        ["panorama_projection"],
        unique=False,
    )

    existing_photo_indexes = _index_names(bind, "photos")
    for idx_name, cols in (
        ("ix_photos_owner_id", ["owner_id"]),
        ("ix_photos_is_deleted", ["is_deleted"]),
        ("ix_photos_photo_time", ["photo_time"]),
        ("ix_photos_owner_deleted_id", ["owner_id", "is_deleted", "id"]),
    ):
        if idx_name not in existing_photo_indexes:
            op.create_index(idx_name, "photos", cols, unique=False)

    existing_meta_indexes = _index_names(bind, "photo_metadata")
    for idx_name, cols in (
        ("idx_location_city", ["city"]),
        ("ix_photo_metadata_city", ["city"]),
        ("idx_location_province", ["province"]),
        ("idx_location_country", ["country"]),
        ("ix_photo_metadata_address", ["address"]),
    ):
        if idx_name not in existing_meta_indexes:
            op.create_index(idx_name, "photo_metadata", cols, unique=False)

    if "exif_info" not in _column_names(bind, "photo_metadata"):
        op.add_column("photo_metadata", sa.Column("exif_info", sa.Text(), nullable=True))

    if sa.inspect(bind).has_table("photo_exif"):
        bind.execute(
            sa.text(
                "UPDATE photo_metadata "
                "SET exif_info = pe.exif_info "
                "FROM photo_exif pe "
                "WHERE pe.photo_id = photo_metadata.photo_id"
            )
        )
        op.drop_table("photo_exif")
