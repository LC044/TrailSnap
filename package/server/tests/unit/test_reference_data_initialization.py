"""Tests for unified reference-data initialization, scene seeding, and photo backfill."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import threading
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401  register all ORM models
from app.crud import scene as scene_crud
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene
from app.db.models.user import User
from app.service import reference_data, scene_seed

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


@pytest.fixture
def sqlite_factory(tmp_path: Path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'reference-data.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def reset_scene_seed_globals(monkeypatch):
    monkeypatch.setattr(scene_seed, "_state", "pending")
    monkeypatch.setattr(scene_seed, "_thread", None)
    scene_seed._seed_ready.clear()
    yield
    if scene_seed._thread is not None and scene_seed._thread.is_alive():
        scene_seed._thread.join(3)


def _write_scenes_csv(csv_path: Path, rows: list[dict[str, object]]) -> Path:
    fieldnames = [
        "id",
        "name",
        "description",
        "level",
        "address",
        "latitude",
        "longitude",
        "radius",
        "polygon",
        "created_at",
        "is_custom",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return csv_path


def _add_photo_with_gps(
    db: Session,
    owner_id: UUID,
    lat: float | None,
    lng: float | None,
    *,
    scene_id: UUID | None = None,
    file_path: str = "/unmounted-external-disk/missing.jpg",
) -> UUID:
    photo_id = uuid4()
    photo = Photo(
        id=photo_id,
        owner_id=owner_id,
        filename=f"{photo_id}.jpg",
        file_path=file_path,
        file_type=FileType.image,
        size=123,
        is_deleted=False,
    )
    meta = PhotoMetadata(
        photo_id=photo_id,
        latitude=lat,
        longitude=lng,
        scene_id=scene_id,
    )
    db.add_all([photo, meta])
    db.flush()
    return photo_id


def test_reference_file_lock_serializes_workers_and_closes_handle(tmp_path: Path):
    events: list[str] = []
    first_entered = threading.Event()
    release_first = threading.Event()

    def worker_one():
        with reference_data.reference_file_lock("shared-seed", data_dir=tmp_path):
            events.append("one-enter")
            first_entered.set()
            release_first.wait(3)
            events.append("one-exit")

    def worker_two():
        assert first_entered.wait(2)
        with reference_data.reference_file_lock("shared-seed", data_dir=tmp_path):
            events.append("two-enter")

    t1 = threading.Thread(target=worker_one)
    t2 = threading.Thread(target=worker_two)
    t1.start()
    t2.start()
    assert first_entered.wait(2)
    release_first.set()
    t1.join(3)
    t2.join(3)

    assert events == ["one-enter", "one-exit", "two-enter"]
    # File handle must be closed on exit so Windows offline directory moves succeed.
    lock_file = tmp_path / "shared-seed.lock"
    assert lock_file.is_file()
    renamed = tmp_path / "shared-seed-moved.lock"
    lock_file.replace(renamed)
    assert renamed.is_file()


def test_unified_reference_data_isolates_failures_and_waits_for_all(tmp_path: Path, monkeypatch):
    from app.core import paths
    from railway import initialization as railway_init
    from railway import start as railway_start

    monkeypatch.setattr(paths, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(railway_init, "_state", "pending")
    monkeypatch.setattr(railway_init, "_thread", None)

    scene_id = str(uuid4())
    csv_path = _write_scenes_csv(
        tmp_path / "scenes_5A.csv",
        [
            {
                "id": scene_id,
                "name": "故宫博物院",
                "description": "",
                "level": "5",
                "address": "北京市东城区",
                "latitude": "39.914896",
                "longitude": "116.390865",
                "radius": "0",
                "polygon": json.dumps(
                    [
                        [39.90605, 116.38538],
                        [39.90644, 116.39739],
                        [39.92198, 116.39628],
                        [39.92145, 116.38477],
                    ]
                ),
                "created_at": "",
                "is_custom": "true",
            }
        ],
    )

    engine = create_engine(f"sqlite:///{(tmp_path / 'main.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    try:
        from app.db import session as db_session

        monkeypatch.setattr(db_session, "SessionLocal", factory)
        monkeypatch.setattr(scene_seed, "seed_csv_path", lambda: csv_path)
        monkeypatch.setattr(
            railway_start,
            "create_database",
            lambda: (_ for _ in ()).throw(RuntimeError("railway unavailable")),
        )

        reference_data.start_background_initialization()
        reference_data.wait_for_initialization()

        states = reference_data.get_initialization_states()
        assert states == {"scenes": "ready", "railway": "failed"}

        with factory() as db:
            seeded = db.query(Scene).filter(Scene.id == UUID(scene_id)).one()
            assert seeded.name == "故宫博物院"
            assert seeded.is_custom is False
            assert seeded.owner_id is None
    finally:
        engine.dispose()


def test_bundled_scenes_5a_csv_seeds_idempotently_and_ignores_private_same_name(
    sqlite_factory,
):
    bundled_csv = scene_seed.seed_csv_path()
    assert bundled_csv.is_file()

    with sqlite_factory() as db:
        user = User(id=uuid4(), username="private-owner", hashed_password="x", settings={})
        db.add(user)
        db.flush()
        # A user's private custom scene sharing a 5A name must not block seeding the public 5A scene.
        private_same_name = Scene(
            id=uuid4(),
            name="故宫博物院",
            owner_id=user.id,
            is_custom=True,
        )
        db.add(private_same_name)
        db.commit()

        first = scene_seed.seed_default_scenes(db, csv_path=bundled_csv)
        assert first["total_csv"] >= 350
        assert first["inserted"] == first["total_csv"]

        second = scene_seed.seed_default_scenes(db, csv_path=bundled_csv)
        assert second["inserted"] == 0

        public_palace = (
            db.query(Scene)
            .filter(Scene.name == "故宫博物院", Scene.owner_id.is_(None))
            .one()
        )
        assert public_palace.is_custom is False
        assert isinstance(public_palace.polygon, list)
        assert len(public_palace.polygon) >= 4


def test_get_scenes_waits_for_in_flight_background_seed(sqlite_factory, tmp_path: Path, monkeypatch):
    scene_id = uuid4()
    csv_path = _write_scenes_csv(
        tmp_path / "scenes.csv",
        [
            {
                "id": str(scene_id),
                "name": "天坛公园",
                "description": "",
                "level": "5",
                "address": "北京",
                "latitude": "39.882246",
                "longitude": "116.406578",
                "radius": "0",
                "polygon": json.dumps(
                    [
                        [39.8714, 116.39465],
                        [39.87173, 116.41464],
                        [39.8857, 116.4137],
                        [39.8853, 116.39379],
                    ]
                ),
                "created_at": "",
                "is_custom": "false",
            }
        ],
    )

    seed_started = threading.Event()
    allow_seed_finish = threading.Event()

    def delayed_initialize():
        seed_started.set()
        allow_seed_finish.wait(2)
        with sqlite_factory() as db:
            scene_seed.seed_default_scenes(db, csv_path=csv_path)
        scene_seed._seed_ready.set()
        scene_seed._state = "ready"

    monkeypatch.setattr(scene_seed, "_initialize", delayed_initialize)
    scene_seed.start_background_initialization()
    assert seed_started.wait(2)

    results_holder: list[Scene] = []

    def query_scenes():
        with sqlite_factory() as db:
            results_holder.extend(scene_crud.get_scenes(db))

    reader = threading.Thread(target=query_scenes)
    reader.start()
    allow_seed_finish.set()
    reader.join(3)
    scene_seed.wait_for_initialization()

    assert [s.name for s in results_holder] == ["天坛公园"]


def test_historical_photo_backfill_matches_polygon_and_radius_without_overwriting_custom_or_foreign(
    sqlite_factory,
    tmp_path: Path,
):
    poly_scene_id = uuid4()
    radius_scene_id = uuid4()
    csv_path = _write_scenes_csv(
        tmp_path / "scenes.csv",
        [
            {
                "id": str(poly_scene_id),
                "name": "故宫博物院",
                "description": "",
                "level": "5",
                "address": "北京",
                "latitude": "39.914896",
                "longitude": "116.390865",
                "radius": "0",
                "polygon": json.dumps(
                    [
                        [39.90605, 116.38538],
                        [39.90644, 116.39739],
                        [39.92198, 116.39628],
                        [39.92145, 116.38477],
                    ]
                ),
                "created_at": "",
                "is_custom": "false",
            },
            {
                "id": str(radius_scene_id),
                "name": "圆形地标景区",
                "description": "",
                "level": "5",
                "address": "上海",
                "latitude": "31.2397",
                "longitude": "121.4998",
                "radius": "600",
                "polygon": "",
                "created_at": "",
                "is_custom": "false",
            },
        ],
    )

    with sqlite_factory() as db:
        owner = User(id=uuid4(), username="owner-a", hashed_password="x", settings={})
        stranger = User(id=uuid4(), username="owner-b", hashed_password="x", settings={})
        db.add_all([owner, stranger])
        db.flush()

        custom_scene = Scene(id=uuid4(), name="我的私藏机位", owner_id=owner.id, is_custom=True)
        foreign_private = Scene(
            id=uuid4(),
            name="他人私有景区",
            owner_id=stranger.id,
            is_custom=True,
            polygon=[[22.50, 114.00], [22.50, 114.10], [22.60, 114.10], [22.60, 114.00]],
        )
        db.add_all([custom_scene, foreign_private])
        db.flush()

        in_poly_1 = _add_photo_with_gps(db, owner.id, 39.9150, 116.3908)
        in_poly_2 = _add_photo_with_gps(db, owner.id, 39.9120, 116.3915)
        in_radius = _add_photo_with_gps(db, owner.id, 31.2405, 121.5002)
        already_custom = _add_photo_with_gps(
            db, owner.id, 39.9150, 116.3908, scene_id=custom_scene.id
        )
        in_foreign_only = _add_photo_with_gps(db, owner.id, 22.55, 114.05)
        outside_all = _add_photo_with_gps(db, owner.id, 48.8584, 2.2945)
        no_gps = _add_photo_with_gps(db, owner.id, None, None)
        db.commit()

        custom_scene_id = custom_scene.id

    # batch_size=2 exercises keyset pagination across multiple transactions
    result = scene_seed.ensure_scene_reference_data(
        sqlite_factory,
        csv_path=csv_path,
        data_dir=tmp_path,
        batch_size=2,
    )
    assert result["inserted"] == 2
    assert result["backfill_ran"] is True
    assert result["matched"] == 3

    with sqlite_factory() as db:
        mapping = {
            row.photo_id: row.scene_id
            for row in db.query(PhotoMetadata).all()
        }

    assert mapping[in_poly_1] == poly_scene_id
    assert mapping[in_poly_2] == poly_scene_id
    assert mapping[in_radius] == radius_scene_id
    assert mapping[already_custom] == custom_scene_id
    assert mapping[in_foreign_only] is None
    assert mapping[outside_all] is None
    assert mapping[no_gps] is None


def test_scene_backfill_resumes_after_interrupted_sentinel_skips_when_unchanged_and_reruns_on_csv_update(
    sqlite_factory,
    tmp_path: Path,
    monkeypatch,
):
    first_scene_id = uuid4()
    second_scene_id = uuid4()
    initial_rows = [
        {
            "id": str(first_scene_id),
            "name": "颐和园",
            "description": "",
            "level": "5",
            "address": "北京",
            "latitude": "39.991017",
            "longitude": "116.26198",
            "radius": "0",
            "polygon": json.dumps(
                [
                    [39.97185, 116.25586],
                    [39.97264, 116.27869],
                    [39.99757, 116.27774],
                    [39.98593, 116.23886],
                ]
            ),
            "created_at": "",
            "is_custom": "false",
        }
    ]
    csv_path = _write_scenes_csv(tmp_path / "scenes.csv", initial_rows)

    with sqlite_factory() as db:
        owner = User(id=uuid4(), username="resume-owner", hashed_password="x", settings={})
        db.add(owner)
        db.flush()
        first_photo = _add_photo_with_gps(db, owner.id, 39.9880, 116.2680)
        second_photo = _add_photo_with_gps(db, owner.id, 30.2400, 120.1450)
        # Simulate crash after Phase 1 seeded scenes, before backfill & state file finished:
        scene_seed.seed_default_scenes(db, csv_path=csv_path)
        db.commit()

    assert not scene_seed.state_file_path(tmp_path).exists()

    # Restart 1: inserted == 0, but missing state sentinel triggers backfill recovery.
    resumed = scene_seed.ensure_scene_reference_data(
        sqlite_factory,
        csv_path=csv_path,
        data_dir=tmp_path,
    )
    assert resumed["inserted"] == 0
    assert resumed["backfill_ran"] is True
    assert resumed["matched"] == 1
    assert scene_seed.state_file_path(tmp_path).is_file()

    # Restart 2: unchanged CSV digest + 0 newly inserted scenes -> skips photo table scan.
    backfill_called = False
    original_backfill = scene_seed.backfill_historical_photo_scenes

    def fail_if_called(*args, **kwargs):
        nonlocal backfill_called
        backfill_called = True
        return original_backfill(*args, **kwargs)

    monkeypatch.setattr(scene_seed, "backfill_historical_photo_scenes", fail_if_called)
    steady = scene_seed.ensure_scene_reference_data(
        sqlite_factory,
        csv_path=csv_path,
        data_dir=tmp_path,
    )
    assert steady["backfill_ran"] is False
    assert backfill_called is False
    monkeypatch.setattr(scene_seed, "backfill_historical_photo_scenes", original_backfill)

    # Upgrade 3: bundled CSV adds a new 5A scene -> digest change imports & backfills second_photo.
    updated_rows = initial_rows + [
        {
            "id": str(second_scene_id),
            "name": "西湖风景名胜区",
            "description": "",
            "level": "5",
            "address": "杭州",
            "latitude": "30.24",
            "longitude": "120.145",
            "radius": "0",
            "polygon": json.dumps(
                [
                    [30.2200, 120.1200],
                    [30.2200, 120.1700],
                    [30.2600, 120.1700],
                    [30.2600, 120.1200],
                ]
            ),
            "created_at": "",
            "is_custom": "false",
        }
    ]
    _write_scenes_csv(csv_path, updated_rows)

    upgraded = scene_seed.ensure_scene_reference_data(
        sqlite_factory,
        csv_path=csv_path,
        data_dir=tmp_path,
    )
    assert upgraded["inserted"] == 1
    assert upgraded["backfill_ran"] is True
    assert upgraded["matched"] == 1

    with sqlite_factory() as db:
        mapping = {row.photo_id: row.scene_id for row in db.query(PhotoMetadata).all()}
    assert mapping[first_photo] == first_scene_id
    assert mapping[second_photo] == second_scene_id
