"""Unit tests for the in-app annual album report story builder."""

from datetime import datetime, timedelta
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
    assert {c["hex"] for c in story["palette"]["colors"]} == {"#4D6854", "#EADCC5"}
    assert sum(c["pct"] for c in story["palette"]["colors"]) == 100
    # Hidden / vault / video / stranger photos never leak into wall or cities.
    wall_ids = [item["src"] for item in story["wall"]["items"]]
    assert all(str(owner.id) in src for src in wall_ids)
    assert all(not str(stranger.id) in src for src in wall_ids)
    city_names = {c["name"] for c in story["cities"]["list"]}
    assert city_names == {"西安", "成都"}
    assert all(item["width"] >= 600 for item in story["wall"]["items"])
    assert story["persona"]["flatName"]
    assert story["outro"]["shareText"] == "我的 2026，有 3 天留在了照片里。"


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


def test_city_map_keeps_geographic_positions_and_first_photo_order(session):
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
    points = {c["name"]: c for c in cities}
    assert points["嘉兴"]["x"] < points["上海"]["x"] < points["宁波"]["x"]
    assert points["上海"]["y"] < points["嘉兴"]["y"] < points["杭州"]["y"]
    assert story["cities"]["route"] == [city[:-1] for city, _, _ in nearby] + ["阿拉善盟"]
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


def test_game_screenshots_and_illustrations_stay_out_of_highlights(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 2, 4, 21, 0),
           description="游戏胜利界面显示角色MVP", tags=["游戏", "截图"], quality=95, memory=90)
    _photo(session, user, when=datetime(2026, 2, 5, 21, 0),
           description="一张动漫风格的女性角色照片", tags=["动漫"], quality=95, memory=90)
    _photo(session, user, when=datetime(2026, 5, 31, 9, 0), city="西安市", lat=34.26, lng=108.94,
           description="湖面上的天鹅振翅而起", narrative="天鹅振翅，水花四溅", tags=["动物", "自然"])
    story = _story(session, user)
    labels = [w["label"] for w in story["wall"]["items"]]
    assert all("游戏" not in l and "动漫" not in l for l in labels)
    assert "游戏" not in story["photos"]["feature"]["title"]
    assert all("游戏" not in c["title"] for c in story["photos"]["candidates"])


def test_title_skips_narrative_lead_in_clauses(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 6, 1, 0, 3),
           description="照片展示了雪山与云海", narrative="看完会让人向往这份宁静与美好，雪山在云里若隐若现",
           tags=["风景", "雪山"])
    story = _story(session, user)
    title = story["photos"]["feature"]["title"]
    assert not title.startswith(("看完", "看着", "看到", "照片展示"))
    assert title == "雪山在云里若隐若现"


def test_tickets_dedup_companions_and_distance_source(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 3, 1, 9, 0), city="郑州市", lat=34.75, lng=113.62, tags=["旅行"])
    for name in ("Owner", "Friend"):
        session.add(TrainTicket(
            id=str(uuid4()), train_code="G1", departure_station="郑州东", arrival_station="北京西",
            date_time=datetime(2026, 3, 1, 10, 0), carriage="1", seat_num="1A", price=300,
            seat_type="二等座", name=name, total_mileage=693.5, owner_id=user.id,
        ))
    session.commit()
    story = annual_story.build_annual_story(session, user.id, 2026)
    assert story["totals"]["tickets"] == 1
    assert story["totals"]["distanceKm"] == 694
    assert story["totals"]["distanceSource"] == "tickets"
    assert story["cities"]["tickets"][0]["from"] == "郑州东"


def test_burst_day_copy_stays_user_facing(session, monkeypatch):
    monkeypatch.setattr(annual_story, "BURST_DAY_THRESHOLD", 5)
    user = _user(session)
    for i in range(6):
        _photo(session, user, when=datetime(2026, 5, 10, 12, 0, i), description=f"批量导入 {i}", tags=["日常"])
    story = _story(session, user)
    busiest = story["rhythm"]["insights"][1]
    assert busiest["title"] == "这一天占全年照片的 100%"
    assert "批量导入" not in busiest["desc"]
    assert len(story["calendar"]["frames"]) == 1


