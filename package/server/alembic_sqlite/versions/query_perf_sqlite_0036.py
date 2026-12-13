"""Add covering indexes for face identity listing, face cover metadata, and pending-error task status polling."""

from alembic import op
import sqlalchemy as sa


revision = "query_perf_sqlite_0036"
down_revision = "query_perf_sqlite_0035"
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

    if inspector.has_table("face_identities"):
        _drop_index_if_exists(bind, "ix_face_identities_owner_list", "face_identities")
        op.create_index(
            "ix_face_identities_owner_list",
            "face_identities",
            ["owner_id", "is_deleted", "is_hidden", "identity_name", "default_face_id", "id"],
            unique=False,
        )

    if inspector.has_table("faces"):
        _drop_index_if_exists(bind, "ix_faces_cover_sqlite", "faces")
        op.create_index(
            "ix_faces_cover_sqlite",
            "faces",
            ["id", "photo_id", "face_rect", "face_confidence", "recognize_confidence", "is_deleted"],
            unique=False,
        )

    if inspector.has_table("tasks"):
        _drop_index_if_exists(bind, "ix_tasks_pending_error_type", "tasks")
        op.create_index(
            "ix_tasks_pending_error_type",
            "tasks",
            ["type", "status", "error", "next_retry_at"],
            unique=False,
            sqlite_where=sa.text("status = 'pending' AND error IS NOT NULL"),
        )

    # Reconcile table/index statistics across core tables so multi-index prefixes
    # introduced across 0033-0036 never suffer from partial sqlite_stat1 drift.
    for table_name in ("photos", "faces", "face_identities", "tasks"):
        if inspector.has_table(table_name):
            op.execute(f"ANALYZE {table_name}")


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("tasks"):
        _drop_index_if_exists(bind, "ix_tasks_pending_error_type", "tasks")
        op.create_index(
            "ix_tasks_pending_error_type",
            "tasks",
            ["type", "status"],
            unique=False,
            sqlite_where=sa.text("status = 'pending' AND error IS NOT NULL"),
        )

    if inspector.has_table("faces"):
        _drop_index_if_exists(bind, "ix_faces_cover_sqlite", "faces")

    if inspector.has_table("face_identities"):
        _drop_index_if_exists(bind, "ix_face_identities_owner_list", "face_identities")
