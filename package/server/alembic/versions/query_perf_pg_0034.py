"""Paired PostgreSQL revision: covering and expression indexes for nav, tags, dashboard, and on-this-day queries."""

from alembic import op
import sqlalchemy as sa


revision = "query_perf_pg_0034"
down_revision = "face_query_pg_0033"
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
        _drop_index_if_exists(bind, "ix_photo_metadata_city_photo", "photo_metadata")
        op.create_index(
            "ix_photo_metadata_city_photo",
            "photo_metadata",
            ["city", "photo_id"],
            unique=False,
        )

    if inspector.has_table("photo_tag_relations"):
        _drop_index_if_exists(bind, "ix_photo_tag_relations_tag_alive", "photo_tag_relations")
        op.create_index(
            "ix_photo_tag_relations_tag_alive",
            "photo_tag_relations",
            ["tag_id", "photo_id", "is_deleted"],
            unique=False,
            postgresql_where=sa.text("is_deleted = false"),
        )

        _drop_index_if_exists(bind, "ix_photo_tag_relations_photo_tag_alive", "photo_tag_relations")
        op.create_index(
            "ix_photo_tag_relations_photo_tag_alive",
            "photo_tag_relations",
            ["photo_id", "is_deleted", "tag_id"],
            unique=False,
        )

    if inspector.has_table("photos"):
        _drop_index_if_exists(bind, "ix_photos_dashboard_summary", "photos")
        op.create_index(
            "ix_photos_dashboard_summary",
            "photos",
            ["owner_id", "is_deleted", "is_hidden", "vault_id", "file_type", "size", "upload_time"],
            unique=False,
        )

        op.execute("DROP INDEX IF EXISTS ix_photos_visible_owner_month_day")
        op.execute(
            """
            CREATE INDEX ix_photos_visible_owner_month_day
            ON photos (
                owner_id,
                is_deleted,
                is_public,
                EXTRACT(MONTH FROM photo_time),
                EXTRACT(DAY FROM photo_time),
                photo_time
            )
            WHERE is_public = true AND photo_time IS NOT NULL
            """
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("photos"):
        op.execute("DROP INDEX IF EXISTS ix_photos_visible_owner_month_day")
        _drop_index_if_exists(bind, "ix_photos_dashboard_summary", "photos")

    if inspector.has_table("photo_tag_relations"):
        _drop_index_if_exists(bind, "ix_photo_tag_relations_photo_tag_alive", "photo_tag_relations")
        _drop_index_if_exists(bind, "ix_photo_tag_relations_tag_alive", "photo_tag_relations")
        op.create_index(
            "ix_photo_tag_relations_tag_alive",
            "photo_tag_relations",
            ["tag_id", "photo_id"],
            unique=False,
            postgresql_where=sa.text("is_deleted = false"),
        )

    if inspector.has_table("photo_metadata"):
        _drop_index_if_exists(bind, "ix_photo_metadata_city_photo", "photo_metadata")
        op.create_index(
            "ix_photo_metadata_city_photo",
            "photo_metadata",
            ["city", "photo_id"],
            unique=False,
            postgresql_where=sa.text("city IS NOT NULL AND city <> ''"),
        )