def test_palette_neutral_does_not_force_warm_claim(session):
    user = _user(session)
    # Warm and cool are within 2pt; cream / midnight are neutrals and must not vote.
    for day in range(1, 5):
        _photo(session, user, when=datetime(2026, 4, day, 12, 0),
               colors=[{"hex": "#F2643D", "ratio": 0.30}, {"hex": "#8FA9BA", "ratio": 0.28},
                       {"hex": "#EADCC5", "ratio": 0.25}, {"hex": "#1D2328", "ratio": 0.17}], tags=["日常"])
    story = _story(session, user)
    assert "冷暖均衡" in story["palette"]["headlineHtml"]
    assert story["palette"]["tempChip"]["label"] == "冷暖均衡"


def test_passing_city_does_not_anchor_narrative(session):
    user = _user(session)
    for day in range(1, 7):
        _photo(session, user, when=datetime(2026, 6, day, 12, 0), city="西安市", lat=34.26, lng=108.94, tags=["旅行"])
    _photo(session, user, when=datetime(2026, 7, 1, 12, 0), city="阿拉善盟", lat=38.85, lng=105.73, tags=["旅行"])
    story = _story(session, user)
    cities = {c["name"]: c for c in story["cities"]["list"]}
    assert cities["阿拉善盟"]["passing"] is True
    assert "路过" not in cities["阿拉善盟"]["note"]
    assert "留下了" in cities["阿拉善盟"]["note"]
    assert cities["西安"]["firstDate"] == "06.01"
    extremes = {e["label"]: e["city"] for e in story["cities"]["extremes"]}
    assert extremes["最西 / WEST"] == "西安"
    assert "阿拉善盟" not in story["cities"]["intro"]


def test_candidates_and_cache_and_compare(session):
    user = _user(session)
    for day in range(1, 9):
        _photo(session, user, when=datetime(2026, 3, day, 12, 0), city="厦门市", lat=24.48, lng=118.09,
               description=f"海边的第 {day} 天", tags=["旅行", "自然"])
    for day in range(1, 4):
        _photo(session, user, when=datetime(2025, 3, day, 12, 0), city="北京市", lat=39.9, lng=116.4,
               description=f"去年的第 {day} 天", tags=["旅行"])
    session.commit()
    story = annual_story.build_annual_story(session, user.id, 2026)
    assert len(story["photos"]["candidates"]) >= 5
    assert story["photos"]["feature"]["id"]

    cached = annual_story.build_annual_story_cached(session, user.id, 2026)
    assert cached is story or cached["meta"]["year"] == 2026
    again = annual_story.build_annual_story_cached(session, user.id, 2026)
    assert again is cached  # served from cache, not rebuilt

    compare = annual_story.build_year_compare(session, user.id, 2026)
    assert compare["previousYear"] == 2025
    assert compare["current"]["photos"] == 8
    assert compare["current"]["activeDays"] == 8
    assert compare["previous"]["photos"] == 3
    assert compare["previous"]["activeDays"] == 3
    assert "厦门" in compare["newCities"]
    assert "北京" in compare["goneCities"]


def test_candidates_mix_burst_days_and_subjects(session):
    """A high-score zoo burst must not swallow the whole candidate sheet."""
    user = _user(session)
    # One weekend: a pile of highly-scored bird shots, all the same afternoon.
    for i in range(12):
        _photo(session, user, when=datetime(2026, 5, 31, 10, i),
               description=f"一只鸟展翅飞翔 {i}", tags=["鸟", "鸟类", "自然"], quality=98, memory=95)
    # Rest of the year: quieter, lower-scored scenes/people/food.
    _photo(session, user, when=datetime(2026, 1, 12, 9, 0), description="海边的日落", tags=["风景", "自然"], quality=80, memory=70)
    _photo(session, user, when=datetime(2026, 3, 8, 12, 0), description="餐桌上的火锅", tags=["美食", "食物"], quality=80, memory=70)
    _photo(session, user, when=datetime(2026, 7, 20, 15, 0), description="朋友在草地上合影", tags=["人物", "朋友"], quality=80, memory=70)
    _photo(session, user, when=datetime(2026, 10, 2, 18, 0), description="满月挂在山顶", tags=["月亮", "夜景"], quality=80, memory=70)
    story = _story(session, user)
    candidates = story["photos"]["candidates"]
    assert len(candidates) >= 5

    def candidate_subject(c):
        text = f"{c['title']}/{c['desc']}/{c['note']}"
        for key, pattern in annual_story.HIGHLIGHT_SUBJECT_RULES:
            if pattern.search(text):
                return key
        return "other"

    subjects = [candidate_subject(c) for c in candidates]
    assert subjects.count("bird") <= 2
    assert {"scene", "food", "people", "moon"} <= set(subjects)
    dates = {c["dateDot"] for c in candidates}
    assert len(dates) >= 5


