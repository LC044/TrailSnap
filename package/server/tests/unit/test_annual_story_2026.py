"""Unit tests for the 2026 Immersive Annual Photo Report service and endpoints."""

from datetime import date, datetime
from decimal import Decimal
import json
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import annual_report as report_api
from app.db.base import Base
from app.db.models.chapter import LifeChapter
from app.db.models.daily_frame import DailyFrame
from app.db.models.face import Face, FaceIdentity
from app.db.models.image_description import ImageDescription
from app.db.models.image_vector import ImageVector
from app.db.models.memory import Memory, MemoryPhoto, MemoryStatus
from app.db.models.moment_day_caption import MomentDayCaption
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_color import PhotoColor
from app.db.models.photo_declutter_record import PhotoDeclutterRecord
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.scene import Scene
from app.db.models.storage_root import StorageRoot
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.models.task import Task
from app.db.models.trip import FlightTicket, TrainTicket
from app.db.models.user import User
from app.service.annual_story import (
    _normalize_station_city,
    build_annual_story_report,
    classify_color_family,
    clean_narrative,
    get_available_report_years,
    haversine_km,
)

pytestmark = [pytest.mark.smoke]


@pytest.fixture()
def sqlite_db():
    engine = create_engine("sqlite:///:memory:")
    tables = [
        User.__table__,
        PrivacyVault.__table__,
        StorageRoot.__table__,
        Scene.__table__,
        Task.__table__,
        Photo.__table__,
        PhotoMetadata.__table__,
        PhotoColor.__table__,
        ImageDescription.__table__,
        ImageVector.__table__,
        PhotoDeclutterRecord.__table__,
        PhotoTag.__table__,
        PhotoTagRelation.__table__,
        FaceIdentity.__table__,
        Face.__table__,
        TrainTicket.__table__,
        FlightTicket.__table__,
        Memory.__table__,
        MemoryPhoto.__table__,
        LifeChapter.__table__,
        DailyFrame.__table__,
        MomentDayCaption.__table__,
    ]
    Base.metadata.create_all(engine, tables=tables)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_pure_story_helpers():
    assert clean_narrative("看完画面后，心里多出来的一句话是：“晚风吹过海面”") == "晚风吹过海面"
    assert clean_narrative("太短") is None
    assert _normalize_station_city("上海虹桥站") == "上海"
    assert _normalize_station_city("西安咸阳国际机场") == "西安咸阳"

    fam = classify_color_family("#3B82F6")
    assert fam is not None
    assert fam[0] == "azure"

    warm = classify_color_family("#E08A44")
    assert warm is not None
    assert warm[0] == "amber"

    dist = haversine_km(31.2304, 121.4737, 34.3416, 108.9398)  # Shanghai -> Xi'an
    assert 1150 <= dist <= 1300


