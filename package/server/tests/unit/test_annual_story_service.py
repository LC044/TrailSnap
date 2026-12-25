"""Unit tests for the in-app annual album report story builder."""

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.db.models  # noqa: F401 - register all ORM models
from app.db.base import Base
from app.db.models.image_description import ImageDescription
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_color import PhotoColor
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.models.trip import TrainTicket
from app.db.models.user import User
from app.service import annual_story


@pytest.fixture()
def session(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'story.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _user(db, name="owner"):
    user = User(id=uuid4(), username=name, email=f"{name}@example.com", hashed_password="x")
    db.add(user)
    db.flush()
    return user


def _photo(
    db,
    user,
    *,
    when: datetime,
    city: str = "",
    lat: float | None = None,
    lng: float | None = None,
    description: str = "山间日落，风很轻",
    narrative: str = "",
    quality: float = 85,
    memory: float = 70,
    tags: list[str] | None = None,
    colors: list[dict] | None = None,
    width: int = 1600,
    height: int = 1067,
    file_type: FileType = FileType.image,
    image_type: ImageType = ImageType.CAMERA,
    is_hidden: bool = False,
    in_vault: bool = False,
    with_tags: bool = True,
):
    photo = Photo(
        id=uuid4(),
        owner_id=user.id,
        _file_path=f"/tmp/{uuid4()}.jpg",
        file_type=file_type,
        photo_time=when,
        width=width,
        height=height,
        image_type=image_type,
        is_hidden=is_hidden,
        vault_id=uuid4() if in_vault else None,
        is_deleted=False,
    )
    db.add(photo)
    db.flush()
    if city or lat is not None:
        db.add(PhotoMetadata(
            photo_id=photo.id,
            city=city or None,
            province=city[:2] if city else None,
            latitude=lat,
            longitude=lng,
        ))
    db.add(ImageDescription(
        photo_id=photo.id,
        description=description,
        narrative=narrative or None,
        quality_score=quality,
        memory_score=memory,
        tags=list(tags or []),
    ))
    if colors:
        db.add(PhotoColor(photo_id=photo.id, dominant_colors=colors))
    if with_tags and tags:
        for tag_name in tags:
            tag = PhotoTag(id=uuid4(), tag_name=tag_name, owner_id=user.id, is_deleted=False)
            db.add(tag)
            db.flush()
            db.add(PhotoTagRelation(photo_id=photo.id, tag_id=tag.id, is_deleted=False))
    return photo


def _story(db, user, year=2026):
    db.commit()
    return annual_story.build_annual_story(db, user.id, year)


def test_empty_library_returns_no_years_and_no_story(session):
    user = _user(session)
    session.commit()

    assert annual_story.available_years(session, user.id) == []
    assert annual_story.build_annual_story(session, user.id, 2026) is None


def test_story_uses_only_visible_owned_photos_and_reports_years(session):
    owner = _user(session, "owner")
    stranger = _user(session, "stranger")
    _photo(session, owner, when=datetime(2025, 5, 1, 10, 0), city="西安市", lat=34.26, lng=108.94,
           colors=[{"hex": "#F2643D", "ratio": 0.7}], tags=["风景", "旅行", "建筑"])
    _photo(session, owner, when=datetime(2026, 4, 12, 18, 30), city="西安市", lat=34.26, lng=108.94,
           colors=[{"hex": "#4D6854", "ratio": 0.6}], tags=["风景", "旅行", "建筑"])
    _photo(session, owner, when=datetime(2026, 7, 2, 9, 15), city="成都市", lat=30.57, lng=104.07,
           description="火锅和朋友，热气腾腾", tags=["美食", "朋友", "聚餐"],
           colors=[{"hex": "#EADCC5", "ratio": 0.5}])
    _photo(session, owner, when=datetime(2026, 8, 1, 12, 0), city="北京市", lat=39.9, lng=116.4,
           is_hidden=True, tags=["风景", "旅行", "建筑"])
    _photo(session, owner, when=datetime(2026, 9, 1, 12, 0), city="北京市", lat=39.9, lng=116.4,
           in_vault=True, tags=["风景", "旅行", "建筑"])
    _photo(session, owner, when=datetime(2026, 10, 1, 12, 0), file_type=FileType.video,
           description="一段视频")
    _photo(session, owner, when=datetime(2026, 11, 1, 12, 0), image_type=ImageType.SCREENSHOT,
           description="聊天截图", tags=["截图", "文字"])
    _photo(session, stranger, when=datetime(2026, 6, 1, 12, 0), city="广州市", lat=23.1, lng=113.3,
           tags=["风景", "旅行", "建筑"])

    story = _story(session, owner)
    assert story is not None
    assert annual_story.available_years(session, owner.id) == [2026, 2025]

    assert story["totals"]["photos"] == 3
    assert story["totals"]["videos"] == 1
    assert story["totals"]["totalPhotosAll"] == 4  # 2025 + three visible 2026 photos
    assert story["totals"]["cities"] == 2
    assert story["totals"]["unlocated"] == 1
    # Ticket-less distance is estimated from city coordinates (Xi'an -> Chengdu).
    assert story["totals"]["distanceKm"] > 500

    assert story["meta"]["year"] == 2026
    assert story["overview"]["collage"][0]["src"].startswith(f"/api/medias/{owner.id}/")
    assert "thumbnail" in story["photos"]["feature"]["src"]
    assert len(story["months"]) == 12
    assert sum(m["count"] for m in story["months"]) == 3
    assert story["rhythm"]["peakCount"] == 1
    assert len(story["palette"]["colors"]) == 5
    assert sum(c["pct"] for c in story["palette"]["colors"]) == 100
    # Hidden / vault / video / stranger photos never leak into wall or cities.
    wall_ids = [item["src"] for item in story["wall"]["items"]]
    assert all(str(owner.id) in src for src in wall_ids)
    assert all(not str(stranger.id) in src for src in wall_ids)
    city_names = {c["name"] for c in story["cities"]["list"]}
    assert city_names == {"西安", "成都"}
    assert all(item["width"] >= 600 for item in story["wall"]["items"])
    assert story["persona"]["flatName"]
    assert story["outro"]["shareText"].startswith("我的 TrailSnap 2026 年度报告")


def test_photo_copy_prefers_narrative_over_description(session):
    user = _user(session)
    for day in range(1, 7):
        _photo(
            session,
            user,
            when=datetime(2026, 3, day, 12, 0),
            city="厦门市",
            description="照片展示了海边的日落和两个背影。",
            narrative="海风把头发吹乱了，我们笑得很开心。",
            tags=["旅行"],
        )

    story = _story(session, user)
    feature = story["photos"]["feature"]
    assert feature["title"] == "海风把头发吹乱了"
    assert feature["desc"] == "海风把头发吹乱了，我们笑得很开心"
    assert feature["note"] == "旅行"
    assert "照片展示" not in feature["desc"]
    for item in story["photos"]["gallery"]:
        assert item["title"] == "海风把头发吹乱了"
        assert item["desc"] == "海风把头发吹乱了，我们笑得很开心"
    assert story["hero"]["cover"]["caption"]
    assert story["hero"]["cover"]["caption"] == "海风把头发吹乱了"


def test_wall_dedupes_similar_burst_photos(session):
    user = _user(session)
    same_day = datetime(2026, 5, 10, 14, 0, 0)
    tags = ["风景", "旅行", "建筑"]
    _photo(session, user, when=same_day, city="杭州市", lat=30.2, lng=120.1,
           description="西湖边的石桥和远山，云很低", tags=tags)
    _photo(session, user, when=same_day.replace(second=40), city="杭州市", lat=30.2, lng=120.1,
           description="西湖边的石桥和远山，云很低", tags=tags)
    _photo(session, user, when=datetime(2026, 5, 11, 17, 30), city="杭州市", lat=30.2, lng=120.1,
           description="日落时的湖面，船缓缓经过", quality=82, memory=66, tags=["风景", "旅行", "自然"])

    story = _story(session, user)
    wall = story["wall"]
    assert wall["count"] == 2
    assert "最想给你看的" in wall["sub"]


def test_available_years_ignores_corrupt_future_years(session):
    user = _user(session)
    _photo(session, user, when=datetime(2025, 5, 1, 10, 0), description="去年")
    _photo(session, user, when=datetime(2026, 4, 12, 18, 30), description="今年")
    _photo(session, user, when=datetime(2555, 11, 7, 12, 31), description="异常拍摄时间")

    assert annual_story.available_years(session, user.id) == [2026, 2025]


def test_load_photos_chunks_tag_lookup_for_sqlite_variable_limit(session, monkeypatch):
    user = _user(session)
    for day in range(1, 6):
        _photo(
            session,
            user,
            when=datetime(2026, 3, day, 12, 0),
            description=f"第 {day} 天的旅行",
            tags=["旅行", f"标签{day}"],
        )
    # Force several batches even on SQLite builds with a high variable limit.
    monkeypatch.setattr(annual_story, "TAG_QUERY_CHUNK_SIZE", 2)
    session.commit()

    photos, _videos = annual_story._load_photos(session, user.id, 2026)
    assert len(photos) == 5
    for index, photo in enumerate(sorted(photos, key=lambda p: p["day"]), start=1):
        assert "旅行" in photo["tags"]
        assert f"标签{index}" in photo["tags"]


def test_city_map_layout_spreads_dense_cluster_without_stacking(session):
    user = _user(session)
    nearby = [
        ("上海市", 31.23, 121.47),
        ("杭州市", 30.27, 120.15),
        ("嘉兴市", 30.75, 120.76),
        ("宁波市", 29.87, 121.55),
        ("舟山市", 30.00, 122.20),
        ("金华市", 29.08, 119.65),
        ("衢州市", 28.97, 118.87),
        ("苏州市", 31.30, 120.58),
    ]
    for day, (city, lat, lng) in enumerate(nearby, start=1):
        _photo(session, user, when=datetime(2026, 6, day, 12, 0), city=city, lat=lat, lng=lng)
    _photo(session, user, when=datetime(2026, 6, 20, 12, 0), city="阿拉善盟", lat=38.85, lng=105.73)

    story = _story(session, user)
    cities = story["cities"]["list"]
    coords = [(c["x"], c["y"]) for c in cities]
    assert len(coords) == 9
    assert len({x for x, _ in coords}) >= 6
    assert all(90 <= x <= 930 and 90 <= y <= 530 for x, y in coords)
    min_gap = min(
        ((coords[i][0] - coords[j][0]) ** 2 + (coords[i][1] - coords[j][1]) ** 2) ** 0.5
        for i in range(len(coords))
        for j in range(i + 1, len(coords))
    )
    assert min_gap >= 60
    assert {c["pos"] for c in cities} <= {"top", "bottom", "left", "right"}
    assert sorted(story["cities"]["route"]) == sorted(c["id"] for c in cities)


def test_small_library_still_builds_complete_story(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 1, 3, 8, 0), description="窗外的第一场雪", tags=["日常"],
           colors=[{"hex": "#8FA9BA", "ratio": 0.9}])

    story = _story(session, user)
    assert story is not None
    assert story["totals"]["photos"] == 1
    assert story["totals"]["cities"] == 0
    assert story["totals"]["distanceKm"] == 0
    assert story["hero"]["cover"]["src"]
    assert len(story["hero"]["cover"]["caption"]) > 0
    assert story["wall"]["count"] == 1
    assert story["photos"]["selectedCount"] == 1
    assert story["cities"]["list"][0]["name"] == "未标注"