def test_highlights_skip_visual_twins_across_dates(session, monkeypatch):
    user = _user(session)
    twin_a = _photo(session, user, when=datetime(2026, 5, 31, 21, 0),
                    description="一只鸟叼着树枝飞过蓝天", tags=["鸟", "自然"], quality=98, memory=95)
    twin_b = _photo(session, user, when=datetime(2026, 6, 4, 16, 0),
                    description="一只鸟叼着树枝飞过蓝天", tags=["鸟", "自然"], quality=98, memory=95)
    other = _photo(session, user, when=datetime(2026, 6, 1, 8, 0),
                   description="雪山和云海", tags=["风景", "山"], quality=96, memory=90)
    same_bits = {"bits": 0b1010, "rgb": [10] * 27}
    flipped_bits = {"bits": 0b1010 ^ ((1 << 30) - 1), "rgb": [200] * 27}
    fingerprint = {
        str(twin_a.id): same_bits,
        str(twin_b.id): same_bits,
        str(other.id): flipped_bits,
    }
    monkeypatch.setattr(
        annual_story._WallFingerprint, "get",
        lambda self, photo: fingerprint.get(str(photo["id"])),
    )
    story = _story(session, user)
    candidate_ids = {c["id"] for c in story["photos"]["candidates"]}
    assert len(candidate_ids & {str(twin_a.id), str(twin_b.id)}) == 1
    assert str(other.id) in candidate_ids


def test_memory_pairs_bookends_and_swatch_samples_are_visible_photos(session):
    user = _user(session)
    other = _user(session, "other")
    first = _photo(session, user, when=datetime(2026, 1, 2), colors=[{"hex": "#8FA9BA", "ratio": 1}])
    last = _photo(session, user, when=datetime(2026, 3, 3))
    old = _photo(session, user, when=datetime(2024, 1, 2))
    _photo(session, user, when=datetime(2024, 1, 2), description="身份证正面", quality=99)
    _photo(session, user, when=datetime(2024, 1, 3), tags=["聊天记录"], quality=99)
    for owner, options in [(other, {}), (user, {"in_vault": True}), (user, {"is_hidden": True}),
                           (user, {"image_type": ImageType.SCREENSHOT}), (user, {"file_type": FileType.video})]:
        _photo(session, owner, when=datetime(2024, 3, 3), quality=99, **options)
    story = _story(session, user)
    assert str(first.id) in story["months"][0]["cover"]["src"]
    assert story["months"][1]["cover"] is None
    examples = [p for c in story["palette"]["colors"] for p in c["examples"]]
    assert len(examples) == 1 and str(first.id) in examples[0]["src"]
    start, finish = story["outro"]["bookends"]
    assert str(first.id) in start["src"] and str(last.id) in finish["src"]
    pairs = annual_story.build_year_compare(session, user.id, 2026)["pairs"]
    assert len(pairs) == 1
    assert [asset["dateDot"] for asset in pairs[0]] == ["2024.01.02", "2026.01.02"]
    assert str(old.id) in pairs[0][0]["src"]
    timeline = annual_story.build_timeline(session, user.id)
    assert [len(y["topPhotos"]) for y in timeline["years"]] == [1, 2]


def test_pair_without_matching_day_keeps_actual_dates(session):
    user = _user(session)
    _photo(session, user, when=datetime(2024, 2, 29))
    _photo(session, user, when=datetime(2025, 3, 1))
    session.commit()
    story = annual_story.build_annual_story(session, user.id, 2024)
    assert story["palette"]["colors"] == []
    assert "年度色" not in story["outro"]["shareText"]
    assert not annual_story.build_year_compare(session, user.id, 2024)["pairs"]
    pair, = annual_story.build_year_compare(session, user.id, 2025)["pairs"]
    assert [p["dateShort"] for p in pair] == ["02.29", "03.01"]


def test_timeline_spreads_photos_across_months_and_subjects(session):
    user = _user(session)
    for i in range(1, 8):
        _photo(session, user, when=datetime(2026, 1, i), description="一只猫", quality=95)
    view = _photo(session, user, when=datetime(2026, 5, 2), description="山间日落")
    dinner = _photo(session, user, when=datetime(2026, 6, 3), description="火锅")
    session.commit()
    first_three = annual_story.build_timeline(session, user.id)["years"][0]["topPhotos"][:3]
    assert str(view.id) in first_three[1]["src"]
    assert str(dinner.id) in first_three[2]["src"]


