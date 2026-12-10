"""Unit tests for country-level location queries and hour-bucket timeline ordering."""

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.crud.location import (
    get_location_distribution,
    get_location_statistics,
    get_locations,
    get_timeline_nodes,
)
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene

pytestmark = [pytest.mark.smoke, pytest.mark.module_location]


@pytest.fixture
def location_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def _add_geo_photo(
    db: Session,
    owner_id,
    *,
    at: str,
    lat: float,
    lng: float,
    country: str = "中国",
    province: str = "四川省",
    city: str = "阿坝藏族羌族自治州",
    district: str = "九寨沟县",
    scene_id=None,
):
    pid = uuid4()
    db.add(
        Photo(
            id=pid,
            owner_id=owner_id,
            filename=f"{pid}.jpg",
            file_path=f"/test/{pid}.jpg",
            file_type=FileType.image,
            size=1024,
            is_deleted=False,
            photo_time=datetime.fromisoformat(at),
        )
    )
    db.add(
        PhotoMetadata(
            photo_id=pid,
            latitude=lat,
            longitude=lng,
            country=country,
            province=province,
            city=city,
            district=district,
            scene_id=scene_id,
        )
    )
    return pid


def test_country_level_locations_distribution_and_timeline(location_db):
    db = location_db
    owner = uuid4()

    _add_geo_photo(
        db,
        owner,
        at="2025-02-08T10:00:00",
        lat=30.57,
        lng=104.06,
        country="中国",
        province="四川省",
        city="成都市",
        district="成华区",
    )
    _add_geo_photo(
        db,
        owner,
        at="2025-05-01T14:30:00",
        lat=35.68,
        lng=139.77,
        country="日本",
        province="",
        city="",
        district="",
    )
    db.commit()

    stats = get_location_statistics(db, owner)
    assert stats["country_count"] == 2

    countries = get_locations(db, owner, level="country")
    assert {row["name"] for row in countries} == {"中国", "日本"}
    assert all(row["level"] == "country" for row in countries)

    dist = get_location_distribution(db, owner, level="country")
    assert {row["name"]: row["count"] for row in dist} == {"中国": 1, "日本": 1}

    # Even in city-level timeline, overseas photo with empty city/province/district falls back to country name
    timeline_city = get_timeline_nodes(db, owner, level="city")
    assert [n.locationName for n in timeline_city.nodes] == ["日本", "成都市"]


def test_get_timeline_nodes_preserves_same_day_split_visits_around_scene(location_db):
    db = location_db
    owner = uuid4()
    jiuzhai = Scene(
        id=uuid4(),
        owner_id=owner,
        name="九寨沟景区",
        is_custom=True,
        latitude=33.16,
        longitude=103.90,
        radius=5000,
    )
    db.add(jiuzhai)
    db.flush()

    # 10:01 outside gate -> 11:00 & 15:30 inside Jiuzhaigou Scene -> 16:57 outside gate again
    _add_geo_photo(db, owner, at="2025-02-13T10:01:59", lat=33.27, lng=103.91, scene_id=None)
    _add_geo_photo(db, owner, at="2025-02-13T11:00:00", lat=33.15, lng=103.90, scene_id=jiuzhai.id)
    _add_geo_photo(db, owner, at="2025-02-13T15:30:00", lat=33.13, lng=103.89, scene_id=jiuzhai.id)
    _add_geo_photo(db, owner, at="2025-02-13T16:57:14", lat=33.27, lng=103.91, scene_id=None)
    db.commit()

    res = get_timeline_nodes(db, owner, level="city")
    # Returned newest-first: 16:57 Aba -> 11:00..15:30 Jiuzhaigou -> 10:01 Aba (NOT collapsed into 2 misordered nodes!)
    assert [(n.locationName, n.photoCount) for n in res.nodes] == [
        ("阿坝藏族羌族自治州", 1),
        ("九寨沟景区", 2),
        ("阿坝藏族羌族自治州", 1),
    ]
    assert res.nodes[0].startTime == datetime(2025, 2, 13, 16, 57, 14)
    assert res.nodes[1].startTime == datetime(2025, 2, 13, 11, 0, 0)
    assert res.nodes[1].endTime == datetime(2025, 2, 13, 15, 30, 0)
    assert res.nodes[2].startTime == datetime(2025, 2, 13, 10, 1, 59)
