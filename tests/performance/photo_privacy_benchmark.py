"""Run the photo privacy SQL acceptance against isolated PostgreSQL and SQLite tables."""

import argparse
import json
import os
from pathlib import Path
from statistics import median, quantiles
import sys
from time import perf_counter
from uuid import uuid4

from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "package" / "server"))


OWNER = "00000000-0000-0000-0000-000000000001"


def prepare(db, count):
    pg = db.dialect.name == "postgresql"
    if pg:
        schema = f"privacy_bench_{uuid4().hex}"
        db.exec_driver_sql(f"CREATE SCHEMA {schema}")
        db.exec_driver_sql(f"SET LOCAL search_path TO {schema}, public")
    kind = "UUID" if pg else "TEXT"
    db.exec_driver_sql(f"CREATE TABLE users(id {kind} PRIMARY KEY)")
    db.exec_driver_sql(f"INSERT INTO users VALUES ('{OWNER}')")
    db.exec_driver_sql(f"""CREATE TABLE photos(
        id {kind} PRIMARY KEY, owner_id {kind}, is_deleted BOOLEAN DEFAULT false,
        is_hidden BOOLEAN DEFAULT false,
        vault_id {kind}, photo_time INTEGER, city INTEGER, filename TEXT,
        is_public BOOLEAN GENERATED ALWAYS AS (vault_id IS NULL AND NOT is_hidden) {"STORED" if pg else "VIRTUAL"}
    )""")
    db.exec_driver_sql(f"""CREATE TABLE face_identities(
        id {kind} PRIMARY KEY, owner_id {kind}, is_deleted BOOLEAN DEFAULT false, is_hidden BOOLEAN DEFAULT false
    )""")
    db.exec_driver_sql(f"""CREATE TABLE faces(
        id INTEGER PRIMARY KEY, photo_id {kind}, face_identity_id {kind}, is_deleted BOOLEAN DEFAULT false
    )""")

    def insert_population(table, size, columns, select):
        if pg:
            numbers = f"SELECT generate_series(1,{size}) AS n"
        else:
            numbers = f"WITH RECURSIVE numbers(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM numbers WHERE n<{size}) SELECT n FROM numbers"
        db.exec_driver_sql(f"INSERT INTO {table} ({columns}) SELECT {select} FROM ({numbers}) population")

    def uid(value):
        if pg:
            return f"md5(CAST(({value}) AS text))::uuid"
        return f"printf('%032x', ({value}))"

    insert_population("photos", count, "id, owner_id, photo_time, city, filename",
                      f"{uid('n')}, '{OWNER}', n, mod(n,120), 'image-' || n || '.jpg'")
    insert_population("face_identities", 1000, "id, owner_id", f"{uid('n')}, '{OWNER}'")
    insert_population("faces", count, "id, photo_id, face_identity_id",
                      f"n, {uid('n')}, {uid('mod(n,1000)+1')}")
    db.exec_driver_sql("CREATE INDEX photo_time_idx ON photos(owner_id,is_deleted,photo_time,id)")
    db.exec_driver_sql("CREATE INDEX face_photo_idx ON faces(photo_id,face_identity_id)")
    db.exec_driver_sql("CREATE INDEX face_identity_idx ON faces(face_identity_id,photo_id)")
    return uid


def measure(db, statements, repeats, rounds):
    results = [[] for _ in statements]
    for round_no in range(rounds):
        samples = [[] for _ in statements]
        for i in range(repeats + 10):
            for j in ((0, 1) if (i + round_no) % 2 == 0 else (1, 0)):
                start = perf_counter()
                db.exec_driver_sql(statements[j]).fetchall()
                if i >= 10:
                    samples[j].append(1000 * (perf_counter() - start))
        for i in range(len(statements)):
            results[i].append(quantiles(samples[i], n=20)[18])
    return [median(values) for values in results]


def measure_import(db, next_id, uid):
    batch = 250
    if db.dialect.name == "postgresql":
        numbers = f"SELECT generate_series({next_id},{next_id + batch - 1}) AS n"
    else:
        numbers = (f"WITH RECURSIVE nn(n) AS (SELECT {next_id} UNION ALL SELECT n+1 FROM nn "
                   f"WHERE n<{next_id + batch - 1}) SELECT n FROM nn")
    samples = []
    for attempt in range(14):
        with db.begin_nested() as nested:
            start = perf_counter()
            db.exec_driver_sql(
                f"INSERT INTO photos(id,owner_id,photo_time) SELECT {uid('n')},'{OWNER}',n FROM ({numbers}) q"
            )
            db.exec_driver_sql(
                f"INSERT INTO faces(id,photo_id,face_identity_id) "
                f"SELECT n,{uid('n')},{uid('mod(n,1000)+1')} FROM ({numbers}) q"
            )
            if attempt >= 4:
                samples.append(1000 * (perf_counter() - start))
            nested.rollback()
    return median(samples)