def test_city_print_prefers_scenery_and_route_uses_same_day_time(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 3, 1, 14), city="上海市", lat=31.2, lng=121.5,
           description="一只猫", quality=99)
    river = _photo(session, user, when=datetime(2026, 3, 1, 15), city="上海市", lat=31.2, lng=121.5,
                   description="河边的建筑", quality=70)
    _photo(session, user, when=datetime(2026, 3, 1, 8), city="杭州市", lat=30.3, lng=120.2)
    cities = _story(session, user)["cities"]
    assert cities["route"] == ["杭州", "上海"]
    assert str(river.id) in cities["list"][0]["cover"]["src"]


def test_opening_reel_keeps_quiet_months_and_plays_in_capture_order(session, monkeypatch):
    user = _user(session)
    monkeypatch.setattr(annual_story, "WALL_POOL", 3)
    for day in range(1, 9):
        _photo(session, user, when=datetime(2026, 5, day), quality=99, description="蓝天下的小鸟")
    _photo(session, user, when=datetime(2026, 1, 5), description="山顶的雪")
    _photo(session, user, when=datetime(2026, 12, 25), description="桌上的生日蛋糕", quality=0, memory=0)
    session.commit()
    for build in (annual_story.build_annual_wall, annual_story.build_annual_story):
        items = build(session, user.id, 2026)["wall"]["items"]
        assert [p["dateDot"] for p in items] == ["2026.01.05", "2026.05.01", "2026.12.25"]


def test_annual_selection_and_visibility_changes(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 1, 1), image_type=ImageType.SCREENSHOT)
    _photo(session, user, when=datetime(2026, 1, 2), description="身份证")
    assert _story(session, user) is None
    photo = _photo(session, user, when=datetime(2026, 1, 5))
    session.flush()
    report = annual_story.build_annual_story_cached(session, user.id, 2026)
    assert report["photos"]["feature"]["id"] == str(photo.id)
    assert report["photos"]["gallery"] == []
    photo.is_hidden = True
    session.flush()
    assert annual_story.build_annual_story_cached(session, user.id, 2026) is None


def test_annual_history_stops_at_selected_year(session):
    user = _user(session)
    for year in (2024, 2025, 2026):
        _photo(session, user, when=datetime(year, 1, 5))
    session.flush()
    history = annual_story.build_timeline(session, user.id, 2025)
    assert history["latestYear"] == 2025
    assert history["totalPhotos"] == 2
    assert history["totalActiveDays"] == 2


def test_self_tag_drives_portraits_and_shared_days(session, monkeypatch):
    from app.db.models.face import Face, FaceIdentity
    user = _user(session)
    me, a, b = [FaceIdentity(owner_id=user.id, identity_name=name, tags=[]) for name in ("小明", "甲", "乙")]
    session.add_all([me, a, b])
    session.flush()
    for month, people in [(1, [me, a]), (2, [me]), (3, [me, a]), (4, [me, b]), (4, [me, b]), (4, [me, b]), (6, [a])]:
        photo = _photo(session, user, when=datetime(2026, month, 1))
        session.add_all([Face(photo_id=photo.id, face_identity_id=i.id) for i in people])
    session.commit()
    def report():
        return annual_story.build_annual_story_cached(session, user.id, 2026)
    assert report()["person"] is None
    settings = annual_story.config_manager.get_user_config(user.id, session)
    monkeypatch.setattr(settings.ai, "face_recognition_min_photos", 5)
    monkeypatch.setattr(annual_story.config_manager, "get_user_config", lambda *_: settings)
    assert report()["companions"] == []
    settings.ai.face_recognition_min_photos = 2
    assert [p["name"] for p in report()["companions"]] == ["小明、甲", "乙、小明"]
    me.tags = ["自己"]
    session.commit()
    data = report()
    assert data["person"]["photoCount"] == 6
    assert [p["name"] for p in data["companions"]] == ["甲", "乙"]
    assert data["companions"][0]["photoCount"] == 2
    assert data["companions"][0]["days"] == 2
    assert data["person"]["gallery"][-1]["dateShort"] == "04.01"
    a.is_hidden = True
    session.commit()
    assert [p["name"] for p in report()["companions"]] == ["乙"]
    assert report()["person"]["photoCount"] == 4


