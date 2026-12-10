"""Paired PostgreSQL revision: covering indexes for face counts, detail photos, and group albums."""

from alembic import op
import sqlalchemy as sa


revision = "face_query_pg_0033"
down_revision = "vector_blob_pg_0032"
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

    # Keep PostgreSQL's pgvector HNSW idx_face_feature; only drop redundant single-column idx_face_photo_id
    _drop_index_if_exists(bind, "idx_face_photo_id", "faces")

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
        postgresql_where=sa.text("is_deleted = false"),
    )

    _drop_index_if_exists(bind, "ix_photos_owner_visible_id", "photos")
    op.create_index(
        "ix_photos_owner_visible_id",
        "photos",
        ["owner_id", "is_deleted", "is_hidden", "vault_id", "id", "photo_time"],
        unique=False,
    )

    if sa.inspect(bind).has_table("photo_metadata"):
        _drop_index_if_exists(bind, "ix_photo_metadata_scene_photo", "photo_metadata")
        op.create_index(
            "ix_photo_metadata_scene_photo",
            "photo_metadata",
            ["scene_id", "photo_id"],
            unique=False,
            postgresql_where=sa.text("scene_id IS NOT NULL"),
        )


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
        postgresql_where=sa.text("is_deleted = false"),
    )

    _drop_index_if_exists(bind, "ix_faces_photo_identity", "faces")
    op.create_index(
        "ix_faces_photo_identity",
        "faces",
        ["photo_id", "face_identity_id"],
        unique=False,
    )

    if "idx_face_photo_id" not in _index_names(bind, "faces"):
        op.create_index("idx_face_photo_id", "faces", ["photo_id"], unique=False)