def test_annual_story_full_pipeline_and_privacy_isolation(sqlite_db):
    user = User(id=uuid4(), username="trailsnap", email="ts@example.com", nickname="司小远", hashed_password="x")
    sqlite_db.add(user)
    sqlite_db.flush()

    # 1. Dawn photo in Shanghai (Jan 10, 06:15)
    p1 = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="dawn.jpg",
        file_path="/tmp/dawn.jpg",
        photo_time=datetime(2026, 1, 10, 6, 15, 0),
        upload_time=datetime(2026, 1, 10, 8, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=4_000_000,
        width=4000,
        height=3000,
    )
    # 2. Consecutive day Live Photo in Shanghai (Jan 11, 17:30 Golden Hour)
    p2 = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="golden.jpg",
        file_path="/tmp/golden.jpg",
        photo_time=datetime(2026, 1, 11, 17, 30, 0),
        upload_time=datetime(2026, 1, 11, 18, 0, 0),
        file_type=FileType.live_photo,
        image_type=ImageType.CAMERA,
        size=5_000_000,
        width=4000,
        height=3000,
    )
    # 3. Midnight photo in Xi'an after a shutter gap (May 20, 01:20)
    p3 = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="midnight.jpg",
        file_path="/tmp/midnight.jpg",
        photo_time=datetime(2026, 5, 20, 1, 20, 0),
        upload_time=datetime(2026, 5, 20, 2, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=3_500_000,
        width=3000,
        height=4000,
    )
    # 4. Screenshot (counted in screenshots, excluded from camera showcase)
    p_shot = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="shot.png",
        file_path="/tmp/shot.png",
        photo_time=datetime(2026, 6, 1, 12, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.SCREENSHOT,
        size=500_000,
    )
    # 5. Hidden photo (MUST be completely excluded!)
    p_hidden = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="secret.jpg",
        file_path="/tmp/secret.jpg",
        photo_time=datetime(2026, 8, 8, 12, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        is_hidden=True,
        size=9_000_000,
    )
    sqlite_db.add_all([p1, p2, p3, p_shot, p_hidden])
    sqlite_db.flush()

    # Metadata (Shanghai + Xi'an + hidden Lhasa that must NOT appear!)
    sqlite_db.add_all([
        PhotoMetadata(
            photo_id=p1.id,
            province="上海市",
            city="上海市",
            district="徐汇区",
            latitude=Decimal("31.2304"),
            longitude=Decimal("121.4737"),
            make="vivo",
            model="vivo X100",
            shooting_params={"focal_length_35mm": "23"},
        ),
        PhotoMetadata(
            photo_id=p2.id,
            province="上海市",
            city="上海市",
            district="黄浦区",
            latitude=Decimal("31.2400"),
            longitude=Decimal("121.4900"),
            make="Apple",
            model="iPhone 16 Pro",
            shooting_params={"focal_length_35mm": "48"},
        ),
        PhotoMetadata(
            photo_id=p3.id,
            province="陕西省",
            city="西安市",
            district="雁塔区",
            latitude=Decimal("34.3416"),
            longitude=Decimal("108.9398"),
            make="vivo",
            model="vivo X100",
            shooting_params={"focal_length_35mm": "85"},
        ),
        PhotoMetadata(
            photo_id=p_hidden.id,
            province="西藏自治区",
            city="拉萨市",
            latitude=Decimal("29.6500"),
            longitude=Decimal("91.1000"),
        ),
    ])

    # Colors & AI Descriptions
    sqlite_db.add_all([
        PhotoColor(
            photo_id=p1.id,
            dominant_colors=[{"hex": "#4A88C7", "ratio": 0.6}],
            brightness=0.62,
            saturation=0.45,
            emotion_hint="cool",
        ),
        PhotoColor(
            photo_id=p2.id,
            dominant_colors=[{"hex": "#E08D45", "ratio": 0.7}],
            brightness=0.68,
            saturation=0.52,
            emotion_hint="warm",
        ),
        ImageDescription(
            photo_id=p2.id,
            memory_score=96.0,
            quality_score=94.0,
            narrative="黄昏把江面染成碎金，连风都慢了半拍。",
        ),
    ])

    # Tags (including Moon & Cat)
    t_moon = PhotoTag(id=uuid4(), tag_name="月亮", owner_id=user.id)
    t_cat = PhotoTag(id=uuid4(), tag_name="猫", owner_id=user.id)
    sqlite_db.add_all([t_moon, t_cat])
    sqlite_db.flush()
    sqlite_db.add_all([
        PhotoTagRelation(photo_id=p3.id, tag_id=t_moon.id),
        PhotoTagRelation(photo_id=p1.id, tag_id=t_cat.id),
        PhotoTagRelation(photo_id=p2.id, tag_id=t_cat.id),
    ])

    # Named companions (two clusters named "涵涵" should merge; "未命名" ignored)
    fi_a = FaceIdentity(id=uuid4(), owner_id=user.id, identity_name="涵涵")
    fi_b = FaceIdentity(id=uuid4(), owner_id=user.id, identity_name="涵涵")
    fi_unnamed = FaceIdentity(id=uuid4(), owner_id=user.id, identity_name="未命名")
    sqlite_db.add_all([fi_a, fi_b, fi_unnamed])
    sqlite_db.flush()
    sqlite_db.add_all([
        Face(photo_id=p1.id, face_identity_id=fi_a.id, face_rect=[0.2, 0.2, 0.5, 0.5]),
        Face(photo_id=p3.id, face_identity_id=fi_b.id, face_rect=[0.3, 0.2, 0.6, 0.6]),
        Face(photo_id=p2.id, face_identity_id=fi_unnamed.id, face_rect=[0.1, 0.1, 0.3, 0.3]),
    ])

    # Train + Flight Tickets
    sqlite_db.add(
        TrainTicket(
            id=str(uuid4()),
            owner_id=user.id,
            train_code="G1920",
            departure_station="上海虹桥",
            arrival_station="西安北",
            date_time=datetime(2026, 5, 19, 8, 30),
            carriage="05",
            seat_num="12F",
            price=Decimal("669.50"),
            seat_type="二等座",
            name="司小远",
            total_mileage=Decimal("1509.0"),
            total_running_time=360,
        )
    )
    sqlite_db.add(
        FlightTicket(
            id=str(uuid4()),
            owner_id=user.id,
            flight_code="MU2152",
            departure_city="西安",
            arrival_city="上海",
            date_time=datetime(2026, 5, 24, 19, 0),
            price=Decimal("780.00"),
            name="司小远",
            total_mileage=Decimal("1350.0"),
            total_running_time=145,
        )
    )

    # Memory, Chapter, DailyFrame, MomentDayCaption
    mem = Memory(
        id=uuid4(),
        owner_id=user.id,
        status=MemoryStatus.CONFIRMED,
        title="五月长安行",
        start_time=datetime(2026, 5, 19, 8, 0),
        end_time=datetime(2026, 5, 24, 21, 0),
        cover_photo_id=p3.id,
    )
    sqlite_db.add(mem)
    sqlite_db.flush()
    sqlite_db.add(MemoryPhoto(memory_id=mem.id, photo_id=p3.id))
    sqlite_db.add(
        LifeChapter(
            id=uuid4(),
            owner_id=user.id,
            status="confirmed",
            title="黄金年代",
            start_date=date(2025, 9, 1),
            end_date=date(2026, 12, 31),
        )
    )
    sqlite_db.add(DailyFrame(id=uuid4(), owner_id=user.id, day=date(2026, 1, 11), photo_id=p2.id))
    sqlite_db.add(MomentDayCaption(user_id=user.id, day=date(2026, 1, 11), caption="江边落日很美", photo_count=3))
    sqlite_db.commit()

    # Verify API wrapper returns BaseResponse(code=0)
    years_resp = report_api.get_annual_report_years(db=sqlite_db, current_user=user)
    assert years_resp.code == 0
    assert years_resp.data is not None
    assert years_resp.data.defaultYear == 2026
    assert any(y.year == 2026 and y.photoCount == 4 for y in years_resp.data.years)

    story_resp = report_api.get_annual_story_report(year=2026, db=sqlite_db, current_user=user)
    assert story_resp.code == 0
    report = story_resp.data
    assert report is not None
    assert report.year == 2026
    assert report.hasAnyPhotos is True
    assert report.user.nickname == "司小远"

    # Privacy isolation: p_hidden (Lhasa) must NEVER appear
    assert report.overview.totalAssets == 4
    assert report.overview.cameraPhotos == 2
    assert report.overview.livePhotos == 1
    assert report.overview.screenshots == 1
    assert report.footprints.cityCount == 2
    assert all(c.city != "拉萨市" for c in report.footprints.topCities)
    assert report.footprints.homeCity == "上海市"
    assert report.footprints.farthestCity == "西安市"
    assert report.footprints.farthestDistanceKm > 1100

    # Rhythm & Circadian
    assert report.rhythm.longestStreakDays == 2
    assert report.circadian.earliestDawnPhoto is not None
    assert report.circadian.latestNightPhoto is not None
    assert report.circadian.goldenHourCount == 1

    # Spectrum, Subjects, Journey, Companions, Craft
    assert len(report.spectrum.palette) >= 2
    assert report.subjects.moonCount == 1
    assert report.subjects.petCount == 2
    assert report.journey.hasTickets is True
    assert report.journey.trainCount == 1
    assert report.journey.flightCount == 1
    assert report.journey.totalMileageKm == 2859
    assert len(report.companions.topCompanions) == 1
    assert report.companions.topCompanions[0].name == "涵涵"
    assert report.companions.topCompanions[0].photoCount == 2
    assert set(report.companions.topCompanions[0].citiesTogether) == {"上海市", "西安市"}
    assert report.highlights.memoriesCount == 1
    assert report.highlights.dailyFramesCount == 1
    assert report.craft.quoteOfTheYear == "黄昏把江面染成碎金，连风都慢了半拍。"