def test_wall_never_fills_from_same_day_and_covers_each_month(session):
    user = _user(session)
    for month in range(1, 13):
        _photo(session, user, when=datetime(2026, month, 4), description=f"{month}月的山")
    for hour in range(15):
        _photo(session, user, when=datetime(2026, 1, 4, hour), quality=99, description=f"猫咪在窗边{hour}")
    session.commit()
    for build in (annual_story.build_annual_wall, annual_story.build_annual_story):
        items = build(session, user.id, 2026)["wall"]["items"]
        assert [item["dateShort"] for item in items] == [f"{month:02d}.04" for month in range(1, 13)]


def test_wall_sparse_album_does_not_pad_with_duplicates(session):
    user = _user(session)
    for day in (1, 2):
        _photo(session, user, when=datetime(2026, 5, day), quality=99,
               description="湖边柳树下停泊着一艘红色的小船")
    _photo(session, user, when=datetime(2026, 5, 1, 22), quality=78, description="聚餐合影")
    session.commit()
    for build in (annual_story.build_annual_wall, annual_story.build_annual_story):
        assert build(session, user.id, 2026)["wall"]["count"] == 1


def test_wall_rejects_visual_twins_across_months(session, monkeypatch):
    user = _user(session)
    for month in (1, 3, 6):
        _photo(session, user, when=datetime(2026, month, 4), description=f"{month}月的风景")
    monkeypatch.setattr(annual_story._WallFingerprint, "get", lambda self, photo: {
        "bits": {1: 0, 3: 7, 6: (1 << 60) - 1}[photo["month"]], "rgb": [50] * 27,
    })
    session.commit()
    for build in (annual_story.build_annual_wall, annual_story.build_annual_story):
        items = build(session, user.id, 2026)["wall"]["items"]
        assert [p["dateShort"] for p in items] == ["01.04", "06.04"]


def test_wall_caps_at_one_hundred_distinct_days(session):
    user = _user(session)
    start = datetime(2026, 1, 1)
    for offset in range(110):
        _photo(session, user, when=start + timedelta(days=offset), description=f"旅行{offset}")
    session.commit()
    for build in (annual_story.build_annual_wall, annual_story.build_annual_story):
        items = build(session, user.id, 2026)["wall"]["items"]
        assert len(items) == len({item["dateDot"] for item in items}) == 100
        assert {item["dateDot"][5:7] for item in items} == {"01", "02", "03", "04"}


def test_annual_groups_match_people_albums_and_ignore_unassigned_faces(session, monkeypatch):
    from app.crud.face import get_group_albums
    from app.db.models.face import Face, FaceIdentity
    user = _user(session)
    settings = annual_story.config_manager.get_user_config(user.id, session)
    monkeypatch.setattr(settings.ai, "face_recognition_min_photos", 2)
    monkeypatch.setattr(annual_story.config_manager, "get_user_config", lambda *_: settings)
    a, b, c, passer = [FaceIdentity(owner_id=user.id, identity_name=name, tags=[]) for name in "甲乙丙丁"]
    session.add_all([a, b, c, passer])
    session.flush()
    for day, people in enumerate([[a, b], [a, b, c], [a, passer], [c, None], [None, None]], 1):
        photo = _photo(session, user, when=datetime(2026, 1, day))
        photo.size = 1024
        session.add_all([Face(photo_id=photo.id, face_identity_id=i.id if i else None) for i in people])
    session.commit()
    albums = get_group_albums(session, min_photos=2, owner_id=user.id)
    groups = annual_story.build_annual_story(session, user.id, 2026)["companions"]
    assert len(groups) == len(albums) == 2
    assert {g["cover"]["dateShort"] for g in groups} == {"01.01", "01.02"}
    assert all(g["photoCount"] == 1 for g in groups)


def test_revisit_requires_nearby_photos_not_recurring_tags(session):
    user = _user(session)
    for y in range(2021, 2026):
        _photo(session, user, when=datetime(y, 2, 1), tags=["人物", "风景"], with_tags=False,
               city="同一城市", lat=31 + y % 10 * .01, lng=121)
    session.commit()
    assert annual_story.build_timeline(session, user.id, 2025)["revisit"] is None


