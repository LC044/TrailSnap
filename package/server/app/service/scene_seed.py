"""Bundled 5A scene reference data seeding and historical photo scene_id backfill."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import threading
from typing import Callable, Iterable
from uuid import UUID, uuid4

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene
from app.service.reference_data import reference_file_lock

logger = logging.getLogger(__name__)

STATE_SCHEMA_VERSION = 1
STATE_FILENAME = "scenes-seed-state.json"
DEFAULT_BACKFILL_BATCH_SIZE = 1000

_EARTH_RADIUS_METERS = 6371000.0

_state = "pending"
_thread: threading.Thread | None = None
_lock = threading.Lock()
_seed_ready = threading.Event()


@dataclass(frozen=True)
class _CompiledScene:
    scene_id: UUID
    min_lat: float
    max_lat: float
    min_lng: float
    max_lng: float
    polygon: tuple[tuple[float, float], ...] | None = None
    center_lat: float | None = None
    center_lng: float | None = None
    radius_meters: float | None = None


def seed_csv_path() -> Path:
    from app.core import paths

    return Path(paths.BUNDLE_ROOT) / "resources" / "scenes_5A.csv"


def state_file_path(data_dir: str | Path | None = None) -> Path:
    from app.core import paths

    base = Path(data_dir) if data_dir is not None else Path(paths.DATA_DIR)
    return base / STATE_FILENAME


def compute_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_projected_digest(data_dir: str | Path | None = None) -> str | None:
    target = state_file_path(data_dir)
    if not target.is_file():
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict) or payload.get("schema_version") != STATE_SCHEMA_VERSION:
        return None
    value = payload.get("csv_sha256")
    return value if isinstance(value, str) and value else None


def write_projected_digest(csv_sha256: str, data_dir: str | Path | None = None) -> None:
    target = state_file_path(data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_suffix(".json.tmp")
    payload = {
        "schema_version": STATE_SCHEMA_VERSION,
        "csv_sha256": csv_sha256,
    }
    staged.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(staged, target)


def _haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return _EARTH_RADIUS_METERS * (2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)))


def _point_in_polygon(lat: float, lng: float, polygon: tuple[tuple[float, float], ...]) -> bool:
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    p1_lat, p1_lng = polygon[0]
    for i in range(1, n + 1):
        p2_lat, p2_lng = polygon[i % n]
        if lng > min(p1_lng, p2_lng):
            if lng <= max(p1_lng, p2_lng):
                if lat <= max(p1_lat, p2_lat):
                    if p1_lng != p2_lng:
                        xinters = (lng - p1_lng) * (p2_lat - p1_lat) / (p2_lng - p1_lng) + p1_lat
                    else:
                        xinters = p1_lat
                    if p1_lat == p2_lat or lat <= xinters:
                        inside = not inside
        p1_lat, p1_lng = p2_lat, p2_lng
    return inside


def _parse_polygon(raw_polygon: object) -> list[list[float]] | None:
    if not raw_polygon:
        return None
    value = raw_polygon
    if isinstance(raw_polygon, str):
        try:
            value = json.loads(raw_polygon)
        except ValueError:
            return None
    if not isinstance(value, list):
        return None
    normalized: list[list[float]] = []
    for point in value:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            return None
        try:
            lat, lng = float(point[0]), float(point[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(lat) and math.isfinite(lng)):
            return None
        normalized.append([lat, lng])
    return normalized if normalized else None


def _compile_scenes(scenes: Iterable[Scene]) -> list[_CompiledScene]:
    compiled: list[_CompiledScene] = []
    for scene in scenes:
        poly = _parse_polygon(scene.polygon)
        if poly and len(poly) >= 3:
            pts = tuple((p[0], p[1]) for p in poly)
            lats = [p[0] for p in pts]
            lngs = [p[1] for p in pts]
            compiled.append(
                _CompiledScene(
                    scene_id=scene.id,
                    min_lat=min(lats),
                    max_lat=max(lats),
                    min_lng=min(lngs),
                    max_lng=max(lngs),
                    polygon=pts,
                )
            )
            continue

        if scene.radius and scene.radius > 0 and scene.latitude is not None and scene.longitude is not None:
            try:
                lat0 = float(scene.latitude)
                lng0 = float(scene.longitude)
                radius_m = float(scene.radius)
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(lat0) and math.isfinite(lng0) and radius_m > 0):
                continue
            dlat = (radius_m / _EARTH_RADIUS_METERS) * (180.0 / math.pi)
            cos_lat = max(abs(math.cos(math.radians(lat0))), 1e-6)
            dlng = (radius_m / (_EARTH_RADIUS_METERS * cos_lat)) * (180.0 / math.pi)
            compiled.append(
                _CompiledScene(
                    scene_id=scene.id,
                    min_lat=lat0 - dlat,
                    max_lat=lat0 + dlat,
                    min_lng=lng0 - dlng,
                    max_lng=lng0 + dlng,
                    center_lat=lat0,
                    center_lng=lng0,
                    radius_meters=radius_m,
                )
            )
    return compiled


def _match_compiled_scene(lat: float, lng: float, compiled_scenes: list[_CompiledScene]) -> UUID | None:
    for item in compiled_scenes:
        if lat < item.min_lat or lat > item.max_lat or lng < item.min_lng or lng > item.max_lng:
            continue
        if item.polygon is not None:
            if _point_in_polygon(lat, lng, item.polygon):
                return item.scene_id
        elif (
            item.radius_meters is not None
            and item.center_lat is not None
            and item.center_lng is not None
            and _haversine_meters(lat, lng, item.center_lat, item.center_lng) <= item.radius_meters
        ):
            return item.scene_id
    return None


def seed_default_scenes(db: Session, csv_path: Path | None = None) -> dict[str, int]:
    """Idempotently insert missing built-in public scenes from ``scenes_5A.csv``."""
    source = csv_path if csv_path is not None else seed_csv_path()
    if not source.is_file():
        logger.warning("Bundled scenes CSV not found at %s; skipping scene seed", source)
        return {"inserted": 0, "total_csv": 0}

    existing_rows = db.query(Scene.id, Scene.name, Scene.owner_id).all()
    existing_ids: set[UUID] = {row[0] for row in existing_rows if row[0] is not None}
    existing_public_names: set[str] = {
        row[1] for row in existing_rows if row[2] is None and row[1]
    }

    inserted = 0
    total_csv = 0
    to_add: list[Scene] = []

    with source.open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            name = (row.get("name") or "").strip()
            if not name:
                continue
            total_csv += 1

            raw_id = (row.get("id") or "").strip()
            try:
                scene_id = UUID(raw_id) if raw_id else uuid4()
            except ValueError:
                scene_id = uuid4()

            if scene_id in existing_ids or name in existing_public_names:
                continue

            polygon_data = _parse_polygon(row.get("polygon"))
            try:
                level = int(row["level"]) if row.get("level") else None
            except ValueError:
                level = None
            try:
                latitude = float(row["latitude"]) if row.get("latitude") else None
            except ValueError:
                latitude = None
            try:
                longitude = float(row["longitude"]) if row.get("longitude") else None
            except ValueError:
                longitude = None
            try:
                radius = int(row["radius"]) if row.get("radius") else 0
            except ValueError:
                radius = 0

            to_add.append(
                Scene(
                    id=scene_id,
                    name=name,
                    description=row.get("description") or "",
                    level=level,
                    address=row.get("address") or "",
                    latitude=latitude,
                    longitude=longitude,
                    radius=radius,
                    polygon=polygon_data,
                    is_custom=False,
                    owner_id=None,
                )
            )
            existing_ids.add(scene_id)
            existing_public_names.add(name)
            inserted += 1

    if to_add:
        db.add_all(to_add)
        db.commit()
        logger.info("Seeded %d built-in scenes from %s", inserted, source)

    return {"inserted": inserted, "total_csv": total_csv}


def backfill_historical_photo_scenes(
    session_factory: Callable[[], Session] | None = None,
    *,
    batch_size: int = DEFAULT_BACKFILL_BATCH_SIZE,
) -> dict[str, int]:
    """Assign built-in public ``scene_id`` to existing GPS photos that lack one.

    Reads only narrow indexed coordinate columns (``photo_id``, ``latitude``,
    ``longitude``) without touching disk media files or overwriting existing
    custom/manual scene assignments. Commits each bounded batch separately so
    SQLite write locks are never held across large libraries.
    """
    if session_factory is None:
        from app.db.session import SessionLocal

        session_factory = SessionLocal

    with session_factory() as db:
        public_scenes = db.query(Scene).filter(Scene.owner_id.is_(None)).all()
        compiled = _compile_scenes(public_scenes)

    if not compiled:
        return {"scanned": 0, "matched": 0}

    global_min_lat = min(s.min_lat for s in compiled)
    global_max_lat = max(s.max_lat for s in compiled)
    global_min_lng = min(s.min_lng for s in compiled)
    global_max_lng = max(s.max_lng for s in compiled)

    scanned = 0
    matched = 0
    last_photo_id: UUID | None = None

    while True:
        with session_factory() as db:
            query = db.query(
                PhotoMetadata.photo_id,
                PhotoMetadata.latitude,
                PhotoMetadata.longitude,
            ).filter(
                PhotoMetadata.scene_id.is_(None),
                PhotoMetadata.latitude.isnot(None),
                PhotoMetadata.longitude.isnot(None),
                PhotoMetadata.latitude >= global_min_lat,
                PhotoMetadata.latitude <= global_max_lat,
                PhotoMetadata.longitude >= global_min_lng,
                PhotoMetadata.longitude <= global_max_lng,
            )
            if last_photo_id is not None:
                query = query.filter(PhotoMetadata.photo_id > last_photo_id)

            rows = query.order_by(PhotoMetadata.photo_id).limit(batch_size).all()
            if not rows:
                break

            last_photo_id = rows[-1][0]
            scanned += len(rows)

            grouped_updates: dict[UUID, list[UUID]] = {}
            for photo_id, raw_lat, raw_lng in rows:
                try:
                    lat = float(raw_lat)
                    lng = float(raw_lng)
                except (TypeError, ValueError):
                    continue
                if not (math.isfinite(lat) and math.isfinite(lng)):
                    continue
                matched_scene_id = _match_compiled_scene(lat, lng, compiled)
                if matched_scene_id is not None:
                    grouped_updates.setdefault(matched_scene_id, []).append(photo_id)

            if grouped_updates:
                batch_matched = 0
                for target_scene_id, photo_ids in grouped_updates.items():
                    result = db.execute(
                        update(PhotoMetadata)
                        .where(
                            PhotoMetadata.photo_id.in_(photo_ids),
                            PhotoMetadata.scene_id.is_(None),
                        )
                        .values(scene_id=target_scene_id)
                    )
                    batch_matched += int(result.rowcount or 0)
                db.commit()
                matched += batch_matched

            if len(rows) < batch_size:
                break

    if matched:
        logger.info(
            "Historical photo scene backfill completed: scanned=%d matched=%d",
            scanned,
            matched,
        )
    return {"scanned": scanned, "matched": matched}


def ensure_scene_reference_data(
    session_factory: Callable[[], Session] | None = None,
    *,
    csv_path: Path | None = None,
    data_dir: str | Path | None = None,
    batch_size: int = DEFAULT_BACKFILL_BATCH_SIZE,
) -> dict[str, int | bool]:
    """Seed built-in scenes and run historical photo backfill when needed."""
    if session_factory is None:
        from app.db.session import SessionLocal

        session_factory = SessionLocal

    source = csv_path if csv_path is not None else seed_csv_path()
    if not source.is_file():
        logger.warning("Bundled scenes CSV not found at %s; skipping scene initialization", source)
        _seed_ready.set()
        return {"inserted": 0, "scanned": 0, "matched": 0, "backfill_ran": False}

    csv_digest = compute_file_sha256(source)

    with session_factory() as db:
        seed_result = seed_default_scenes(db, csv_path=source)
    _seed_ready.set()

    projected_digest = read_projected_digest(data_dir)
    needs_backfill = seed_result["inserted"] > 0 or projected_digest != csv_digest

    backfill_result = {"scanned": 0, "matched": 0}
    if needs_backfill:
        backfill_result = backfill_historical_photo_scenes(
            session_factory,
            batch_size=batch_size,
        )
        write_projected_digest(csv_digest, data_dir)

    return {
        "inserted": seed_result["inserted"],
        "scanned": backfill_result["scanned"],
        "matched": backfill_result["matched"],
        "backfill_ran": needs_backfill,
    }


def get_initialization_state() -> str:
    return _state


def _initialize() -> None:
    global _state
    try:
        with reference_file_lock("scenes-seed"):
            ensure_scene_reference_data()
        _state = "ready"
        logger.info("Scene reference data is ready")
    except Exception:
        _seed_ready.set()
        _state = "failed"
        logger.exception("Scene reference data initialization failed")


def start_background_initialization() -> None:
    global _thread, _state
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        if _state == "ready":
            return
        _state = "pending"
        _seed_ready.clear()
        _thread = threading.Thread(target=_initialize, name="scene-initialization", daemon=True)
        _thread.start()


def wait_for_scene_seed(timeout: float | None = 5.0) -> None:
    """Wait briefly for initial CSV seeding so early ``/scenes/list`` calls see default scenes.

    No-op when background scene initialization has not been started (e.g. isolated unit tests).
    """
    with _lock:
        thread = _thread
    if thread is not None and thread.is_alive() and not _seed_ready.is_set():
        _seed_ready.wait(timeout=timeout)


def wait_for_initialization() -> None:
    """Wait for both scene seeding and historical photo backfill to complete."""
    with _lock:
        thread = _thread
    if thread is not None:
        thread.join()
