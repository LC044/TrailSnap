"""Compare 50 concurrent thumbnail responses with and without database visibility checks."""

import asyncio
import json
import os
from pathlib import Path
from statistics import quantiles
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI
from fastapi.responses import FileResponse
import httpx
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "package" / "server"))
from app.api import media


async def benchmark(engine, folder, ids, owner_id):
    thumbnail = folder / "preview.webp"
    thumbnail.write_bytes(bytes(4096))
    media.engine = engine
    media.user_storage.get_cached_storage_base = lambda *_: str(folder)
    media.user_storage.get_user_root = lambda *_: str(folder)
    media._get_thumbnail_path = lambda *_: str(thumbnail)
    app = FastAPI()
    app.include_router(media.router, prefix="/candidate")

    @app.get("/baseline/{owner}/{photo}/thumbnail")
    def baseline(owner, photo):
        root = os.path.realpath(folder)
        path = os.path.realpath(thumbnail)
        assert os.path.commonpath((path, root)) == root and os.path.isfile(path)
        return FileResponse(path, media_type="image/webp")

    results = [[], []]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        for attempt in range(110):
            for i in ((0, 1) if attempt % 2 == 0 else (1, 0)):
                prefix = ("baseline", "candidate")[i]
                start = perf_counter()
                replies = await asyncio.gather(*(client.get(f"/{prefix}/{owner_id}/{photo}/thumbnail") for photo in ids))
                assert all(reply.status_code == 200 for reply in replies)
                if attempt >= 10:
                    results[i].append(1000 * (perf_counter() - start))
    return [quantiles(times, n=20)[18] for times in results]


def run(engine, folder):
    pg = engine.dialect.name == "postgresql"
    schema = f"privacy_media_measure_{uuid4().hex}" if pg else None
    name = f"{schema}.photos" if pg else "photos"
    field_type = "uuid" if pg else "text"
    owner = uuid4()
    ids = [uuid4() for _ in range(50)]
    with engine.begin() as database:
        if schema:
            database.exec_driver_sql(f"CREATE SCHEMA {schema}")
        database.exec_driver_sql(
            f"CREATE TABLE {name} (id {field_type} PRIMARY KEY, owner_id {field_type}, "
            "is_deleted boolean DEFAULT false, is_public boolean DEFAULT true)"
        )
        database.execute(
            text(f"INSERT INTO {name}(id,owner_id) VALUES (:photo,:owner)"),
            [{"photo": str(photo), "owner": str(owner)} for photo in ids],
        )
    try:
        effective = engine.execution_options(schema_translate_map={None: schema}) if schema else engine
        base, current = asyncio.run(benchmark(effective, folder, ids, owner))
        passed = current - base <= max(base * .1, 2)
        print(json.dumps({
            "db": engine.dialect.name, "scenario": "50 concurrent thumbnails",
            "baseline_ms": round(base, 2), "candidate_ms": round(current, 2), "pass": passed,
        }), flush=True)
        return passed
    finally:
        if schema:
            with engine.begin() as database:
                database.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        engine.dispose()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="trailsnap-privacy-media-") as work:
        folder = Path(work)
        sqlite = create_engine(f"sqlite:///{(folder / 'bench.db').as_posix()}")
        pg = create_engine(os.environ["TS_DB_URL"])
        results = [run(sqlite, folder), run(pg, folder)]
        raise SystemExit(0 if all(results) else 1)