def test_empty_year_graceful_fallback(sqlite_db):
    user = User(id=uuid4(), username="newbie", email="n@example.com", hashed_password="x")
    sqlite_db.add(user)
    sqlite_db.commit()

    years = get_available_report_years(sqlite_db, user)
    assert years.defaultYear == 2026

    story = build_annual_story_report(sqlite_db, user, 2026)
    assert story.hasAnyPhotos is False
    assert story.overview.totalAssets == 0
    assert story.persona.title == "等待出发的记录者"


def test_vector_quality_curation_trajectory_and_semantic_search(sqlite_db):
    import numpy as np

    user = User(id=uuid4(), username="curator_u", email="c@example.com", nickname="追光者", hashed_password="x")
    sqlite_db.add(user)
    sqlite_db.flush()

    def _make_basis_vec(axis: int, noise_seed: int = 0) -> list[float]:
        rng = np.random.default_rng(1000 + axis * 17 + noise_seed)
        v = rng.normal(0.0, 0.012, size=512).astype(np.float32)
        v[axis] = 1.0
        v /= float(np.linalg.norm(v))
        return v.tolist()

    # Axis 0: Screenshot/UI clutter vector space
    # Axis 1: Blossom / Spring landscape vector space
    # Axis 2: Snow / Mountain vector space
    p_jan_snow = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="snow_trip.jpg",
        file_path="/tmp/snow_trip.jpg",
        photo_time=datetime(2026, 1, 18, 14, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=4_200_000,
    )
    p_mar_blossom = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="cherry_anshun.jpg",
        file_path="/tmp/cherry_anshun.jpg",
        photo_time=datetime(2026, 3, 12, 16, 30, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=4_800_000,
    )
    # Untagged visual Blossom match in October (should be matched by 512-dim vector similarity!)
    p_oct_garden = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="wuhan_garden.jpg",
        file_path="/tmp/wuhan_garden.jpg",
        photo_time=datetime(2026, 10, 5, 17, 10, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=4_500_000,
    )
    # Clutter 1: Screenshot
    p_screenshot = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="Screenshot_20261101.png",
        file_path="/tmp/Screenshot_20261101.png",
        photo_time=datetime(2026, 11, 1, 9, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.SCREENSHOT,
        size=400_000,
    )
    # Clutter 2: Camera photo of messy computer desk / Win11 monitor (low quality score!)
    p_desk_junk = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="IMG_desk.jpg",
        file_path="/tmp/IMG_desk.jpg",
        photo_time=datetime(2026, 4, 2, 10, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=2_100_000,
    )
    # Clutter 3: Camera photo whose 512-dim vector sits inside screenshot/UI clutter cluster!
    p_untagged_ui_shot = Photo(
        id=uuid4(),
        owner_id=user.id,
        filename="IMG_monitor_ui.jpg",
        file_path="/tmp/IMG_monitor_ui.jpg",
        photo_time=datetime(2026, 11, 12, 11, 0, 0),
        file_type=FileType.image,
        image_type=ImageType.CAMERA,
        size=2_200_000,
    )

    sqlite_db.add_all([
        p_jan_snow,
        p_mar_blossom,
        p_oct_garden,
        p_screenshot,
        p_desk_junk,
        p_untagged_ui_shot,
    ])
    sqlite_db.flush()

    sqlite_db.add_all([
        PhotoMetadata(
            photo_id=p_jan_snow.id,
            province="上海市",
            city="上海市",
            latitude=Decimal("31.2304"),
            longitude=Decimal("121.4737"),
        ),
        PhotoMetadata(
            photo_id=p_mar_blossom.id,
            province="贵州省",
            city="安顺市",
            latitude=Decimal("26.2531"),
            longitude=Decimal("105.9476"),
        ),
        PhotoMetadata(
            photo_id=p_oct_garden.id,
            province="湖北省",
            city="武汉市",
            latitude=Decimal("30.5928"),
            longitude=Decimal("114.3055"),
        ),
        # Junk city misfire that MUST be filtered out so Xianyang does not pollute trajectory!
        PhotoMetadata(
            photo_id=p_desk_junk.id,
            province="陕西省",
            city="咸阳市",
            latitude=Decimal("34.3296"),
            longitude=Decimal("108.7090"),
        ),
    ])

    sqlite_db.add_all([
        ImageDescription(
            photo_id=p_jan_snow.id,
            quality_score=92.0,
            memory_score=89.0,
            tags=["风景", "运动"],
            narrative="雪道尽头是澄澈的冬日晴空。",
        ),
        ImageDescription(
            photo_id=p_mar_blossom.id,
            quality_score=96.0,
            memory_score=94.0,
            tags=["旅行", "风景"],
            description="漫山遍野盛开的春日樱花林。",
            narrative="风吹过平坝，樱花落满肩头。",
        ),
        ImageDescription(
            photo_id=p_oct_garden.id,
            quality_score=91.0,
            memory_score=88.0,
            tags=["自然"],
            narrative="秋日园林里的花影摇曳。",
        ),
        ImageDescription(
            photo_id=p_desk_junk.id,
            quality_score=28.0,
            memory_score=15.0,
            tags=["杂物"],
            description="电脑屏幕上显示着 Win11 的更新提示，键盘与鼠标散落。",
        ),
    ])

    t_snow = PhotoTag(id=uuid4(), tag_name="滑雪", owner_id=user.id)
    t_flower = PhotoTag(id=uuid4(), tag_name="花卉", owner_id=user.id)
    t_scr = PhotoTag(id=uuid4(), tag_name="截图", owner_id=user.id)
    sqlite_db.add_all([t_snow, t_flower, t_scr])
    sqlite_db.flush()
    sqlite_db.add_all([
        PhotoTagRelation(photo_id=p_jan_snow.id, tag_id=t_snow.id),
        PhotoTagRelation(photo_id=p_mar_blossom.id, tag_id=t_flower.id),
        PhotoTagRelation(photo_id=p_screenshot.id, tag_id=t_scr.id),
    ])

    sqlite_db.add_all([
        ImageVector(photo_id=p_jan_snow.id, embedding=_make_basis_vec(2, 1), model_name="chinese-clip-ViT-B-16"),
        ImageVector(photo_id=p_mar_blossom.id, embedding=_make_basis_vec(1, 2), model_name="chinese-clip-ViT-B-16"),
        ImageVector(photo_id=p_oct_garden.id, embedding=_make_basis_vec(1, 3), model_name="chinese-clip-ViT-B-16"),
        ImageVector(photo_id=p_screenshot.id, embedding=_make_basis_vec(0, 4), model_name="chinese-clip-ViT-B-16"),
        ImageVector(photo_id=p_desk_junk.id, embedding=_make_basis_vec(0, 5), model_name="chinese-clip-ViT-B-16"),
        ImageVector(photo_id=p_untagged_ui_shot.id, embedding=_make_basis_vec(0, 6), model_name="chinese-clip-ViT-B-16"),
    ])
    sqlite_db.commit()

    report = build_annual_story_report(sqlite_db, user, 2026)
    tr = report.trajectory

    # 3 high-value photos curated; 3 clutter/screenshot/UI photos filtered out!
    assert tr.totalRawAssets == 6
    assert tr.curatedHighValueCount == 3
    assert tr.filteredScreenshotsAndClutter == 3
    assert len(tr.months) == 12

    # Chronological 1->12 stops: Shanghai (Jan) -> Anshun (Mar) -> Wuhan (Oct); Xianyang junk excluded!
    stop_cities = [s.city for s in tr.stops]
    assert stop_cities == ["上海市", "安顺市", "武汉市"]
    assert tr.trajectoryDistanceKm > 1800
    assert tr.months[10].curatedCount == 0  # November (index 10) had 2 clutter shots, both filtered out!
    assert tr.months[10].filteredOutCount == 2

    # Semantic vector search for "樱花" matches BOTH p_mar_blossom AND visually similar p_oct_garden via 512-dim vector!
    vec_resp = report_api.search_annual_report_vectors(year=2026, q="樱花", limit=8, db=sqlite_db, current_user=user)
    assert vec_resp.code == 0
    assert vec_resp.data is not None
    hit_ids = [item.id for item in vec_resp.data.results]
    assert str(p_mar_blossom.id) in hit_ids
    assert str(p_oct_garden.id) in hit_ids
    assert str(p_screenshot.id) not in hit_ids
    assert str(p_desk_junk.id) not in hit_ids
    assert str(p_untagged_ui_shot.id) not in hit_ids