def run(db, count, repeats, rounds):
    pg = db.dialect.name == "postgresql"
    uid = prepare(db, count)
    false = "false" if pg else "0"
    active = f"is_public={'true' if pg else '1'}"
    base_import_ms = measure_import(db, count + 1, uid)
    order_key = "photo_time DESC NULLS LAST,id DESC" if pg else "photo_time,id"
    db.exec_driver_sql(f"CREATE INDEX visible_time_idx ON photos(owner_id,is_deleted,is_public,{order_key}) WHERE {active}")
    candidate_import_ms = measure_import(db, count + 1, uid)
    yield {
        "db": db.dialect.name, "photos": count, "scenario": "import batch",
        "baseline_ms": round(base_import_ms, 3), "candidate_ms": round(candidate_import_ms, 3),
        "pass": candidate_import_ms <= base_import_ms / 0.9,
    }
    for table in ("photos", "faces", "face_identities"):
        db.exec_driver_sql(f"ANALYZE {table}")
    scenarios = [
        ("first page", "id", "", " ORDER BY photo_time DESC NULLS LAST,id DESC LIMIT 50", False),
        ("deep page", "id", "", f" ORDER BY photo_time DESC NULLS LAST,id DESC LIMIT 50 OFFSET {count//10}", False),
        ("point read", "id", f" AND id={uid('17')}", "", False),
        ("search", "id", " AND filename LIKE 'image-123" + ("%%" if pg else "%") + "'", " ORDER BY photo_time DESC NULLS LAST,id DESC LIMIT 50", False),
        ("map groups", "city,count(*)", "", " GROUP BY city", True),
        ("gallery count", "count(*)", "", "", True),
    ]
    for hidden in (0, 10, 300):
        db.exec_driver_sql("UPDATE photos SET vault_id=NULL WHERE vault_id IS NOT NULL")
        if hidden:
            db.exec_driver_sql(f"UPDATE photos SET vault_id='{OWNER}' WHERE id IN "
                               f"(SELECT photo_id FROM faces WHERE face_identity_id IN "
                               f"(SELECT id FROM face_identities WHERE owner_id='{OWNER}' ORDER BY id LIMIT {hidden}))")
        actual = db.exec_driver_sql("SELECT count(*) FROM photos WHERE vault_id IS NOT NULL").scalar_one()
        assert actual == hidden * (count // 1000), (actual, hidden)
        for name, fields, filters, tail, aggregate in scenarios:
            where = f"WHERE owner_id='{OWNER}' AND is_deleted={false}{filters}"
            baseline = f"SELECT {fields} FROM photos {where}{tail}"
            candidate = f"SELECT {fields} FROM photos {where} AND {active}{tail}"
            base_ms, candidate_ms = measure(db, (baseline, candidate), repeats, rounds)
            limit = base_ms * .1 if aggregate else max(base_ms * .1, 2.0)
            row = {
                "db": db.dialect.name, "photos": count, "hidden_pct": hidden / 10, "scenario": name,
                "baseline_ms": round(base_ms, 3), "candidate_ms": round(candidate_ms, 3),
                "pass": candidate_ms - base_ms <= limit,
            }
            if hidden == 10 and name in {"first page", "deep page", "map groups"}:
                explain = "EXPLAIN (ANALYZE, BUFFERS)" if pg else "EXPLAIN QUERY PLAN"
                row["plan"] = [str(result[-1]) for result in db.exec_driver_sql(f"{explain} {candidate}")]
            yield row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[10_000, 100_000])
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    urls = ["sqlite://", os.environ["TS_DB_URL"]]
    passed = True
    for url in urls:
        for count in args.sizes:
            engine = create_engine(url, echo=False)
            with engine.connect() as db:
                try:
                    for row in run(db, count, args.samples, args.rounds):
                        print(json.dumps(row), flush=True)
                        passed &= row["pass"]
                finally:
                    db.rollback()
            engine.dispose()
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