def test_revisit_is_visible_pair_in_selected_year_without_coordinates(session):
    user = _user(session)
    for y in (2019, 2020, 2024, 2026):
        _photo(session, user, when=datetime(y, 1, 1), city="上海市", lat=31 + y % 10 * .00002,
               lng=121, is_hidden=y == 2019)
    session.commit()
    result = annual_story.build_timeline(session, user.id, 2024)["revisit"]
    assert result["city"] == "上海" and result["days"] == 1461
    assert result["withinMeters"] == 10
    assert [frame["dateDot"] for frame in result["frames"]] == ["2020.01.01", "2024.01.01"]
    assert "lat" not in str(result) and "lng" not in str(result)


def test_revisit_ignores_new_year_boundary_and_unknown_coordinates(session):
    user = _user(session)
    for day, lat in [(datetime(2023, 1, 1), 0), (datetime(2025, 12, 31), 45), (datetime(2026, 1, 1), 45)]:
        _photo(session, user, when=day, lat=lat, lng=0)
    session.commit()
    assert not annual_story.build_timeline(session, user.id, 2026)["revisit"]


def test_personal_subject_needs_repeated_days_and_months(session):
    user = _user(session)
    for month in range(1, 6):
        _photo(session, user, when=datetime(2026, month, 1), tags=["球赛", "街舞"] if month == 1 else ["街舞"], with_tags=False)
    for i in range(12):
        _photo(session, user, when=datetime(2026, 6, 1, 10, i), tags=["球赛"], with_tags=False)
    persona = _story(session, user)["persona"]
    assert persona["flatName"] == "街舞"
    assert "5 天" in persona["quote"]
    assert persona["tags"][0] == "#街舞"
    assert not annual_story.build_timeline(session, user.id, 2026)["revisit"]


def test_sparse_library_does_not_invent_topics_or_habits(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 2, 1), description="", tags=["未知"])
    single = _story(session, user)["persona"]
    assert not single["subject"] and not single["tags"]
    assert "02.01" in single["desc"]
    for y in (2023, 2024, 2025, 2026):
        _photo(session, user, when=datetime(y, 8, 1), description="相似的景色")
    assert _story(session, user)["persona"]["flatName"] == "2 天的记录"
    assert not annual_story.build_timeline(session, user.id, 2026)["revisit"]


def test_topic_labels_and_city_selection():
    assert annual_story._subjects(["#木工", "木工", "  Film ", "film", "123", "<b>", "其他"]) == ["木工", "Film"]
    assert not annual_story._is_memory_frame({"description": "会议投影幕"})
    assert annual_story._city_priority({"description": "河畔街景"}) > annual_story._city_priority({"description": "酒店房间"})


def test_annual_colors_preserve_album_hues_and_weight_photos_equally(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 2, 1), colors=[{"hex": "#FD86B8", "ratio": 100}])
    _photo(session, user, when=datetime(2026, 4, 1), colors=[
        {"hex": "#9030F0", "ratio": 0.3}, {"hex": "#9030F0", "ratio": 0.7},
    ])
    palette = _story(session, user)["palette"]["colors"]
    assert {c["hex"]: c["pct"] for c in palette} == {"#FD86B8": 50, "#9030F0": 50}
    assert {c["name"] for c in palette} == {"粉", "紫"}
    assert all(len(c["examples"]) == 1 for c in palette)


def test_annual_swatch_limit_monochrome_and_missing_weights(session):
    user = _user(session)
    _photo(session, user, when=datetime(2026, 1, 1), colors=[{"hex": "#202020"}])
    dark, = _story(session, user)["palette"]["colors"]
    assert (dark["pct"], dark["fg"]) == (100, "#FFFFFF")
    for i, color in enumerate(("#FFFF00", "#00FF00", "#00FFFF", "#0000FF", "#FF0000", "#FFFFFF")):
        _photo(session, user, when=datetime(2026, 2, i + 1), colors=[{"hex": color}])
    colors = _story(session, user)["palette"]["colors"]
    assert len(colors) == 5 and sum(c["pct"] for c in colors) == 100


def test_annual_pacific_cities_use_short_longitude_span_on_posters(session):
    user = _user(session)
    for i, lng in enumerate([170, 179, -175]):
        _photo(session, user, when=datetime(2026, 2, i + 1), city=f"Port {i}", lat=-16, lng=lng)
    cities = _story(session, user)["cities"]["list"]
    points = {c["name"]: c["x"] for c in cities}
    assert points["Port 0"] < points["Port 1"] < points["Port 2"]
