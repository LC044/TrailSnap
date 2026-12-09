"""Pack SQLite JSON vectors into binary BLOBs and optimize 100k-scale storage, FTS5, and indexes."""

import json
import math
import struct

from alembic import op
import sqlalchemy as sa

from app.db.models.ocr import drop_sqlite_ocr_fts, ensure_sqlite_ocr_fts


revision = "vector_blob_sqlite_0032"
down_revision = "vault_password_sqlite_0031"
branch_labels = None
depends_on = None

VECTOR_COLUMNS = (
    ("image_vectors", "embedding", 512),
    ("albums", "query_embedding", 512),
    ("faces", "face_feature", 512),
    ("face_appearance_clusters", "center", 512),
    ("face_appearance_clusters", "vector_sum", 512),
)
BATCH_SIZE = 1000


def _table_has_column(inspector, table_name: str, column_name: str) -> bool:
    if not inspector.has_table(table_name):
        return False
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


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

    # 1. Pack legacy SQLite JSON vectors into lossless little-endian float64 BLOBs
    for table_name, column_name, dim in VECTOR_COLUMNS:
        if not _table_has_column(inspector, table_name, column_name):
            continue
        pack_fmt = f"<{dim}d"
        last_rowid = 0
        select_sql = sa.text(
            f'SELECT rowid, "{column_name}" FROM "{table_name}" '
            f'WHERE rowid > :last_id AND typeof("{column_name}") = \'text\' '
            f"ORDER BY rowid LIMIT {BATCH_SIZE}"
        )
        update_sql = sa.text(
            f'UPDATE "{table_name}" SET "{column_name}" = :blob WHERE rowid = :rid'
        )
        while True:
            rows = bind.execute(select_sql, {"last_id": last_rowid}).fetchall()
            if not rows:
                break
            last_rowid = rows[-1][0]
            updates = []
            for rowid, raw_text in rows:
                try:
                    parsed = json.loads(raw_text)
                    if not isinstance(parsed, list) or len(parsed) != dim:
                        continue
                    floats = [float(item) for item in parsed]
                    if not all(math.isfinite(item) for item in floats):
                        continue
                    updates.append({"rid": rowid, "blob": struct.pack(pack_fmt, *floats)})
                except (TypeError, ValueError, OverflowError, struct.error):
                    continue
            if updates:
                bind.execute(update_sql, updates)

    # 2. Split raw exif_info out of photo_metadata into cold table photo_exif
    if not inspector.has_table("photo_exif"):
        op.create_table(
            "photo_exif",
            sa.Column(
                "photo_id",
                sa.CHAR(36),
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

    # 3. Drop duplicate / bloated photo_metadata indexes
    for idx_name in (
        "idx_location_city",
        "ix_photo_metadata_city",
        "idx_location_province",
        "idx_location_country",
        "ix_photo_metadata_address",
    ):
        _drop_index_if_exists(bind, idx_name, "photo_metadata")

    # 4. Drop redundant photos indexes & convert sparse / storage indexes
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
        sqlite_where=sa.text("panorama_projection IS NOT NULL"),
    )

    _drop_index_if_exists(bind, "ix_photos_deleted_at", "photos")
    op.create_index(
        "ix_photos_deleted_at",
        "photos",
        ["deleted_at"],
        unique=False,
        sqlite_where=sa.text("deleted_at IS NOT NULL"),
    )

    _drop_index_if_exists(bind, "ix_photos_storage_reference", "photos")
    op.create_index(
        "ix_photos_storage_reference",
        "photos",
        ["owner_id", "storage_root_id", "is_deleted", "storage_relative_path"],
        unique=False,
        sqlite_where=sa.text("storage_root_id IS NOT NULL"),
    )

    # 5. Drop unused B-tree index on ocr_results.text & create external-content FTS5 trigram index
    _drop_index_if_exists(bind, "ix_ocr_results_text", "ocr_results")
    ensure_sqlite_ocr_fts(bind, rebuild=True)


def downgrade():
    bind = op.get_bind()

    # 5. Drop FTS5 virtual table & triggers and restore ix_ocr_results_text
    drop_sqlite_ocr_fts(bind)
    if "ix_ocr_results_text" not in _index_names(bind, "ocr_results"):
        op.create_index("ix_ocr_results_text", "ocr_results", ["text"], unique=False)

    # 4. Restore original photos indexes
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

    # 3. Restore dropped photo_metadata indexes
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

    # 2. Restore exif_info column on photo_metadata and drop photo_exif
    if "exif_info" not in _column_names(bind, "photo_metadata"):
        op.add_column("photo_metadata", sa.Column("exif_info", sa.Text(), nullable=True))

    if sa.inspect(bind).has_table("photo_exif"):
        bind.execute(
            sa.text(
                "UPDATE photo_metadata "
                "SET exif_info = (SELECT pe.exif_info FROM photo_exif pe WHERE pe.photo_id = photo_metadata.photo_id) "
                "WHERE EXISTS (SELECT 1 FROM photo_exif pe WHERE pe.photo_id = photo_metadata.photo_id)"
            )
        )
        op.drop_table("photo_exif")

    # 1. Unpack binary vector BLOBs back into JSON text
    inspector = sa.inspect(bind)
    for table_name, column_name, dim in VECTOR_COLUMNS:
        if not _table_has_column(inspector, table_name, column_name):
            continue
        f64_fmt = f"<{dim}d"
        f32_fmt = f"<{dim}f"
        f64_bytes = dim * 8
        f32_bytes = dim * 4
        last_rowid = 0
        select_sql = sa.text(
            f'SELECT rowid, "{column_name}" FROM "{table_name}" '
            f'WHERE rowid > :last_id AND typeof("{column_name}") = \'blob\' '
            f"ORDER BY rowid LIMIT {BATCH_SIZE}"
        )
        update_sql = sa.text(
            f'UPDATE "{table_name}" SET "{column_name}" = :txt WHERE rowid = :rid'
        )
        while True:
            rows = bind.execute(select_sql, {"last_id": last_rowid}).fetchall()
            if not rows:
                break
            last_rowid = rows[-1][0]
            updates = []
            for rowid, raw_blob in rows:
                if not isinstance(raw_blob, (bytes, bytearray, memoryview)):
                    continue
                view = memoryview(raw_blob)
                if view.nbytes == f64_bytes:
                    vals = struct.unpack(f64_fmt, view)
                elif view.nbytes == f32_bytes:
                    vals = struct.unpack(f32_fmt, view)
                else:
                    continue
                updates.append({"rid": rowid, "txt": json.dumps(list(vals))})
            if updates:
                bind.execute(update_sql, updates)