def test_ticket_distance_and_api_response_helpers(session, monkeypatch, tmp_path):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 3, 1, 9, 0), city="郑州市", lat=34.75, lng=113.62,
           tags=["旅行"], colors=[{"hex": "#F2643D", "ratio": 1}])
    session.add(TrainTicket(
        id=str(uuid4()), train_code="G1", departure_station="郑州东", arrival_station="北京西",
        date_time=datetime(2026, 3, 1, 10, 0), carriage="1", seat_num="1A", price=300,
        seat_type="二等座", name="Owner", total_mileage=693.5, owner_id=user.id,
    ))
    session.commit()

    story = annual_story.build_annual_story(session, user.id, 2026)
    assert story["totals"]["tickets"] == 1
    assert story["totals"]["distanceKm"] == 694

    # API wrapper returns the unified BaseResponse shape.
    monkeypatch.setenv("TS_DB_URL", f"sqlite:///{(tmp_path / 'api.sqlite').as_posix()}")
    from app.api.annual_report import get_annual_story, get_annual_story_years

    years_resp = get_annual_story_years(db=session, current_user=user)
    assert years_resp.code == 0
    assert years_resp.data.years == [2026]

    story_resp = get_annual_story(year=None, db=session, current_user=user)
    assert story_resp.code == 0
    from app.schemas.annual_story import AnnualStoryData

    validated = AnnualStoryData.model_validate(story_resp.data)
    assert validated.meta.year == 2026

    missing_resp = get_annual_story(year=2024, db=session, current_user=user)
    assert missing_resp.code == 404
    assert missing_resp.data is None