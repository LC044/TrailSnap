"""Add covering indexes for face counts and group albums on SQLite and drop unused vector B-tree index."""

from alembic import op
import sqlalchemy as sa


revision = "face_query_sqlite_0033"
down_revision = "vector_blob_sqlite_0032"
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

    # 1. Drop legacy useless B-tree index on 512-dim face_feature BLOB and redundant single-column photo_id index
    _drop_index_if_exists(bind, "idx_face_feature", "faces")
    _drop_index_if_exists(bind, "idx_face_photo_id", "faces")

    # 2. Include is_deleted in face relation indexes so SQLite treats them as true COVERING INDEXes
    _drop_index_if_exists(bind, "ix_faces_photo_identity", "faces")
    op.create_index(
        "ix_faces_photo_identity",
        "faces",
        ["photo_id", "face_identity_id", "is_deleted"],
        unique=False,
    )

    _drop_index_if_exists(bind, "ix_faces_identity_alive", "faces")
    op.create_index(
        "ix_faces_identity_alive",
        "faces",
        ["face_identity_id", "photo_id", "is_deleted"],
        unique=False,
        sqlite_where=sa.text("is_deleted = false"),
    )

    # 3. Covering index on real visibility columns (SQLite virtual generated column is_public prevents covering scans)
    _drop_index_if_exists(bind, "ix_photos_owner_visible_id", "photos")
    op.create_index(
        "ix_photos_owner_visible_id",
        "photos",
        ["owner_id", "is_deleted", "is_hidden", "vault_id", "id", "photo_time"],
        unique=False,
    )

    op.execute("ANALYZE ix_faces_photo_identity")
    op.execute("ANALYZE ix_faces_identity_alive")
    op.execute("ANALYZE ix_photos_owner_visible_id")

    if sa.inspect(bind).has_table("photo_metadata"):
        _drop_index_if_exists(bind, "ix_photo_metadata_scene_photo", "photo_metadata")
        op.create_index(
            "ix_photo_metadata_scene_photo",
            "photo_metadata",
            ["scene_id", "photo_id"],
            unique=False,
            sqlite_where=sa.text("scene_id IS NOT NULL"),
        )
        op.execute("ANALYZE ix_photo_metadata_scene_photo")


def downgrade():
    bind = op.get_bind()

    _drop_index_if_exists(bind, "ix_photo_metadata_scene_photo", "photo_metadata")
    _drop_index_if_exists(bind, "ix_photos_owner_visible_id", "photos")

    _drop_index_if_exists(bind, "ix_faces_identity_alive", "faces")
    op.create_index(
        "ix_faces_identity_alive",
        "faces",
        ["face_identity_id", "photo_id"],
        unique=False,
        sqlite_where=sa.text("is_deleted = false"),
    )

    _drop_index_if_exists(bind, "ix_faces_photo_identity", "faces")
    op.create_index(
        "ix_faces_photo_identity",
        "faces",
        ["photo_id", "face_identity_id"],
        unique=False,
    )

    existing_face_indexes = _index_names(bind, "faces")
    if "idx_face_photo_id" not in existing_face_indexes:
        op.create_index("idx_face_photo_id", "faces", ["photo_id"], unique=False)
    if "idx_face_feature" not in existing_face_indexes:
        op.create_index("idx_face_feature", "faces", ["face_feature"], unique=False)
