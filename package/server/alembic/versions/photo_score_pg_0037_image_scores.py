"""image_scores

Revision ID: photo_score_pg_0037
Revises: query_perf_pg_0036
Create Date: 2026-12-30 00:16:12.428757

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'photo_score_pg_0037'
down_revision: Union[str, None] = 'query_perf_pg_0036'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    key = sa.Uuid() if op.get_bind().dialect.name == "postgresql" else sa.String(36)
    op.create_table("image_scores",
        sa.Column("photo_id", key, sa.ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True),
        *(sa.Column(name, sa.Float(), nullable=False) for name in
          ("quality_score", "memory_score", "pass_prob", "reject_prob", "rank_score")),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("embedding_model", sa.String(80), nullable=False),
        sa.Column("vector_revision", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    for name in ("quality_score", "memory_score"):
        op.create_index("ix_image_scores_" + name, "image_scores", [name])
    op.execute("""
        INSERT INTO tasks (id, type, status, priority, payload, attempt_count, total_items,
                           processed_items, created_at, updated_at)
        SELECT 'afe0252f-999a-4214-b201-5c9a6a903b37', 'IMAGE_SCORE', 'pending', 8, '{}',
               0, 0, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        WHERE EXISTS (SELECT 1 FROM image_vectors WHERE model_name = 'chinese-clip-ViT-B-16')
    """)


def downgrade() -> None:
    op.execute("DELETE FROM tasks WHERE type = 'IMAGE_SCORE'")
    op.drop_table("image_scores")
