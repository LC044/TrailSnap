"""Pack legacy SQLite JSON vectors into lossless little-endian float64 BLOBs."""

import json
import math
import struct

from alembic import op
import sqlalchemy as sa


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


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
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


def downgrade():
    bind = op.get_bind()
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
