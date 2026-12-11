# -*- coding: utf-8 -*-
"""Nightly watch 2026-12-11 slot2 · REQ-303 国家级位置查询盲区补测。

此前覆盖到的盲区（app/crud/location.py）：
- get_location_photos 的 level="country" 分支只被"空结果"方式触达，
  从未验证按 country 列过滤、排序与日期区间；
- get_timeline_nodes 的 level="country" 分支（base_loc/base_level）
  以及 base_loc 为空时回退到 city 名称但 level 仍为 country 的分支未覆盖。
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from app.crud import location as location_crud
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture
def owner(face_sqlite_session):
    db = face_sqlite_session
    user = User(id=uuid.uuid4(), username="country-owner", hashed_password="x", is_active=True)
    db.add(user)
    db.commit()
    return user


def _add_photo(db, owner, name, when, *, country="中国", province="", city="", district="",
               latitude=30.5, longitude=104.0):
    photo = Photo(id=uuid.uuid4(), owner_id=owner.id, filename=name, file_path=name,
                  file_type=FileType.image, photo_time=when, is_deleted=False)
    db.add(photo)
    db.flush()
    db.add(PhotoMetadata(photo_id=photo.id, country=country, province=province, city=city,
                         district=district, latitude=latitude, longitude=longitude))
    db.flush()
    return photo


# --------------------------------------------------------------------------- #
# get_location_photos(level="country")
# --------------------------------------------------------------------------- #


def test_location_photos_filters_by_country_and_orders_by_time(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_photo(db, owner, "cn-old.jpg", datetime(2024, 5, 1, 10, 0), country="中国")
    _add_photo(db, owner, "cn-new.jpg", datetime(2024, 7, 2, 12, 0), country="中国")
    _add_photo(db, owner, "jp.jpg", datetime(2024, 6, 1, 9, 0), country="日本")
    db.commit()

    photos = location_crud.get_location_photos(db, owner.id, "中国", level="country")

    assert [p.filename for p in photos] == ["cn-new.jpg", "cn-old.jpg"]


def test_location_photos_country_level_respects_the_date_range(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_photo(db, owner, "in-range.jpg", datetime(2024, 5, 15, 10, 0), country="中国")
    _add_photo(db, owner, "out-range.jpg", datetime(2024, 9, 15, 10, 0), country="中国")
    db.commit()

    photos = location_crud.get_location_photos(
        db, owner.id, "中国", level="country",
        start_date="2024-01-01", end_date="2024-06-30",
    )

    assert [p.filename for p in photos] == ["in-range.jpg"]


def test_location_photos_country_level_skips_photos_without_country(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_photo(db, owner, "no-country.jpg", datetime(2024, 5, 1, 10, 0), country="")
    _add_photo(db, owner, "cn.jpg", datetime(2024, 5, 1, 11, 0), country="中国")
    db.commit()

    photos = location_crud.get_location_photos(db, owner.id, "中国", level="country")

    assert [p.filename for p in photos] == ["cn.jpg"]


# --------------------------------------------------------------------------- #
# get_timeline_nodes(level="country")
# --------------------------------------------------------------------------- #


def test_timeline_nodes_country_level_uses_the_country_name(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_photo(db, owner, "a.jpg", datetime(2025, 3, 1, 10, 0), country="日本")
    _add_photo(db, owner, "b.jpg", datetime(2025, 3, 1, 15, 0), country="日本")
    db.commit()

    response = location_crud.get_timeline_nodes(db, owner.id, level="country")

    assert response.nodes
    node = response.nodes[0]
    assert node.locationName == "日本"
    assert node.level == "country"
    assert node.photoCount == 2
    assert node.startTime == datetime(2025, 3, 1, 10, 0)
    assert node.endTime == datetime(2025, 3, 1, 15, 0)


def test_timeline_nodes_country_level_falls_back_to_city_but_keeps_country_level(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_photo(db, owner, "a.jpg", datetime(2025, 3, 2, 10, 0), country="", province="四川省", city="成都市")
    db.commit()

    response = location_crud.get_timeline_nodes(db, owner.id, level="country")

    assert response.nodes
    node = response.nodes[0]
    assert node.locationName == "成都市"
    assert node.level == "country"


def test_timeline_nodes_country_level_filters_by_date_range(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_photo(db, owner, "in-range.jpg", datetime(2025, 3, 3, 10, 0), country="中国")
    _add_photo(db, owner, "out-range.jpg", datetime(2025, 8, 3, 10, 0), country="中国")
    db.commit()

    response = location_crud.get_timeline_nodes(
        db, owner.id, level="country",
        start_date="2025-01-01", end_date="2025-06-30",
    )

    assert [n.locationName for n in response.nodes] == ["中国"]
    assert response.nodes[0].photoCount == 1