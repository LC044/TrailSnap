"""年报「地点」指标的确定性聚合覆盖（#585 单次扫描重构后的盲区）。

#585 把 /annual-report/location 从「多次分组查询 + N+1 取封面」改成一次
(Photo, PhotoMetadata) 扫描 + 内存聚合，并按拍摄时间升序确定性地选取城市封面。
本文件用真实 SQLite 会话锁住三个新语义：

1. 城市封面 = 该城市**最早**拍摄的那张照片（photo_time 升序，id 升序兜底）；
2. Top Cities 计数相同时按最早出现的城市排序，并且只保留前三个；
3. 只有纬度、没有经纬度的照片不参与城市坐标平均，也不计入地图点位数量。
"""

from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.annual_report import get_report_location
from app.db.base import Base
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_metadata import PhotoMetadata


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]

START = datetime(2025, 1, 1)
END = datetime(2025, 12, 31, 23, 59, 59)


@pytest.fixture
def report_session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_photo(db, owner_id, photo_time, city=None, province=None, lat=None, lng=None):
    photo = Photo(
        id=uuid4(), owner_id=owner_id, file_path=f"/{uuid4()}.jpg",
        photo_time=photo_time, file_type=FileType.image,
        image_type=ImageType.CAMERA, is_deleted=False, size=1024,
    )
    db.add(photo)
    db.add(PhotoMetadata(
        photo_id=photo.id, city=city, province=province,
        latitude=lat, longitude=lng,
    ))
    db.commit()
    return photo


def report_location(db, owner_id):
    return get_report_location(
        start_time=START, end_time=END, db=db,
        current_user=SimpleNamespace(id=owner_id),
    )


def test_city_cover_is_the_earliest_photo_of_that_city(report_session):
    db = report_session
    owner_id = uuid4()
    latest = add_photo(db, owner_id, datetime(2025, 5, 1), "上海", "上海市", 31.2404, 121.4837)
    earliest = add_photo(db, owner_id, datetime(2025, 3, 1), "上海", "上海市", 31.2304, 121.4737)
    middle = add_photo(db, owner_id, datetime(2025, 4, 1), "上海", "上海市", 31.2354, 121.4787)

    result = report_location(db, owner_id)

    points = {p.name: p for p in result.locationPoints}
    assert set(points) == {"上海"}
    assert str(earliest.id) in points["上海"].coverUrl
    assert str(middle.id) not in points["上海"].coverUrl
    assert str(latest.id) not in points["上海"].coverUrl


def test_top_cities_break_ties_by_earliest_photo_and_keep_three(report_session):
    db = report_session
    owner_id = uuid4()
    hangzhou_a = add_photo(db, owner_id, datetime(2025, 3, 1), "杭州", "浙江省", 30.2741, 120.1551)
    beijing = add_photo(db, owner_id, datetime(2025, 3, 2), "北京", "北京市", 39.9042, 116.4074)
    add_photo(db, owner_id, datetime(2025, 3, 3), "深圳", "广东省", 22.5431, 114.0579)
    add_photo(db, owner_id, datetime(2025, 3, 4), "广州", "广东省", 23.1291, 113.2644)
    hangzhou_b = add_photo(db, owner_id, datetime(2025, 3, 5), "杭州", "浙江省", 30.2741, 120.1551)

    result = report_location(db, owner_id)

    assert result.lightenCityNum == 4
    top = [(row.cityName, row.photoCount) for row in result.topCities]
    # 杭州两张照片排在最前；北京/深圳/广州各一张，按最早出现顺序排列并截断到三个。
    assert top == [("杭州", 2), ("北京", 1), ("深圳", 1)]
    assert "广州" not in {row.cityName for row in result.topCities}
    # 每个城市仍按自己的第一张照片做封面。
    points = {p.name: p for p in result.locationPoints}
    assert str(hangzhou_a.id) in points["杭州"].coverUrl
    assert str(hangzhou_b.id) not in points["杭州"].coverUrl
    assert str(beijing.id) in points["北京"].coverUrl


def test_photo_without_longitude_is_excluded_from_city_coordinates(report_session):
    db = report_session
    owner_id = uuid4()
    with_coord = add_photo(db, owner_id, datetime(2025, 3, 2), "上海", "上海市", 31.2304, 121.4737)
    # 只有纬度：旧实现用 SQL AVG(latitude) 会把它算进平均坐标，新实现应整行忽略。
    add_photo(db, owner_id, datetime(2025, 3, 1), "上海", "上海市", 99.0, None)

    result = report_location(db, owner_id)

    points = {p.name: p for p in result.locationPoints}
    assert points["上海"]["count"] == 1
    assert points["上海"]["lat"] == pytest.approx(31.2304, abs=1e-3)
    assert points["上海"]["lng"] == pytest.approx(121.4737, abs=1e-3)
    # 城市计数仍然按全部照片统计。
    assert result.lightenCityNum == 1
    assert result.topCities[0].photoCount == 2
    # 封面取该城市最早的一张照片，即使它没有完整坐标。
    assert str(with_coord.id) not in points["上海"].coverUrl
