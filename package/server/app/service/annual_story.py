"""2026+ Immersive Annual Photo Report data mining & storytelling engine.

Mines multi-dimensional memories across TrailSnap's photo library:
- Time, 365-day rhythm, streaks, shutter gaps ("快门空窗期"), and 24h circadian light clock
- Midnight darkroom & early dawn moments
- Four seasons风物长卷 with seasonal tags, cities, colors & curated high-score photos
- Perceptual HSL color spectrum & emotional mood analysis (PhotoColor)
- Visual subject universe (CLIP / YOLO tags, Moon observations, pets, portraits, food, landscapes)
- Geographic footprints, home base, farthest horizon & cross-city trajectory mileage
- Rail & Cloud dual-engine travel odyssey (TrainTicket + FlightTicket)
- Companions & relationships (FaceIdentity + Face co-appearances & shared cities)
- Busiest day, AI Memories, Daily Frames, Moment Diary captions & Life Chapters
- Camera gear faith, 35mm focal-length habits & AI Masterpiece Hall (ImageDescription)
- Personalized Photography Persona archetype, rarity, badges & Share Poster photo pool
"""

from __future__ import annotations

import calendar
import colorsys
import hashlib
import json
import math
import re
import threading
import time
from collections import Counter, OrderedDict, defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from uuid import UUID

from sqlalchemy import and_, desc, func, or_
from sqlalchemy.orm import Session

from app.core.read_cache import cached_read
from app.crud.photo_visibility import covering_visible_photo
from app.db.models.chapter import LifeChapter
from app.db.models.daily_frame import DailyFrame
from app.db.models.face import Face, FaceIdentity
from app.db.models.image_description import ImageDescription
from app.db.models.memory import Memory, MemoryPhoto, MemoryStatus
from app.db.models.moment_day_caption import MomentDayCaption
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_color import PhotoColor
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.models.trip import FlightTicket, TrainTicket
from app.db.models.user import User
from app.schemas.annual_report import (
    AnnualStoryReport,
    AnnualVectorSearchResponse,
    AnnualYearsResponse,
    AvatarFaceCrop,
    CameraGearItem,
    ChapterSnippet,
    CommemorativeTicketItem,
    CompanionItem,
    DailyCountItem,
    DiarySnippet,
    FocalBucketItem,
    LocationPoint,
    MonthlyFrequency,
    MonthlyPhotoStat,
    MoodDistributionItem,
    PaletteSwatch,
    PersonaBadge,
    RouteStats,
    StoryBookendsMetrics,
    StoryCircadianMetrics,
    StoryCityItem,
    StoryCompanionsMetrics,
    StoryCraftMetrics,
    StoryFootprintsMetrics,
    StoryHighlightsMetrics,
    StoryJourneyMetrics,
    StoryMemoryCard,
    StoryOverviewMetrics,
    StoryPersonaMetrics,
    StoryPhotoCard,
    StoryRhythmMetrics,
    StorySeasonItem,
    StorySeasonsMetrics,
    StorySpectrumMetrics,
    StorySubjectsMetrics,
    StoryTrajectoryMetrics,
    StoryUserProfile,
    SubjectTagStat,
    YearAvailabilityItem,
)
from app.service.annual_vector_curator import AnnualVectorQualityCurator
from app.service.media_urls import thumbnail_url

EXCLUDED_SUBJECT_TAGS = {
    "截图",
    "文档/截图",
    "二维码",
    "车票 / 门票",
    "车票",
    "门票",
    "票据",
    "电子产品",
    "数码产品",
    "屏幕",
    "文字",
}

UNNAMED_PERSON_LABELS = {"", "未命名", "未知", "Unnamed", "Unknown", "路人"}

NARRATIVE_PREFIX_RE = re.compile(
    r"^(?:看完画面后[，,\s]*心里多出来的一句话是[：:\s]*|"
    r"看到这张照片[，,\s]*想说[：:\s]*|"
    r"一句话(?:文案|描述|旁白)[：:\s]*|"
    r"画面旁白[：:\s]*)",
    re.UNICODE,
)

COLOR_FAMILIES: Dict[str, Tuple[str, str, str, str]] = {
    "amber": ("暖阳橙", "Warm Amber", "夕阳、路灯与餐桌灯光留下的温暖色调", "#D98A4E"),
    "rose": ("晚霞粉", "Sunset Rose", "晚霞、花朵与温柔时刻里的柔和粉红", "#DF6B77"),
    "ochre": ("秋日黄", "Sunlit Ochre", "午后阳光、秋叶与晴天里的明亮暖黄", "#D8B25C"),
    "jade": ("草木绿", "Forest Green", "树林、草地与公园散步时的清新绿意", "#4E9A78"),
    "azure": ("晴空蓝", "Sky Blue", "好天气里的蓝天、白云与开阔水面", "#4C8AC6"),
    "iris": ("傍晚蓝紫", "Twilight Blue", "太阳刚落山时，天边安静的蓝紫色", "#6F68B5"),
    "plum": ("夜色紫", "Night Plum", "城市夜晚灯光与晚霞交织的色彩", "#A6659E"),
    "earth": ("木质棕", "Warm Earth", "街角小店、老建筑与日常器物的柔和棕色", "#9A745B"),
    "mist": ("云雾白", "Soft Mist", "云层、雪天与干净画面里的浅色调", "#CBD3DC"),
    "obsidian": ("夜幕黑", "Night Ink", "夜晚街头与安静光影里的深色调", "#2E3540"),
}

MOOD_META: Dict[str, Tuple[str, str, str]] = {
    "warm": (
        "温暖柔和",
        "偏爱温暖柔和的画面",
        "你的照片里总有很多暖洋洋的瞬间——傍晚的夕阳、热乎的饭菜和家人的笑脸。",
    ),
    "cool": (
        "清爽开阔",
        "偏爱开阔的蓝天与风景",
        "你很喜欢拍天空、水面和户外的风景，画面干净又舒展。",
    ),
    "vibrant": (
        "明快鲜艳",
        "偏爱明亮鲜活的色彩",
        "你的相册里满是明快的色彩，总能拍下生活里最亮眼的画面。",
    ),
    "muted": (
        "安静耐看",
        "偏爱淡雅耐看的色调",
        "你的照片色调大多柔和安静，翻看起来让人觉得很放松。",
    ),
    "neutral": (
        "自然真实",
        "偏爱真实不修饰的日常",
        "不刻意加滤镜的自然光线，把当时的真实模样好好留了下来。",
    ),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlon = rlon2 - rlon1
    dlat = rlat2 - rlat1
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def clean_narrative(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    cleaned = NARRATIVE_PREFIX_RE.sub("", text.strip()).strip()
    cleaned = cleaned.strip("“”\"' ")
    if len(cleaned) < 4:
        return None
    return cleaned


def _parse_hex_rgb(hex_str: str) -> Optional[Tuple[int, int, int]]:
    if not hex_str or not isinstance(hex_str, str):
        return None
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return None
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError:
        return None


def classify_color_family(hex_str: str) -> Optional[Tuple[str, Tuple[int, int, int], float]]:
    """Return (family_key, (r,g,b), perceptual_weight)."""
    rgb = _parse_hex_rgb(hex_str)
    if rgb is None:
        return None
    r, g, b = rgb
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    deg = h * 360.0

    # Low-chroma neutrals: keep subtle so vivid chromatic memories lead the palette
    if l <= 0.16 or (l <= 0.26 and s < 0.24):
        return "obsidian", rgb, 0.09
    if l >= 0.85 or (l >= 0.70 and s < 0.22):
        return "mist", rgb, 0.10
    if s < 0.20:
        return ("mist" if l >= 0.52 else "obsidian"), rgb, 0.09

    # Warm moderate-saturation woody/earthy tones
    if 14.0 <= deg < 46.0 and (s < 0.34 and l < 0.52):
        return "earth", rgb, 0.65

    chroma_boost = 0.85 + min(1.15, s * 1.45)
    if deg < 16.0 or deg >= 336.0:
        return "rose", rgb, chroma_boost
    if 16.0 <= deg < 48.0:
        return "amber", rgb, chroma_boost
    if 48.0 <= deg < 82.0:
        return "ochre", rgb, chroma_boost
    if 82.0 <= deg < 168.0:
        return "jade", rgb, chroma_boost
    if 168.0 <= deg < 235.0:
        return "azure", rgb, chroma_boost
    if 235.0 <= deg < 288.0:
        return "iris", rgb, chroma_boost
    return "plum", rgb, chroma_boost


def _chunked(seq: Sequence[Any], size: int = 400) -> Iterable[Sequence[Any]]:
    for idx in range(0, len(seq), size):
        yield seq[idx : idx + size]


CITY_COORDS_FALLBACK: Dict[str, Tuple[float, float]] = {
    "北京": (39.9042, 116.4074), "上海": (31.2304, 121.4737), "广州": (23.1291, 113.2644),
    "深圳": (22.5431, 114.0579), "成都": (30.5728, 104.0668), "重庆": (29.5630, 106.5516),
    "西安": (34.3416, 108.9398), "西安咸阳": (34.4471, 108.7516), "武汉": (30.5928, 114.3055),
    "杭州": (30.2741, 120.1551), "南京": (32.0603, 118.7969), "长沙": (28.2282, 112.9388),
    "郑州": (34.7466, 113.6253), "青岛": (36.0671, 120.3826), "海口": (20.0440, 110.1999),
    "三亚": (18.2528, 109.5120), "厦门": (24.4798, 118.0894), "昆明": (25.0389, 102.7183),
    "贵阳": (26.6470, 106.6302), "安顺": (26.2531, 105.9476), "大连": (38.9140, 121.6147),
    "沈阳": (41.8057, 123.4315), "哈尔滨": (45.8038, 126.5350), "天津": (39.0842, 117.2010),
    "苏州": (31.2989, 120.5853), "宁波": (29.8683, 121.5440), "福州": (26.0745, 119.2965),
    "南昌": (28.6820, 115.8579), "合肥": (31.8206, 117.2272), "太原": (37.8706, 112.5489),
    "济南": (36.6512, 117.1201), "南宁": (22.8170, 108.3665), "兰州": (36.0611, 103.8343),
    "乌鲁木齐": (43.8256, 87.6168), "西宁": (36.6171, 101.7782), "银川": (38.4872, 106.2309),
    "呼和浩特": (40.8426, 111.7492), "拉萨": (29.6500, 91.1000), "珠海": (22.2707, 113.5767),
    "桂林": (25.2742, 110.2992), "丽江": (26.8550, 100.2278), "新乡": (35.3030, 113.9268),
    "商丘": (34.4142, 115.6564), "舟山": (29.9853, 122.2072), "嘉兴": (30.7461, 120.7555),
    "晋城": (35.4907, 112.8513), "开封": (34.7971, 114.3076), "衢州": (28.9701, 118.8595),
    "金华": (29.0791, 119.6474), "咸阳": (34.3296, 108.7090),
}


def _estimate_city_pair_km(from_raw: str, to_raw: str) -> int:
    c1 = _normalize_station_city(from_raw)
    c2 = _normalize_station_city(to_raw)
    p1 = CITY_COORDS_FALLBACK.get(c1) or next((v for k, v in CITY_COORDS_FALLBACK.items() if k in from_raw), None)
    p2 = CITY_COORDS_FALLBACK.get(c2) or next((v for k, v in CITY_COORDS_FALLBACK.items() if k in to_raw), None)
    if p1 and p2 and p1 != p2:
        return int(round(haversine_km(p1[0], p1[1], p2[0], p2[1])))
    return 0


def _normalize_station_city(name: str) -> str:
    if not name:
        return ""
    s = name.strip()
    for suffix in ("国际机场", "机场", "东站", "西站", "南站", "北站", "站"):
        if len(s) > len(suffix) + 1 and s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    for hub in ("虹桥", "浦东", "东", "西", "南", "北"):
        if len(s) >= len(hub) + 2 and s.endswith(hub):
            s = s[: -len(hub)]
            break
    if s.endswith("市") and len(s) > 2:
        s = s[:-1]
    return s


def get_available_report_years(db: Session, current_user: User) -> AnnualYearsResponse:
    def _build() -> AnnualYearsResponse:
        now_year = datetime.now().year
        max_valid_year = max(2026, now_year + 1)

        rows = (
            db.query(Photo.photo_time, Photo.image_type, Photo.file_type)
            .filter(
                Photo.owner_id == current_user.id,
                Photo.is_deleted == False,
                covering_visible_photo(),
                Photo.photo_time.isnot(None),
            )
            .all()
        )

        year_totals: Counter[int] = Counter()
        year_cameras: Counter[int] = Counter()
        lifetime = 0
        for ptime, img_type, f_type in rows:
            if ptime is None:
                continue
            lifetime += 1
            y = ptime.year
            if 1970 <= y <= max_valid_year:
                year_totals[y] += 1
                if img_type == ImageType.CAMERA or f_type in (FileType.live_photo, FileType.video):
                    year_cameras[y] += 1

        # Always include 2026 as the flagship report year
        if 2026 not in year_totals:
            year_totals[2026] = 0

        items = [
            YearAvailabilityItem(
                year=y,
                photoCount=cnt,
                cameraCount=year_cameras.get(y, 0),
            )
            for y, cnt in sorted(year_totals.items(), key=lambda kv: -kv[0])
        ]

        default_year = 2026
        if year_totals.get(2026, 0) == 0:
            non_empty = [it.year for it in items if it.photoCount > 0]
            if non_empty:
                default_year = 2026 if 2026 in non_empty else non_empty[0]

        return AnnualYearsResponse(
            defaultYear=default_year,
            years=items,
            lifetimePhotos=lifetime,
        )

    return cached_read(
        db,
        ("annual_years_v2", str(current_user.id)),
        _build,
        ttl_seconds=60.0,
        owner_id=current_user.id,
        namespace="annual_report",
    )


def build_annual_story_report(db: Session, current_user: User, year: int = 2026) -> AnnualStoryReport:
    def _build() -> AnnualStoryReport:
        return _compute_annual_story_report(db, current_user, year)

    return cached_read(
        db,
        ("annual_story_v7", str(current_user.id), int(year)),
        _build,
        ttl_seconds=120.0,
        owner_id=current_user.id,
        namespace="annual_report",
    )


_CURATOR_LOCK = threading.Lock()
_CURATOR_CACHE: "OrderedDict[Tuple[int, str, int], Tuple[float, AnnualVectorQualityCurator]]" = OrderedDict()
_CURATOR_TTL_SEC = 180.0
_CURATOR_MAX_ENTRIES = 12


def _store_cached_curator(db: Session, user_id: Any, year: int, curator: AnnualVectorQualityCurator) -> None:
    bind_id = id(db.get_bind())
    key = (bind_id, str(user_id), int(year))
    now = time.monotonic()
    with _CURATOR_LOCK:
        _CURATOR_CACHE[key] = (now, curator)
        _CURATOR_CACHE.move_to_end(key)
        while len(_CURATOR_CACHE) > _CURATOR_MAX_ENTRIES:
            _CURATOR_CACHE.popitem(last=False)


def _get_cached_curator(db: Session, user_id: Any, year: int) -> Optional[AnnualVectorQualityCurator]:
    bind_id = id(db.get_bind())
    key = (bind_id, str(user_id), int(year))
    now = time.monotonic()
    with _CURATOR_LOCK:
        hit = _CURATOR_CACHE.get(key)
        if hit is None:
            return None
        ts, cur = hit
        if (now - ts) > _CURATOR_TTL_SEC:
            del _CURATOR_CACHE[key]
            return None
        _CURATOR_CACHE.move_to_end(key)
        return cur


def search_annual_vector_memories(
    db: Session,
    current_user: User,
    year: int = 2026,
    query: str = "",
    limit: int = 12,
) -> AnnualVectorSearchResponse:
    """Search curated high-value photos in the target year via 512-dim CLIP vector similarity."""
    clean_q = (query or "").strip()[:80]
    if not clean_q:
        return AnnualVectorSearchResponse(year=year, query="", results=[])

    def _run() -> AnnualVectorSearchResponse:
        user_id = current_user.id
        curator = _get_cached_curator(db, user_id, year)
        if curator is None:
            start_dt = datetime(year, 1, 1, 0, 0, 0)
            end_dt = datetime(year, 12, 31, 23, 59, 59)

            photo_rows = (
                db.query(
                    Photo.id,
                    Photo.photo_time,
                    Photo.file_type,
                    Photo.image_type,
                    Photo.width,
                    Photo.height,
                    Photo.filename,
                )
                .filter(
                    Photo.owner_id == user_id,
                    Photo.is_deleted == False,
                    covering_visible_photo(),
                    Photo.photo_time >= start_dt,
                    Photo.photo_time <= end_dt,
                )
                .order_by(Photo.photo_time.asc(), Photo.id.asc())
                .all()
            )
            if not photo_rows:
                return AnnualVectorSearchResponse(year=year, query=clean_q, results=[])

            photo_basic: Dict[Any, Tuple[datetime, FileType, Optional[ImageType], Optional[int], Optional[int]]] = {}
            photo_filenames: Dict[Any, str] = {}
            has_real_camera = False
            for pid, ptime, ftype, itype, w, h, fname in photo_rows:
                if ptime is None:
                    continue
                photo_basic[pid] = (ptime, ftype, itype, w, h)
                photo_filenames[pid] = str(fname or "")
                if ftype != FileType.video and (itype == ImageType.CAMERA or ftype == FileType.live_photo):
                    has_real_camera = True

            geo_q = (
                db.query(
                    Photo.id,
                    PhotoMetadata.province,
                    PhotoMetadata.city,
                    PhotoMetadata.district,
                    PhotoMetadata.latitude,
                    PhotoMetadata.longitude,
                )
                .join(PhotoMetadata, Photo.id == PhotoMetadata.photo_id)
                .filter(
                    Photo.owner_id == user_id,
                    Photo.is_deleted == False,
                    covering_visible_photo(),
                    Photo.photo_time >= start_dt,
                    Photo.photo_time <= end_dt,
                )
            )
            if len(photo_rows) > 8000 and has_real_camera:
                geo_q = geo_q.filter(Photo.image_type != ImageType.SCREENSHOT)
            photo_geo_full: Dict[Any, Tuple[Optional[str], Optional[str], Optional[str], Optional[float], Optional[float]]] = {}
            for pid, prov, city, dist, lat, lng in geo_q.all():
                photo_geo_full[pid] = (
                    city,
                    prov,
                    dist,
                    float(lat) if lat is not None else None,
                    float(lng) if lng is not None else None,
                )

            photo_gear_cache: Dict[Any, Tuple[Optional[str], Optional[str]]] = {}
            for pid, make, model in (
                db.query(Photo.id, PhotoMetadata.make, PhotoMetadata.model)
                .join(Photo, Photo.id == PhotoMetadata.photo_id)
                .filter(
                    or_(PhotoMetadata.make.isnot(None), PhotoMetadata.model.isnot(None)),
                    Photo.owner_id == user_id,
                    Photo.is_deleted == False,
                    covering_visible_photo(),
                    Photo.photo_time >= start_dt,
                    Photo.photo_time <= end_dt,
                )
                .all()
            ):
                mk = (make or "").strip()
                md = (model or "").strip()
                lbl = md if (mk and md.lower().startswith(mk.lower())) else f"{mk} {md}".strip()
                photo_gear_cache[pid] = (lbl or None, None)

            curator = AnnualVectorQualityCurator(
                db=db,
                user_id=user_id,
                year=year,
                start_dt=start_dt,
                end_dt=end_dt,
                photo_basic=photo_basic,
                photo_filenames=photo_filenames,
                photo_geo_full=photo_geo_full,
                photo_gear_cache=photo_gear_cache,
                clean_narrative_fn=clean_narrative,
                has_real_camera=has_real_camera,
            )
            _store_cached_curator(db, user_id, year, curator)

        def _make_search_card(pid: Any) -> Optional[StoryPhotoCard]:
            if pid not in curator.photo_basic:
                return None
            ptime, ftype, _itype, w, h = curator.photo_basic[pid]
            city, prov, _dist, _lat, _lng = curator.photo_geo_full.get(pid, (None, None, None, None, None))
            cam_label, fl_label = curator.photo_gear_cache.get(pid, (None, None))
            ev = curator.evals.get(pid)
            return StoryPhotoCard(
                id=str(pid),
                thumbnailUrl=thumbnail_url(user_id, pid, "small"),
                previewUrl=thumbnail_url(user_id, pid, "medium"),
                takenAt=ptime.strftime("%Y-%m-%d %H:%M:%S") if ptime else None,
                dateLabel=ptime.strftime("%m月%d日") if ptime else None,
                timeLabel=ptime.strftime("%H:%M") if ptime else None,
                city=city,
                province=prov,
                camera=cam_label,
                focalLength=fl_label,
                narrative=ev.narrative if ev else None,
                memoryScore=round(ev.memory_score, 1) if (ev and ev.memory_score is not None) else None,
                qualityScore=round(ev.quality_score, 1) if (ev and ev.quality_score is not None) else None,
                isLive=(ftype == FileType.live_photo),
                width=w,
                height=h,
            )

        return curator.semantic_search(clean_q, db=db, limit=max(1, min(24, limit)), make_card_fn=_make_search_card)

    return cached_read(
        db,
        ("annual_vec_search_v4", str(current_user.id), int(year), clean_q.lower(), int(limit)),
        _run,
        ttl_seconds=60.0,
        owner_id=current_user.id,
        namespace="annual_report",
    )


def _compute_annual_story_report(db: Session, current_user: User, year: int) -> AnnualStoryReport:
    start_dt = datetime(year, 1, 1, 0, 0, 0)
    end_dt = datetime(year, 12, 31, 23, 59, 59)
    prev_start_dt = datetime(year - 1, 1, 1, 0, 0, 0)
    prev_end_dt = datetime(year - 1, 12, 31, 23, 59, 59)
    total_days_in_year = 366 if calendar.isleap(year) else 365
    user_id = current_user.id

    # 1. Lifetime & YoY baseline
    lifetime_agg = (
        db.query(
            func.count(Photo.id),
            func.min(Photo.photo_time),
            func.min(Photo.upload_time),
        )
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time.isnot(None),
            Photo.photo_time >= datetime(1970, 1, 1),
            Photo.photo_time <= datetime(max(year, datetime.now().year) + 1, 12, 31, 23, 59, 59),
        )
        .one()
    )
    lifetime_photos = int(lifetime_agg[0] or 0)
    first_ever_dt: Optional[datetime] = lifetime_agg[1]
    first_upload_dt: Optional[datetime] = lifetime_agg[2]
    # Filter out corrupted pre-2000 EXIF dates (e.g., 1970/1975 default timestamps) for display
    first_realistic_dt: Optional[datetime] = (
        db.query(func.min(Photo.photo_time))
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time.isnot(None),
            Photo.photo_time >= datetime(2000, 1, 1),
            Photo.photo_time <= datetime(max(year, datetime.now().year) + 1, 12, 31, 23, 59, 59),
        )
        .scalar()
    )
    now_dt = datetime.now()
    anchor_dt = first_upload_dt or first_realistic_dt or first_ever_dt
    if anchor_dt and first_realistic_dt and first_realistic_dt.year >= 2005:
        anchor_dt = min(anchor_dt, first_realistic_dt)
    companion_days_total = (
        max(1, (now_dt.date() - anchor_dt.date()).days + 1)
        if anchor_dt
        else 1
    )

    last_year_total = int(
        db.query(func.count(Photo.id))
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time >= prev_start_dt,
            Photo.photo_time <= prev_end_dt,
        )
        .scalar()
        or 0
    )

    # 2. Core single-pass scan over target year's visible photos
    photo_rows = (
        db.query(
            Photo.id,
            Photo.photo_time,
            Photo.file_type,
            Photo.image_type,
            Photo.duration,
            Photo.size,
            Photo.width,
            Photo.height,
            Photo.panorama_projection,
            Photo.filename,
        )
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
        )
        .order_by(Photo.photo_time.asc(), Photo.id.asc())
        .all()
    )

    total_assets = len(photo_rows)
    serial_seed = hashlib.md5(f"{user_id}:{year}:{total_assets}".encode("utf-8")).hexdigest()
    report_serial = f"NO.{year}-{int(serial_seed[:6], 16) % 9000 + 1000}"

    nickname = (current_user.nickname or current_user.username or "朋友").strip()
    avatar_url = current_user.avatar or "/avatar.png"

    display_first_dt = first_realistic_dt or (first_ever_dt if (first_ever_dt and first_ever_dt.year >= 2000) else None)
    user_profile = StoryUserProfile(
        id=str(user_id),
        username=current_user.username or "trailsnap",
        nickname=nickname,
        avatarUrl=avatar_url,
        companionDaysTotal=companion_days_total,
        firstEverDate=display_first_dt.strftime("%Y-%m-%d") if display_first_dt else None,
        firstEverYear=display_first_dt.year if display_first_dt else None,
        lifetimePhotos=lifetime_photos,
    )

    camera_photos = 0
    live_photos = 0
    videos = 0
    video_duration_sec = 0.0
    screenshots = 0
    collections = 0
    panoramas = 0
    total_size_bytes = 0

    # Photo dictionaries for fast lookup
    photo_basic: Dict[Any, Tuple[datetime, FileType, Optional[ImageType], Optional[int], Optional[int]]] = {}
    photo_filenames: Dict[Any, str] = {}
    real_shutter_rows: List[Tuple[Any, datetime, FileType, Optional[ImageType]]] = []
    non_screenshot_image_rows: List[Tuple[Any, datetime, FileType, Optional[ImageType]]] = []

    daily_total_counts: Counter[date] = Counter()
    daily_real_counts: Counter[date] = Counter()
    monthly_total_counts: Counter[int] = Counter()
    monthly_camera_counts: Counter[int] = Counter()
    monthly_first_real_pid: Dict[int, Any] = {}
    monthly_first_any_pid: Dict[int, Any] = {}

    for pid, ptime, ftype, itype, dur, sz, w, h, pano, fname in photo_rows:
        if ptime is None:
            continue
        photo_basic[pid] = (ptime, ftype, itype, w, h)
        photo_filenames[pid] = str(fname or "")
        total_size_bytes += int(sz or 0)
        if pano:
            panoramas += 1

        is_real = False
        if ftype == FileType.video:
            videos += 1
            video_duration_sec += float(dur or 0.0)
            is_real = True
        elif ftype == FileType.live_photo:
            live_photos += 1
            is_real = True
        elif itype == ImageType.SCREENSHOT:
            screenshots += 1
        elif itype == ImageType.CAMERA:
            camera_photos += 1
            is_real = True
        else:
            collections += 1

        d = ptime.date()
        m = ptime.month
        daily_total_counts[d] += 1
        monthly_total_counts[m] += 1
        if m not in monthly_first_any_pid and ftype != FileType.video and itype != ImageType.SCREENSHOT:
            monthly_first_any_pid[m] = pid

        if ftype != FileType.video and itype != ImageType.SCREENSHOT:
            non_screenshot_image_rows.append((pid, ptime, ftype, itype))

        if is_real:
            daily_real_counts[d] += 1
            monthly_camera_counts[m] += 1
            if ftype != FileType.video:
                real_shutter_rows.append((pid, ptime, ftype, itype))
                if m not in monthly_first_real_pid:
                    monthly_first_real_pid[m] = pid

    # Choose primary showcase photo stream: real camera/live photos first, fallback to non-screenshot images
    raw_showcase_stream = real_shutter_rows if real_shutter_rows else non_screenshot_image_rows
    has_real_camera = len(real_shutter_rows) > 0

    # 3. Geography & Camera Gear (loaded upfront so 512-dim Vector + Quality Curator has full spatial & EXIF context)
    geo_query = (
        db.query(
            Photo.id,
            Photo.photo_time,
            PhotoMetadata.country,
            PhotoMetadata.province,
            PhotoMetadata.city,
            PhotoMetadata.district,
            PhotoMetadata.latitude,
            PhotoMetadata.longitude,
            PhotoMetadata.scene_id,
        )
        .join(PhotoMetadata, Photo.id == PhotoMetadata.photo_id)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
            or_(
                PhotoMetadata.city.isnot(None),
                PhotoMetadata.province.isnot(None),
                PhotoMetadata.latitude.isnot(None),
                PhotoMetadata.scene_id.isnot(None),
            ),
        )
        .order_by(Photo.photo_time.asc())
    )
    if total_assets > 8000 and has_real_camera:
        geo_query = geo_query.filter(Photo.image_type != ImageType.SCREENSHOT)
    geo_rows = geo_query.all()

    photo_geo_full: Dict[Any, Tuple[Optional[str], Optional[str], Optional[str], Optional[float], Optional[float]]] = {}
    for pid, _ptime, _country, prov, city, dist, lat, lng, _scene_id in geo_rows:
        photo_geo_full[pid] = (
            city,
            prov,
            dist,
            float(lat) if lat is not None else None,
            float(lng) if lng is not None else None,
        )

    gear_rows = (
        db.query(
            Photo.id,
            PhotoMetadata.make,
            PhotoMetadata.model,
            PhotoMetadata.shooting_params,
        )
        .join(Photo, Photo.id == PhotoMetadata.photo_id)
        .filter(
            or_(PhotoMetadata.make.isnot(None), PhotoMetadata.model.isnot(None)),
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
        )
        .all()
    )

    camera_counter: Counter[Tuple[str, str]] = Counter()
    focal_counter: Counter[str] = Counter()
    photo_gear_cache: Dict[Any, Tuple[Optional[str], Optional[str]]] = {}

    for pid, make, model, sparams in gear_rows:
        mk = (make or "").strip()
        md = (model or "").strip()
        label = md if (mk and md.lower().startswith(mk.lower())) else f"{mk} {md}".strip()
        if label:
            camera_counter[(mk, md)] += 1
        focal_str: Optional[str] = None
        if sparams:
            params_obj = sparams
            if isinstance(sparams, str):
                try:
                    params_obj = json.loads(sparams)
                except Exception:
                    params_obj = None
            if isinstance(params_obj, dict):
                raw_fl = params_obj.get("focal_length_35mm") or params_obj.get("focal_length")
                if raw_fl is not None:
                    try:
                        fl_val = float(str(raw_fl).replace("mm", "").strip())
                        if 8.0 <= fl_val <= 1200.0:
                            focal_str = f"{int(round(fl_val))}mm"
                            if fl_val < 20:
                                focal_counter["ultra_wide"] += 1
                            elif fl_val < 35:
                                focal_counter["street_wide"] += 1
                            elif fl_val <= 62:
                                focal_counter["standard"] += 1
                            else:
                                focal_counter["telephoto"] += 1
                    except ValueError:
                        pass
        photo_gear_cache[pid] = (label or None, focal_str)

    # 4. 512-dim CLIP Vector + AI Quality/Memory Score Curation Engine
    curator = AnnualVectorQualityCurator(
        db=db,
        user_id=user_id,
        year=year,
        start_dt=start_dt,
        end_dt=end_dt,
        photo_basic=photo_basic,
        photo_filenames=photo_filenames,
        photo_geo_full=photo_geo_full,
        photo_gear_cache=photo_gear_cache,
        clean_narrative_fn=clean_narrative,
        has_real_camera=has_real_camera,
    )
    _store_cached_curator(db, user_id, year, curator)

    photo_scores: Dict[Any, float] = {}
    photo_desc_cache: Dict[Any, Tuple[Optional[float], Optional[float], Optional[str]]] = {}
    for pid, ev in curator.evals.items():
        photo_desc_cache[pid] = (ev.memory_score, ev.quality_score, ev.narrative)
        photo_scores[pid] = ev.composite_rank * 2.0 if ev.is_curated else -100.0

    curated_ranked_pids = sorted(curator.curated_pids, key=lambda p: -curator.score_of(p))
    top_desc_rows = [
        (
            pid,
            photo_basic[pid][0],
            curator.evals[pid].memory_score,
            curator.evals[pid].quality_score,
            curator.evals[pid].narrative,
        )
        for pid in curated_ranked_pids[:180]
    ]

    # Purify showcase_stream so screenshots, documents, screens & low-score clutter never enter any chapter!
    curated_stream = [row for row in raw_showcase_stream if row[0] in curator.curated_set]
    if curated_stream:
        showcase_stream = curated_stream
    elif curator.curated_pids:
        showcase_stream = [
            (pid, photo_basic[pid][0], photo_basic[pid][1], photo_basic[pid][2])
            for pid in sorted(curator.curated_pids, key=lambda p: photo_basic[p][0])
        ]
    else:
        showcase_stream = raw_showcase_stream

    # Upgrade monthly cover thumbnails to each month's highest-ranked curated frame
    monthly_best_score: Dict[int, float] = {}
    for pid, ptime, _ftype, _itype in showcase_stream:
        sc = photo_scores.get(pid, 0.0)
        if ptime.month not in monthly_best_score or sc > monthly_best_score[ptime.month]:
            monthly_best_score[ptime.month] = sc
            monthly_first_real_pid[ptime.month] = pid

    countries_set: Set[str] = set()
    provinces_set: Set[str] = set()
    cities_set: Set[str] = set()
    districts_set: Set[str] = set()
    scenes_set: Set[str] = set()

    photo_geo_cache: Dict[Any, Tuple[Optional[str], Optional[str]]] = {}
    city_agg: Dict[str, Dict[str, Any]] = {}
    daily_city_counter: Dict[date, Counter[str]] = defaultdict(Counter)
    season_city_counter: Dict[str, Counter[str]] = defaultdict(Counter)
    ordered_city_visits: List[Tuple[str, float, float]] = []

    def _season_key_for_month(m: int) -> str:
        if m in (3, 4, 5):
            return "spring"
        if m in (6, 7, 8):
            return "summer"
        if m in (9, 10, 11):
            return "autumn"
        return "winter"

    for pid, ptime, country, prov, city, dist, lat, lng, scene_id in geo_rows:
        if city:
            photo_geo_cache[pid] = (city, prov)
        # Exclude rejected screenshots/low-value clutter from geographic footprint cities & covers!
        if curator.curated_set and pid not in curator.curated_set:
            continue
        if country:
            countries_set.add(country)
        if prov:
            provinces_set.add(prov)
        if dist:
            districts_set.add(dist)
        if scene_id:
            scenes_set.add(str(scene_id))
        if city:
            cities_set.add(city)
            if ptime:
                daily_city_counter[ptime.date()][city] += 1
                season_city_counter[_season_key_for_month(ptime.month)][city] += 1

            info = city_agg.get(city)
            sc = photo_scores.get(pid, 0.0)
            if info is None:
                info = {
                    "province": prov or "",
                    "count": 0,
                    "days": set(),
                    "lat_sum": 0.0,
                    "lng_sum": 0.0,
                    "geo_cnt": 0,
                    "best_pid": pid,
                    "best_score": sc,
                    "first_dt": ptime,
                    "pids": [],
                }
                city_agg[city] = info
            info["count"] += 1
            if not info["province"] and prov:
                info["province"] = prov
            if ptime:
                info["days"].add(ptime.date())
                if info["first_dt"] is None or ptime < info["first_dt"]:
                    info["first_dt"] = ptime
            if sc > info["best_score"] or info["best_pid"] is None:
                info["best_score"] = sc
                info["best_pid"] = pid
            if len(info["pids"]) < 24:
                info["pids"].append(pid)
            if lat is not None and lng is not None:
                f_lat, f_lng = float(lat), float(lng)
                info["lat_sum"] += f_lat
                info["lng_sum"] += f_lng
                info["geo_cnt"] += 1
                if not ordered_city_visits or ordered_city_visits[-1][0] != city:
                    ordered_city_visits.append((city, f_lat, f_lng))

    photo_trajectory_km = 0.0
    for idx in range(1, len(ordered_city_visits)):
        _, lat1, lng1 = ordered_city_visits[idx - 1]
        _, lat2, lng2 = ordered_city_visits[idx]
        step_km = haversine_km(lat1, lng1, lat2, lng2)
        if step_km >= 15.0:
            photo_trajectory_km += step_km

    # 5. Color Spectrum & Mood Analysis
    color_query = (
        db.query(
            Photo.id,
            Photo.photo_time,
            PhotoColor.dominant_colors,
            PhotoColor.brightness,
            PhotoColor.saturation,
            PhotoColor.emotion_hint,
        )
        .join(PhotoColor, Photo.id == PhotoColor.photo_id)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
            Photo.file_type != FileType.video,
            Photo.image_type != ImageType.SCREENSHOT,
        )
    )
    if has_real_camera:
        color_query = color_query.filter(
            or_(Photo.image_type == ImageType.CAMERA, Photo.file_type == FileType.live_photo)
        )
    color_rows = color_query.limit(3500).all()

    mood_counter: Counter[str] = Counter()
    brightness_sum = 0.0
    brightness_cnt = 0
    saturation_sum = 0.0
    saturation_cnt = 0

    # family_key -> {weight, count, r_sum, g_sum, b_sum, rgb_weight, candidates: list[(score, pid)]}
    family_buckets: Dict[str, Dict[str, Any]] = {
        k: {"weight": 0.0, "count": 0, "r": 0.0, "g": 0.0, "b": 0.0, "rgb_w": 0.0, "cands": []}
        for k in COLOR_FAMILIES
    }
    season_family_weights: Dict[str, Counter[str]] = defaultdict(Counter)
    photo_hex_cache: Dict[Any, str] = {}
    photo_bright_cache: Dict[Any, float] = {}

    for pid, ptime, dom_colors, bright, sat, hint in color_rows:
        if bright is not None:
            b_val = float(bright)
            brightness_sum += b_val
            brightness_cnt += 1
            photo_bright_cache[pid] = b_val
        if sat is not None:
            saturation_sum += float(sat)
            saturation_cnt += 1
        if hint:
            mood_counter[str(hint).lower()] += 1

        swatches = dom_colors
        if isinstance(dom_colors, str):
            try:
                swatches = json.loads(dom_colors)
            except Exception:
                swatches = None
        if not isinstance(swatches, list) or not swatches:
            continue

        best_photo_family: Optional[str] = None
        best_photo_weight = -1.0
        for idx, sw in enumerate(swatches[:3]):
            if not isinstance(sw, dict):
                continue
            hx = sw.get("hex")
            ratio = float(sw.get("ratio") or (0.35 if idx == 0 else 0.15))
            classified = classify_color_family(hx) if hx else None
            if not classified:
                continue
            fam_key, (r, g, b), percept_w = classified
            w = max(0.02, ratio) * percept_w
            bkt = family_buckets[fam_key]
            bkt["weight"] += w
            bkt["r"] += r * w
            bkt["g"] += g * w
            bkt["b"] += b * w
            bkt["rgb_w"] += w
            if ptime:
                season_family_weights[_season_key_for_month(ptime.month)][fam_key] += w
            if w > best_photo_weight:
                best_photo_weight = w
                best_photo_family = fam_key
                photo_hex_cache[pid] = hx

        if best_photo_family:
            bkt = family_buckets[best_photo_family]
            bkt["count"] += 1
            if not curator.curated_set or pid in curator.curated_set:
                sc = photo_scores.get(pid, 0.0) + best_photo_weight * 25.0
                if len(bkt["cands"]) < 32:
                    bkt["cands"].append((sc, pid))
                else:
                    min_item = min(bkt["cands"], key=lambda item: item[0])
                    if sc > min_item[0]:
                        bkt["cands"].remove(min_item)
                        bkt["cands"].append((sc, pid))

    # 6. Visual Subject Tags (CLIP + YOLO)
    tag_base_q = (
        db.query(
            PhotoTag.tag_name,
            Photo.id,
            Photo.photo_time,
        )
        .join(PhotoTagRelation, PhotoTag.id == PhotoTagRelation.tag_id)
        .join(Photo, Photo.id == PhotoTagRelation.photo_id)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            PhotoTagRelation.is_deleted == False,
            PhotoTag.is_deleted == False,
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
            Photo.image_type != ImageType.SCREENSHOT,
        )
    )
    if has_real_camera and total_assets > 5000:
        tag_rows = tag_base_q.filter(
            or_(Photo.image_type == ImageType.CAMERA, Photo.file_type == FileType.live_photo)
        ).all()
    else:
        tag_rows = tag_base_q.all()

    tag_photo_sets: Dict[str, Set[Any]] = defaultdict(set)
    tag_top_candidates: Dict[str, List[Tuple[float, Any]]] = defaultdict(list)
    season_tag_counter: Dict[str, Counter[str]] = defaultdict(Counter)

    # Count distinct nights/days with genuine curated Moon photos (avoids burst/screenshot inflation!)
    moon_photo_rows = (
        db.query(Photo.id, Photo.photo_time)
        .join(PhotoTagRelation, Photo.id == PhotoTagRelation.photo_id)
        .join(PhotoTag, PhotoTag.id == PhotoTagRelation.tag_id)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.image_type != ImageType.SCREENSHOT,
            PhotoTagRelation.is_deleted == False,
            PhotoTag.is_deleted == False,
            PhotoTag.tag_name == "月亮",
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
        )
        .all()
    )
    moon_valid_days = {
        pt.date()
        for m_pid, pt in moon_photo_rows
        if pt is not None and (not curator.curated_set or m_pid in curator.curated_set)
    }
    moon_count_exact = len(moon_valid_days)

    for tname, pid, ptime in tag_rows:
        if not tname:
            continue
        clean_t = tname.strip()
        if clean_t in EXCLUDED_SUBJECT_TAGS:
            continue
        if pid not in tag_photo_sets[clean_t]:
            if curator.curated_set and pid not in curator.curated_set:
                continue
            tag_photo_sets[clean_t].add(pid)
            if ptime:
                season_tag_counter[_season_key_for_month(ptime.month)][clean_t] += 1
            sc = photo_scores.get(pid, 0.0)
            cands = tag_top_candidates[clean_t]
            if len(cands) < 18:
                cands.append((sc, pid))
            else:
                min_c = min(cands, key=lambda item: item[0])
                if sc > min_c[0]:
                    cands.remove(min_c)
                    cands.append((sc, pid))

    # 7. Companions & Named Faces
    named_face_rows = (
        db.query(
            FaceIdentity.id,
            FaceIdentity.identity_name,
            FaceIdentity.default_face_id,
            Face.id,
            Face.photo_id,
            Face.face_rect,
            Photo.photo_time,
        )
        .join(Face, Face.face_identity_id == FaceIdentity.id)
        .join(Photo, Photo.id == Face.photo_id)
        .filter(
            FaceIdentity.owner_id == user_id,
            FaceIdentity.is_deleted == False,
            FaceIdentity.is_hidden == False,
            FaceIdentity.identity_name.isnot(None),
            Face.is_deleted == False,
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            covering_visible_photo(),
            Photo.photo_time >= start_dt,
            Photo.photo_time <= end_dt,
        )
        .order_by(Photo.photo_time.asc())
        .all()
    )

    # Group by normalized identity_name so duplicate clusters with the same person name merge cleanly!
    person_agg: Dict[str, Dict[str, Any]] = {}
    face_photo_ids_all: Set[Any] = set()
    default_face_ids_needed: Set[int] = set()

    for fi_id, raw_name, def_face_id, face_id, pid, f_rect, ptime in named_face_rows:
        pname = (raw_name or "").strip()
        if pname in UNNAMED_PERSON_LABELS:
            continue
        face_photo_ids_all.add(pid)
        entry = person_agg.get(pname)
        if entry is None:
            entry = {
                "pids": set(),
                "ordered_pids": [],
                "days": set(),
                "cities": Counter(),
                "first_dt": ptime,
                "last_dt": ptime,
                "default_face_id": def_face_id,
                "best_face": (pid, f_rect),
                "best_score": photo_scores.get(pid, 0.0),
            }
            person_agg[pname] = entry
        if def_face_id and not entry["default_face_id"]:
            entry["default_face_id"] = def_face_id
        if def_face_id:
            default_face_ids_needed.add(int(def_face_id))
        if pid not in entry["pids"]:
            entry["pids"].add(pid)
            entry["ordered_pids"].append(pid)
        if ptime:
            entry["days"].add(ptime.date())
            if entry["first_dt"] is None or ptime < entry["first_dt"]:
                entry["first_dt"] = ptime
            if entry["last_dt"] is None or ptime > entry["last_dt"]:
                entry["last_dt"] = ptime
        city_prov = photo_geo_cache.get(pid)
        if city_prov and city_prov[0]:
            entry["cities"][city_prov[0]] += 1
        sc = photo_scores.get(pid, 0.0)
        if f_rect and sc >= entry["best_score"]:
            entry["best_score"] = sc
            entry["best_face"] = (pid, f_rect)

    default_face_lookup: Dict[int, Tuple[Any, Any]] = {}
    if default_face_ids_needed:
        for fid, fpid, frect in (
            db.query(Face.id, Face.photo_id, Face.face_rect)
            .join(Photo, Photo.id == Face.photo_id)
            .filter(
                Face.id.in_(list(default_face_ids_needed)),
                Photo.owner_id == user_id,
                Photo.is_deleted == False,
                covering_visible_photo(),
            )
            .all()
        ):
            default_face_lookup[int(fid)] = (fpid, frect)

    # 8. Select candidate Photo IDs across ALL 16 chapters for batch hydration
    candidate_pids: Set[Any] = set()

    # 8a. Bookends (First & Last shutter of the year)
    first_pid = showcase_stream[0][0] if showcase_stream else None
    last_pid = showcase_stream[-1][0] if showcase_stream else None
    span_days = 0
    if first_pid and last_pid:
        span_days = max(1, (showcase_stream[-1][1].date() - showcase_stream[0][1].date()).days + 1)
        candidate_pids.add(first_pid)
        candidate_pids.add(last_pid)

    # 8b. Rhythm: 365-day heatmap, longest streak, longest shutter gap & comeback photo
    sorted_active_dates = sorted(daily_total_counts.keys())
    active_days = len(sorted_active_dates)
    coverage_pct = round(active_days / total_days_in_year * 100.0, 1) if total_days_in_year else 0.0

    longest_streak = 0
    streak_start: Optional[date] = None
    streak_end: Optional[date] = None
    if sorted_active_dates:
        cur_len = 1
        cur_start = sorted_active_dates[0]
        longest_streak = 1
        streak_start = cur_start
        streak_end = cur_start
        for idx in range(1, len(sorted_active_dates)):
            if (sorted_active_dates[idx] - sorted_active_dates[idx - 1]).days == 1:
                cur_len += 1
                if cur_len > longest_streak:
                    longest_streak = cur_len
                    streak_start = cur_start
                    streak_end = sorted_active_dates[idx]
            else:
                cur_len = 1
                cur_start = sorted_active_dates[idx]

    # Shutter gap ("快门空窗期") on real shutter dates if >= 5 real days, else all active dates
    real_dates = sorted(daily_real_counts.keys())
    gap_source_dates = real_dates if len(real_dates) >= 5 else sorted_active_dates
    longest_gap = 0
    gap_start_d: Optional[date] = None
    gap_end_d: Optional[date] = None
    comeback_date: Optional[date] = None
    for idx in range(1, len(gap_source_dates)):
        diff = (gap_source_dates[idx] - gap_source_dates[idx - 1]).days - 1
        if diff > longest_gap:
            longest_gap = diff
            gap_start_d = gap_source_dates[idx - 1] + timedelta(days=1)
            gap_end_d = gap_source_dates[idx] - timedelta(days=1)
            comeback_date = gap_source_dates[idx]

    comeback_pid: Optional[Any] = None
    if comeback_date:
        same_day_cands = [pid for pid, pt, _, _ in showcase_stream if pt.date() == comeback_date]
        if same_day_cands:
            comeback_pid = max(same_day_cands, key=lambda p: photo_scores.get(p, 0.0))
            candidate_pids.add(comeback_pid)

    # 8c. Circadian 24-hour light clock + Midnight Darkroom + Early Dawn
    hourly_counts = [0] * 24
    circadian_source = showcase_stream if showcase_stream else [(r[0], r[1], r[2], r[3]) for r in photo_rows if r[1]]
    best_night_cand: Optional[Tuple[float, Any]] = None
    best_dawn_cand: Optional[Tuple[float, Any]] = None

    for pid, ptime, ftype, _itype in circadian_source:
        hr = ptime.hour
        hourly_counts[hr] += 1
        if ftype == FileType.video:
            continue
        sc = photo_scores.get(pid, 0.0)
        # Deep night: 00:00 - 04:59 (bonus for 01:00 - 04:30 and high score)
        if 0 <= hr < 5:
            deep_bonus = 25.0 if 1 <= hr <= 4 else 10.0
            rank_val = sc + deep_bonus + (ptime.minute / 60.0)
            if best_night_cand is None or rank_val > best_night_cand[0]:
                best_night_cand = (rank_val, pid)
        # Early dawn: 05:00 - 07:59 (bonus for 05:00 - 06:45 dawn light + score)
        elif 5 <= hr < 8:
            dawn_bonus = (8 - hr) * 12.0
            rank_val = sc + dawn_bonus
            if best_dawn_cand is None or rank_val > best_dawn_cand[0]:
                best_dawn_cand = (rank_val, pid)

    latest_night_pid = best_night_cand[1] if best_night_cand else None
    earliest_dawn_pid = best_dawn_cand[1] if best_dawn_cand else None
    if latest_night_pid:
        candidate_pids.add(latest_night_pid)
    if earliest_dawn_pid:
        candidate_pids.add(earliest_dawn_pid)

    # 8d. Four Seasons curated photos (matched via 512-dim seasonal theme vectors + MMR diversity)
    season_defs = [
        ("spring", "春", "春天 · 花开与出门走走", "天气变暖，花都开了，出门拍照的次数也多了起来。", "3—5月", (3, 4, 5), "#64A883"),
        ("summer", "夏", "夏天 · 晴空与长长的白天", "夏天的云很白、傍晚很长，适合去吹风看风景。", "6—8月", (6, 7, 8), "#4D8CC8"),
        ("autumn", "秋", "秋天 · 舒服的风与远行", "一年里最舒服的季节，最适合出去走走看看。", "9—11月", (9, 10, 11), "#D88C4A"),
        ("winter", "冬", "冬天 · 初雪与岁末团聚", "天冷下来的时候，镜头里多了雪景、热菜和重要的人。", "12—2月", (12, 1, 2), "#6A7698"),
    ]
    season_theme_prefs = {
        "spring": ("blossom", "horizon", "portrait"),
        "summer": ("horizon", "cityscape", "night"),
        "autumn": ("horizon", "cityscape", "culinary"),
        "winter": ("snow", "portrait", "horizon"),
    }
    season_selected_pids: Dict[str, List[Any]] = {}
    for skey, _sname, _stitle, _spoem, _mlabel, months, _def_hex in season_defs:
        s_cands = [pid for pid, pt, _, _ in showcase_stream if pt.month in months]
        chosen = curator.select_diverse(
            s_cands,
            limit=4,
            preferred_themes=season_theme_prefs.get(skey),
            mmr_sim_ceiling=0.85,
            prefer_distinct_days=True,
        )
        if not chosen and s_cands:
            chosen = s_cands[:4]
        season_selected_pids[skey] = chosen
        candidate_pids.update(chosen)

    # 8e. Color Spectrum top 5 swatches & sample photos (MMR diversified)
    ranked_families = sorted(
        [(k, v) for k, v in family_buckets.items() if v["weight"] > 0],
        key=lambda kv: -kv[1]["weight"],
    )[:5]
    family_sample_pids: Dict[str, List[Any]] = {}
    for fam_key, bkt in ranked_families:
        cands_sorted = [pid for _sc, pid in sorted(bkt["cands"], key=lambda x: -x[0])]
        chosen_f = curator.select_diverse(
            cands_sorted,
            limit=3,
            mmr_sim_ceiling=0.84,
            prefer_distinct_days=True,
        )
        if not chosen_f and cands_sorted:
            chosen_f = cands_sorted[:3]
        family_sample_pids[fam_key] = chosen_f
        candidate_pids.update(chosen_f)

    # 8f. Visual Subject top 8 tags (with strict cross-tag cover photo deduplication!)
    sorted_tags = sorted(tag_photo_sets.items(), key=lambda kv: -len(kv[1]))[:8]
    tag_chosen_cover: Dict[str, Any] = {}
    used_tag_covers: Set[Any] = set()
    for tname, _pset in sorted_tags:
        ranked_tc = sorted(tag_top_candidates.get(tname, []), key=lambda item: -item[0])
        picked_pid = None
        for _sc, pid in ranked_tc:
            if pid not in used_tag_covers:
                picked_pid = pid
                break
        if picked_pid is None and ranked_tc:
            picked_pid = ranked_tc[0][1]
        if picked_pid is not None:
            tag_chosen_cover[tname] = picked_pid
            used_tag_covers.add(picked_pid)
            candidate_pids.add(picked_pid)

    # 8g. Footprints: Home city & Farthest city photos
    home_city: Optional[str] = None
    home_lat: Optional[float] = None
    home_lng: Optional[float] = None
    farthest_city: Optional[str] = None
    farthest_prov: Optional[str] = None
    farthest_dist_km = 0
    farthest_first_date: Optional[str] = None
    farthest_pids: List[Any] = []

    if city_agg:
        # Home city = most active days (tie-breaker: photo count)
        home_city, home_info = max(
            city_agg.items(),
            key=lambda kv: (len(kv[1]["days"]), kv[1]["count"]),
        )
        if home_info["geo_cnt"] > 0:
            home_lat = home_info["lat_sum"] / home_info["geo_cnt"]
            home_lng = home_info["lng_sum"] / home_info["geo_cnt"]
            max_d = 0.0
            for cname, cinfo in city_agg.items():
                if cname == home_city or cinfo["geo_cnt"] == 0:
                    continue
                clat = cinfo["lat_sum"] / cinfo["geo_cnt"]
                clng = cinfo["lng_sum"] / cinfo["geo_cnt"]
                dist = haversine_km(home_lat, home_lng, clat, clng)
                if dist > max_d:
                    max_d = dist
                    farthest_city = cname
                    farthest_prov = cinfo["province"]
                    farthest_dist_km = int(round(dist))
                    farthest_first_date = (
                        cinfo["first_dt"].strftime("%Y-%m-%d") if cinfo["first_dt"] else None
                    )
                    ranked_fp = sorted(
                        cinfo["pids"],
                        key=lambda p: photo_scores.get(p, 0.0),
                        reverse=True,
                    )[:5]
                    farthest_pids = ranked_fp
                    candidate_pids.update(farthest_pids)

    # 8h. Companions top 6 (deduplicate burst photos by spreading across distinct days / >=30m apart!)
    sorted_people = sorted(
        person_agg.items(),
        key=lambda kv: (len(kv[1]["pids"]), len(kv[1]["days"])),
        reverse=True,
    )[:6]
    companion_sample_pids: Dict[str, List[Any]] = {}
    for pname, pinfo in sorted_people:
        ranked_all = sorted(
            pinfo["ordered_pids"],
            key=lambda p: photo_scores.get(p, 0.0),
            reverse=True,
        )
        chosen_cp: List[Any] = []
        chosen_times: List[datetime] = []
        # Pass 1: distinct calendar days
        used_cp_days: Set[date] = set()
        for pid in ranked_all:
            pt = photo_basic[pid][0] if pid in photo_basic else None
            if pt and pt.date() not in used_cp_days:
                chosen_cp.append(pid)
                used_cp_days.add(pt.date())
                chosen_times.append(pt)
            if len(chosen_cp) >= 3:
                break
        # Pass 2: at least 20 minutes apart (avoid near-identical burst frames)
        if len(chosen_cp) < 3:
            for pid in ranked_all:
                if pid in chosen_cp:
                    continue
                pt = photo_basic[pid][0] if pid in photo_basic else None
                if pt and all(abs((pt - prev_t).total_seconds()) >= 1200 for prev_t in chosen_times):
                    chosen_cp.append(pid)
                    chosen_times.append(pt)
                if len(chosen_cp) >= 3:
                    break
        # Pass 3: fill remaining if sparse
        if len(chosen_cp) < 3:
            for pid in ranked_all:
                if pid not in chosen_cp:
                    chosen_cp.append(pid)
                if len(chosen_cp) >= 3:
                    break
        companion_sample_pids[pname] = chosen_cp
        candidate_pids.update(chosen_cp)

    # 8i. Busiest day (spread 4 selected frames across distinct hours/moments, avoiding identical bursts)
    busiest_date: Optional[date] = None
    busiest_count = 0
    if daily_real_counts:
        top_real_d, top_real_cnt = daily_real_counts.most_common(1)[0]
        if top_real_cnt >= 3:
            busiest_date = top_real_d
            busiest_count = top_real_cnt
    if busiest_date is None and daily_total_counts:
        busiest_date, busiest_count = daily_total_counts.most_common(1)[0]

    busiest_pids: List[Any] = []
    if busiest_date:
        day_cands = [pid for pid, pt, _, _ in showcase_stream if pt.date() == busiest_date]
        ranked_bd = sorted(day_cands, key=lambda p: photo_scores.get(p, 0.0), reverse=True)
        used_hours: Set[int] = set()
        used_bd_times: List[datetime] = []
        for pid in ranked_bd:
            pt = photo_basic[pid][0]
            if pt.hour not in used_hours and all(abs((pt - t).total_seconds()) >= 900 for t in used_bd_times):
                busiest_pids.append(pid)
                used_hours.add(pt.hour)
                used_bd_times.append(pt)
            if len(busiest_pids) >= 4:
                break
        if len(busiest_pids) < 4:
            for pid in ranked_bd:
                pt = photo_basic[pid][0]
                if pid not in busiest_pids and all(abs((pt - t).total_seconds()) >= 180 for t in used_bd_times):
                    busiest_pids.append(pid)
                    used_bd_times.append(pt)
                if len(busiest_pids) >= 4:
                    break
        if len(busiest_pids) < 4:
            for pid in ranked_bd:
                if pid not in busiest_pids:
                    busiest_pids.append(pid)
                if len(busiest_pids) >= 4:
                    break
        candidate_pids.update(busiest_pids)

    # 8j. Masterpieces & Vector-Diversified Scenic+Life Poster/Cover Pool
    masterpiece_pids = curator.select_diverse(
        curated_ranked_pids[:120],
        limit=6,
        preferred_themes=("horizon", "snow", "blossom", "pet", "portrait", "night"),
        mmr_sim_ceiling=0.84,
        prefer_distinct_days=True,
    )
    if len(masterpiece_pids) < 6:
        for pid, _pt, _, _ in reversed(showcase_stream):
            if pid not in masterpiece_pids:
                masterpiece_pids.append(pid)
            if len(masterpiece_pids) >= 6:
                break
    candidate_pids.update(masterpiece_pids)

    poster_pool_pids: List[Any] = []
    poster_used_days: Set[date] = set()

    def _try_add_poster_pid(pid: Optional[Any], enforce_day_gap: bool = True, strict_visual: bool = True) -> None:
        if not pid or pid in poster_pool_pids or pid not in photo_basic:
            return
        if curator.curated_set and pid not in curator.curated_set:
            return
        if strict_visual:
            ev_p = curator.evals.get(pid)
            # Avoid dark under-exposed / awkward background shots (e.g. car underbody, trash bins) on cover & poster!
            if ev_p and ev_p.quality_score is not None and ev_p.quality_score < 78.0:
                return
            b_p = photo_bright_cache.get(pid)
            if b_p is not None and b_p < 0.42:
                return
            if ev_p and ev_p.description and re.search(r"(车轮下|车底|塑料桶|杂物|逻辑题|数学)", ev_p.description):
                return
            if ev_p and (ev_p.clip_tags & {"汽车", "车辆", "交通工具"}) and not (
                ev_p.clip_tags & {"风景", "开阔风景", "海滩", "花卉", "山", "雪景", "人像", "儿童"}
            ):
                return
        d = photo_basic[pid][0].date()
        if enforce_day_gap and d in poster_used_days:
            return
        poster_pool_pids.append(pid)
        poster_used_days.add(d)

    for pid in farthest_pids[:2]:
        _try_add_poster_pid(pid)
    for cname, cinfo in sorted(city_agg.items(), key=lambda kv: -kv[1]["count"])[:6]:
        if cname != home_city and cinfo.get("best_pid"):
            _try_add_poster_pid(cinfo["best_pid"])
    vector_scenic_picks = curator.select_diverse(
        curated_ranked_pids[:180],
        limit=18,
        preferred_themes=("horizon", "snow", "blossom", "cityscape", "night", "portrait"),
        mmr_sim_ceiling=0.83,
        prefer_distinct_days=True,
    )
    for pid in vector_scenic_picks:
        if len(poster_pool_pids) >= 18:
            break
        _try_add_poster_pid(pid)
    for pid in masterpiece_pids:
        if len(poster_pool_pids) >= 18:
            break
        _try_add_poster_pid(pid, enforce_day_gap=False, strict_visual=False)
    for pid, _pt, _, _ in showcase_stream[:: max(1, len(showcase_stream) // 18 or 1)]:
        if len(poster_pool_pids) >= 18:
            break
        _try_add_poster_pid(pid, enforce_day_gap=False, strict_visual=False)
    candidate_pids.update(poster_pool_pids)

    # 9. Batch hydrate metadata/descriptions/colors for candidate_pids (zero N+1!)
    missing_desc_pids = [p for p in candidate_pids if p not in photo_desc_cache]
    for chunk in _chunked(missing_desc_pids):
        for pid, ms, qs, narr in (
            db.query(
                ImageDescription.photo_id,
                ImageDescription.memory_score,
                ImageDescription.quality_score,
                ImageDescription.narrative,
            )
            .filter(ImageDescription.photo_id.in_(list(chunk)))
            .all()
        ):
            photo_desc_cache[pid] = (
                float(ms) if ms is not None else None,
                float(qs) if qs is not None else None,
                clean_narrative(narr),
            )

    missing_hex_pids = [p for p in candidate_pids if p not in photo_hex_cache]
    for chunk in _chunked(missing_hex_pids):
        for pid, dom in (
            db.query(PhotoColor.photo_id, PhotoColor.dominant_colors)
            .filter(PhotoColor.photo_id.in_(list(chunk)))
            .all()
        ):
            sw = dom
            if isinstance(dom, str):
                try:
                    sw = json.loads(dom)
                except Exception:
                    sw = None
            if isinstance(sw, list) and sw and isinstance(sw[0], dict) and sw[0].get("hex"):
                photo_hex_cache[pid] = sw[0]["hex"]

    def make_card(pid: Optional[Any]) -> Optional[StoryPhotoCard]:
        if pid is None or pid not in photo_basic:
            return None
        ptime, ftype, _itype, w, h = photo_basic[pid]
        city, prov = photo_geo_cache.get(pid, (None, None))
        cam_label, fl_label = photo_gear_cache.get(pid, (None, None))
        ms, qs, narr = photo_desc_cache.get(pid, (None, None, None))
        ev = curator.evals.get(pid)
        return StoryPhotoCard(
            id=str(pid),
            thumbnailUrl=thumbnail_url(user_id, pid, "small"),
            previewUrl=thumbnail_url(user_id, pid, "medium"),
            takenAt=ptime.strftime("%Y-%m-%d %H:%M:%S") if ptime else None,
            dateLabel=ptime.strftime("%m月%d日") if ptime else None,
            timeLabel=ptime.strftime("%H:%M") if ptime else None,
            city=city,
            province=prov,
            camera=cam_label,
            focalLength=fl_label,
            narrative=narr,
            memoryScore=round(ms, 1) if ms is not None else None,
            qualityScore=round(qs, 1) if qs is not None else None,
            dominantHex=photo_hex_cache.get(pid),
            isLive=(ftype == FileType.live_photo),
            width=w,
            height=h,
            vectorScore=ev.vector_pct if (ev and ev.vector_pct > 0) else None,
            semanticTheme=ev.best_theme_label if ev else None,
        )

    def make_cards(pids: Iterable[Any]) -> List[StoryPhotoCard]:
        out: List[StoryPhotoCard] = []
        for p in pids:
            c = make_card(p)
            if c is not None:
                out.append(c)
        return out

    # 10. Assemble Overview & Bookends & Rhythm
    yoy_growth = (
        round((total_assets - last_year_total) / last_year_total * 100.0, 1)
        if last_year_total > 0
        else None
    )
    overview = StoryOverviewMetrics(
        totalAssets=total_assets,
        cameraPhotos=camera_photos,
        livePhotos=live_photos,
        videos=videos,
        videoDurationSec=round(video_duration_sec, 1),
        screenshots=screenshots,
        collections=collections,
        panoramas=panoramas,
        totalSizeBytes=total_size_bytes,
        lastYearTotal=last_year_total,
        yoyGrowthPct=yoy_growth,
        coverPhotos=make_cards(poster_pool_pids[:12]),
    )

    bookends = StoryBookendsMetrics(
        firstPhoto=make_card(first_pid),
        lastPhoto=make_card(last_pid),
        spanDays=span_days,
    )

    monthly_stats: List[MonthlyPhotoStat] = []
    peak_month = 1
    peak_month_cnt = -1
    for m in range(1, 13):
        t_cnt = monthly_total_counts.get(m, 0)
        c_cnt = monthly_camera_counts.get(m, 0)
        cover_pid = monthly_first_real_pid.get(m) or monthly_first_any_pid.get(m)
        monthly_stats.append(
            MonthlyPhotoStat(
                month=m,
                totalCount=t_cnt,
                cameraCount=c_cnt,
                coverUrl=thumbnail_url(user_id, cover_pid, "small") if cover_pid else None,
            )
        )
        rank_cnt = c_cnt if has_real_camera else t_cnt
        if rank_cnt > peak_month_cnt:
            peak_month_cnt = rank_cnt
            peak_month = m

    max_day_for_level = max(daily_total_counts.values()) if daily_total_counts else 1
    heatmap_items: List[DailyCountItem] = []
    for d, cnt in sorted(daily_total_counts.items()):
        ratio = cnt / max(1, max_day_for_level)
        lvl = 4 if ratio >= 0.6 else (3 if ratio >= 0.3 else (2 if cnt >= 5 else 1))
        heatmap_items.append(DailyCountItem(date=d.strftime("%Y-%m-%d"), count=cnt, level=lvl))

    rhythm = StoryRhythmMetrics(
        activeDays=active_days,
        totalDaysInYear=total_days_in_year,
        coveragePct=coverage_pct,
        monthlyCounts=monthly_stats,
        peakMonth=peak_month,
        peakMonthCount=monthly_total_counts.get(peak_month, 0),
        dailyHeatmap=heatmap_items,
        longestStreakDays=longest_streak,
        streakStart=streak_start.strftime("%Y-%m-%d") if streak_start else None,
        streakEnd=streak_end.strftime("%Y-%m-%d") if streak_end else None,
        longestGapDays=longest_gap,
        gapStart=gap_start_d.strftime("%Y-%m-%d") if gap_start_d else None,
        gapEnd=gap_end_d.strftime("%Y-%m-%d") if gap_end_d else None,
        comebackPhoto=make_card(comeback_pid),
    )

    # 11. Circadian metrics
    peak_hour = max(range(24), key=lambda h: hourly_counts[h]) if any(hourly_counts) else 16
    early_dawn_cnt = sum(hourly_counts[5:8])
    daytime_cnt = sum(hourly_counts[8:16])
    golden_cnt = sum(hourly_counts[16:19])
    blue_night_cnt = sum(hourly_counts[19:23])
    late_night_cnt = hourly_counts[23] + sum(hourly_counts[0:5])
    circ_total = max(1, sum(hourly_counts))

    if golden_cnt / circ_total >= 0.24:
        t_persona = "偏爱傍晚日落"
        t_sub = "你经常在下午四点到日落时分拿起手机，傍晚柔和的光线最让你心动。"
    elif (late_night_cnt + blue_night_cnt) / circ_total >= 0.34:
        t_persona = "偏爱夜晚灯火"
        t_sub = "白天忙完之后，夜晚的路灯、街头和安静下来的时刻，更容易让你按下快门。"
    elif early_dawn_cnt / circ_total >= 0.12:
        t_persona = "早起记录生活"
        t_sub = "很多人还在睡梦中时，你已经拍下了清晨干净的阳光和街道。"
    else:
        t_persona = "偏爱白天阳光"
        t_sub = "晴朗白天的风景、街巷和身边人，是你相册里出现最多的画面。"

    circadian = StoryCircadianMetrics(
        hourlyCounts=hourly_counts,
        peakHour=peak_hour,
        peakHourCount=hourly_counts[peak_hour],
        earlyDawnCount=early_dawn_cnt,
        daytimeCount=daytime_cnt,
        goldenHourCount=golden_cnt,
        blueHourNightCount=blue_night_cnt,
        lateNightCount=late_night_cnt,
        timePersona=t_persona,
        timePersonaSubtitle=t_sub,
        latestNightPhoto=make_card(latest_night_pid),
        earliestDawnPhoto=make_card(earliest_dawn_pid),
    )

    # 12. Four Seasons metrics
    season_items: List[StorySeasonItem] = []
    fav_season = "春"
    fav_season_cnt = -1
    for skey, sname, stitle, spoem, mlabel, months, def_hex in season_defs:
        p_cnt = sum(monthly_total_counts.get(m, 0) for m in months)
        c_cnt = sum(monthly_camera_counts.get(m, 0) for m in months)
        rank_s = c_cnt if has_real_camera else p_cnt
        if rank_s > fav_season_cnt:
            fav_season_cnt = rank_s
            fav_season = sname
        s_city = season_city_counter[skey].most_common(1)[0][0] if season_city_counter[skey] else None
        s_tags = [t for t, _ in season_tag_counter[skey].most_common(3)]
        if not s_tags:
            s_tags = {"spring": ["新绿", "春风"], "summer": ["盛夏", "晴空"], "autumn": ["金秋", "晚风"], "winter": ["冬日", "暖光"]}[skey]
        dom_fam = season_family_weights[skey].most_common(1)[0][0] if season_family_weights[skey] else None
        s_hex = COLOR_FAMILIES[dom_fam][3] if dom_fam else def_hex
        season_items.append(
            StorySeasonItem(
                key=skey,
                name=sname,
                title=stitle,
                poem=spoem,
                monthsLabel=mlabel,
                photoCount=p_cnt,
                cameraCount=c_cnt,
                topCity=s_city,
                topTags=s_tags,
                dominantHex=s_hex,
                photos=make_cards(season_selected_pids[skey]),
            )
        )
    seasons_metrics = StorySeasonsMetrics(favoriteSeason=fav_season, items=season_items)

    # 13. Color Spectrum metrics
    analyzed_colors_cnt = len(color_rows)
    avg_b = round(brightness_sum / brightness_cnt, 3) if brightness_cnt else 0.52
    avg_s = round(saturation_sum / saturation_cnt, 3) if saturation_cnt else 0.34

    # Pick dominant expressive mood (prefer warm/cool/vibrant/muted over neutral when substantial)
    total_moods = max(1, sum(mood_counter.values()))
    non_neutral_moods = [(m, c) for m, c in mood_counter.items() if m != "neutral" and m in MOOD_META]
    if non_neutral_moods and max(non_neutral_moods, key=lambda x: x[1])[1] / total_moods >= 0.14:
        dom_mood = max(non_neutral_moods, key=lambda x: x[1])[0]
    elif mood_counter:
        dom_mood = mood_counter.most_common(1)[0][0]
        if dom_mood not in MOOD_META:
            dom_mood = "warm"
    else:
        dom_mood = "warm"

    _, mood_title, mood_sub = MOOD_META.get(dom_mood, MOOD_META["warm"])
    mood_dist_items: List[MoodDistributionItem] = []
    for m_key, (m_label, _, _) in MOOD_META.items():
        mc = mood_counter.get(m_key, 0)
        if mc > 0:
            mood_dist_items.append(
                MoodDistributionItem(
                    mood=m_key,
                    label=m_label,
                    count=mc,
                    ratio=round(mc / total_moods * 100.0, 1),
                )
            )
    mood_dist_items.sort(key=lambda x: -x.count)

    total_fam_weight = max(0.001, sum(b["weight"] for _, b in ranked_families))
    palette_swatches: List[PaletteSwatch] = []
    for fam_key, bkt in ranked_families:
        pname, ename, pdesc, fallback_hex = COLOR_FAMILIES[fam_key]
        if bkt["rgb_w"] > 0:
            ar = max(0, min(255, int(round(bkt["r"] / bkt["rgb_w"]))))
            ag = max(0, min(255, int(round(bkt["g"] / bkt["rgb_w"]))))
            ab = max(0, min(255, int(round(bkt["b"] / bkt["rgb_w"]))))
            computed_hex = f"#{ar:02X}{ag:02X}{ab:02X}"
        else:
            computed_hex = fallback_hex
        palette_swatches.append(
            PaletteSwatch(
                key=fam_key,
                hex=computed_hex,
                poeticName=pname,
                enName=ename,
                description=pdesc,
                count=bkt["count"],
                ratio=round(bkt["weight"] / total_fam_weight * 100.0, 1),
                samplePhotos=make_cards(family_sample_pids.get(fam_key, [])),
            )
        )

    spectrum_metrics = StorySpectrumMetrics(
        analyzedCount=analyzed_colors_cnt,
        avgBrightness=avg_b,
        avgSaturation=avg_s,
        dominantMood=dom_mood,
        moodTitle=mood_title,
        moodSubtitle=mood_sub,
        moodDistribution=mood_dist_items,
        palette=palette_swatches,
    )

    # 14. Visual Subject Universe
    total_tagged_denom = max(1, sum(len(s) for _, s in sorted_tags))
    subject_tag_items: List[SubjectTagStat] = []
    for tname, pset in sorted_tags:
        chosen_tp = tag_chosen_cover.get(tname)
        subject_tag_items.append(
            SubjectTagStat(
                name=tname,
                count=len(pset),
                ratio=round(len(pset) / total_tagged_denom * 100.0, 1),
                coverPhoto=make_card(chosen_tp) if chosen_tp else None,
            )
        )

    pet_pids = set()
    for pt_key in ("猫", "狗", "宠物", "猫咪", "小狗"):
        pet_pids.update(tag_photo_sets.get(pt_key, set()))
    food_pids = set()
    for fd_key in ("美食", "食物", "餐饮", "甜点", "咖啡"):
        food_pids.update(tag_photo_sets.get(fd_key, set()))
    portrait_pids = set()
    for pr_key in ("人像", "单人肖像", "儿童", "自拍", "合影"):
        portrait_pids.update(tag_photo_sets.get(pr_key, set()))
    landscape_pids = set()
    for ls_key in ("风景", "开阔风景", "山", "天空云彩", "海滩", "日落", "自然风景"):
        landscape_pids.update(tag_photo_sets.get(ls_key, set()))

    top_subj_name = subject_tag_items[0].name if subject_tag_items else "生活日常"
    if top_subj_name in ("猫", "狗", "宠物"):
        subj_head = f"今年镜头里少不了「{top_subj_name}」"
        subj_sub = "毛茸茸的可爱瞬间，总是让人忍不住多拍几张。"
    elif top_subj_name in ("人像", "儿童", "自拍", "单人肖像"):
        subj_head = "镜头对准最多的，还是身边重要的人"
        subj_sub = "风景再好看，最值得反复翻看的依然是家人和朋友的笑脸。"
    elif top_subj_name in ("美食", "餐饮"):
        subj_head = "认真记录每一顿好吃的"
        subj_sub = "热气腾腾的一日三餐，藏着这一年最踏实的快乐。"
    else:
        subj_head = f"今年你最常拍的是「{top_subj_name}」"
        subj_sub = "生活里那些让你停下脚步的画面，都被好好存进了相册。"

    subjects_metrics = StorySubjectsMetrics(
        headline=subj_head,
        subheadline=subj_sub,
        topTags=subject_tag_items,
        moonCount=moon_count_exact,
        petCount=len(pet_pids),
        foodCount=len(food_pids),
        portraitCount=len(portrait_pids),
        landscapeCount=len(landscape_pids),
    )

    # 15. Footprints & Farthest Horizon
    sorted_cities = sorted(
        city_agg.items(),
        key=lambda kv: (kv[1]["count"], len(kv[1]["days"])),
        reverse=True,
    )
    top_city_items: List[StoryCityItem] = []
    map_points: List[LocationPoint] = []
    for cname, cinfo in sorted_cities[:60]:
        clat = round(cinfo["lat_sum"] / cinfo["geo_cnt"], 5) if cinfo["geo_cnt"] > 0 else None
        clng = round(cinfo["lng_sum"] / cinfo["geo_cnt"], 5) if cinfo["geo_cnt"] > 0 else None
        c_url = thumbnail_url(user_id, cinfo["best_pid"], "small") if cinfo["best_pid"] else None
        if len(top_city_items) < 6:
            top_city_items.append(
                StoryCityItem(
                    city=cname,
                    province=cinfo["province"],
                    photoCount=cinfo["count"],
                    activeDays=len(cinfo["days"]),
                    lat=clat,
                    lng=clng,
                    coverUrl=c_url,
                )
            )
        if clat is not None and clng is not None:
            map_points.append(
                LocationPoint(
                    lng=clng,
                    lat=clat,
                    name=cname,
                    count=cinfo["count"],
                    coverUrl=c_url,
                )
            )

    footprints_metrics = StoryFootprintsMetrics(
        countryCount=max(len(countries_set), 1 if cities_set else 0),
        provinceCount=len(provinces_set),
        cityCount=len(cities_set),
        districtCount=len(districts_set),
        sceneCount=len(scenes_set),
        homeCity=home_city,
        homeCityLat=round(home_lat, 5) if home_lat is not None else None,
        homeCityLng=round(home_lng, 5) if home_lng is not None else None,
        topCities=top_city_items,
        mapPoints=map_points,
        farthestCity=farthest_city,
        farthestProvince=farthest_prov,
        farthestDistanceKm=farthest_dist_km,
        farthestFirstVisitDate=farthest_first_date,
        farthestPhotos=make_cards(farthest_pids),
        photoTrajectoryKm=int(round(photo_trajectory_km)),
    )

    # 16. Rail & Cloud Dual-Engine Travel Odyssey (TrainTicket + FlightTicket)
    raw_train_rows = (
        db.query(TrainTicket)
        .filter(
            TrainTicket.owner_id == user_id,
            TrainTicket.date_time >= start_dt,
            TrainTicket.date_time <= end_dt,
        )
        .order_by(TrainTicket.date_time.asc())
        .all()
    )
    raw_flight_rows = (
        db.query(FlightTicket)
        .filter(
            FlightTicket.owner_id == user_id,
            FlightTicket.date_time >= start_dt,
            FlightTicket.date_time <= end_dt,
        )
        .order_by(FlightTicket.date_time.asc())
        .all()
    )

    # Deduplicate repeated ticket imports sharing identical trip code + departure timestamp
    seen_train_keys: Set[Tuple[str, Optional[datetime], str, str]] = set()
    train_rows: List[TrainTicket] = []
    for t in raw_train_rows:
        t_key = ((t.train_code or "").strip().upper(), t.date_time, t.departure_station or "", t.arrival_station or "")
        if t_key not in seen_train_keys:
            seen_train_keys.add(t_key)
            train_rows.append(t)

    seen_flight_keys: Set[Tuple[str, Optional[datetime], str, str]] = set()
    flight_rows: List[FlightTicket] = []
    for f in raw_flight_rows:
        f_key = ((f.flight_code or "").strip().upper(), f.date_time, f.departure_city or "", f.arrival_city or "")
        if f_key not in seen_flight_keys:
            seen_flight_keys.add(f_key)
            flight_rows.append(f)

    train_cnt = len(train_rows)
    flight_cnt = len(flight_rows)
    has_tickets = (train_cnt + flight_cnt) > 0

    train_km = sum(int(float(t.total_mileage or 0)) for t in train_rows)
    train_min = sum(int(t.total_running_time or 0) for t in train_rows)
    train_amt = round(sum(float(t.price or 0) for t in train_rows), 2)

    def _flight_km(f: FlightTicket) -> int:
        raw_km = int(float(f.total_mileage or 0))
        if raw_km > 0:
            return raw_km
        return _estimate_city_pair_km(f.departure_city or "", f.arrival_city or "")

    flight_km = sum(_flight_km(f) for f in flight_rows)
    flight_min = sum(int(f.total_running_time or 0) or max(0, int(round(_flight_km(f) / 12.5))) for f in flight_rows)
    flight_amt = round(sum(float(f.price or 0) for f in flight_rows), 2)

    stations_airports: Set[str] = set()
    route_counter: Counter[str] = Counter()
    month_trip_counter: Counter[int] = Counter()
    prefix_counter: Counter[str] = Counter()
    workday_trips = 0
    weekend_trips = 0

    all_unified_tickets: List[CommemorativeTicketItem] = []

    for t in train_rows:
        stations_airports.add(t.departure_station)
        stations_airports.add(t.arrival_station)
        c_from = _normalize_station_city(t.departure_station) or t.departure_station
        c_to = _normalize_station_city(t.arrival_station) or t.arrival_station
        route_counter[f"{c_from} → {c_to}"] += 1
        if t.date_time:
            month_trip_counter[t.date_time.month] += 1
            if t.date_time.weekday() >= 5:
                weekend_trips += 1
            else:
                workday_trips += 1
        code = (t.train_code or "").strip().upper()
        if code and code[0].isalpha():
            prefix_counter[code[0]] += 1
        all_unified_tickets.append(
            CommemorativeTicketItem(
                id=str(t.id),
                ticketType="train",
                code=code or "TRAIN",
                fromName=t.departure_station,
                toName=t.arrival_station,
                dateTime=t.date_time.strftime("%Y-%m-%d %H:%M") if t.date_time else "",
                dateLabel=t.date_time.strftime("%Y.%m.%d") if t.date_time else "",
                timeLabel=t.date_time.strftime("%H:%M") if t.date_time else "",
                seatOrClass=f"{t.carriage}车{t.seat_num} · {t.seat_type}".strip(" ·"),
                mileageKm=int(float(t.total_mileage or 0)),
                durationMin=int(t.total_running_time or 0),
                price=round(float(t.price or 0), 2),
                passenger=t.name or nickname,
                badge="火车出行",
            )
        )

    for f in flight_rows:
        stations_airports.add(f.departure_city)
        stations_airports.add(f.arrival_city)
        c_from = _normalize_station_city(f.departure_city) or f.departure_city
        c_to = _normalize_station_city(f.arrival_city) or f.arrival_city
        route_counter[f"{c_from} ✈ {c_to}"] += 1
        if f.date_time:
            month_trip_counter[f.date_time.month] += 1
            if f.date_time.weekday() >= 5:
                weekend_trips += 1
            else:
                workday_trips += 1
        all_unified_tickets.append(
            CommemorativeTicketItem(
                id=str(f.id),
                ticketType="flight",
                code=(f.flight_code or "FLIGHT").strip().upper(),
                fromName=f.departure_city,
                toName=f.arrival_city,
                dateTime=f.date_time.strftime("%Y-%m-%d %H:%M") if f.date_time else "",
                dateLabel=f.date_time.strftime("%Y.%m.%d") if f.date_time else "",
                timeLabel=f.date_time.strftime("%H:%M") if f.date_time else "",
                seatOrClass="飞机航线",
                mileageKm=_flight_km(f),
                durationMin=int(f.total_running_time or 0) or max(0, int(round(_flight_km(f) / 12.5))),
                price=round(float(f.price or 0), 2),
                passenger=f.name or nickname,
                badge="飞机出行",
            )
        )

    all_unified_tickets.sort(key=lambda item: item.dateTime)
    featured_tickets: List[CommemorativeTicketItem] = []
    seen_ticket_ids: Set[str] = set()

    def _add_featured(tk: Optional[CommemorativeTicketItem], badge: str) -> None:
        if tk and tk.id not in seen_ticket_ids:
            seen_ticket_ids.add(tk.id)
            featured_tickets.append(tk.model_copy(update={"badge": badge}))

    if all_unified_tickets:
        _add_featured(all_unified_tickets[0], f"{year} 第一次出发")
        longest_flight = max(
            (tk for tk in all_unified_tickets if tk.ticketType == "flight"),
            key=lambda x: (x.mileageKm, x.price),
            default=None,
        )
        _add_featured(longest_flight, "飞得最远的一趟")
        longest_train = max(
            (tk for tk in all_unified_tickets if tk.ticketType == "train"),
            key=lambda x: (x.mileageKm, x.durationMin),
            default=None,
        )
        _add_featured(longest_train, "路程最长的一趟车")
        _add_featured(all_unified_tickets[-1], "最近一次出行")
        for tk in all_unified_tickets:
            if len(featured_tickets) >= 5:
                break
            _add_featured(tk, "旅途记录")

    prefix_names = {
        "G": "G字头 · 高铁复兴号",
        "D": "D字头 · 动车组",
        "C": "C字头 · 城际列车",
        "Z": "Z字头 · 直达特快",
        "T": "T字头 · 特快列车",
        "K": "K字头 · 绿皮慢车",
    }
    fav_prefix = None
    if prefix_counter:
        top_pf = prefix_counter.most_common(1)[0][0]
        fav_prefix = prefix_names.get(top_pf, f"{top_pf}字头列车")

    effective_km = (train_km + flight_km) if has_tickets else int(round(photo_trajectory_km))
    total_hours = round((train_min + flight_min) / 60.0, 1)

    journey_metrics = StoryJourneyMetrics(
        hasTickets=has_tickets,
        trainCount=train_cnt,
        trainMileageKm=train_km,
        trainDurationMin=train_min,
        trainAmount=train_amt,
        flightCount=flight_cnt,
        flightMileageKm=flight_km,
        flightDurationMin=flight_min,
        flightAmount=flight_amt,
        totalTrips=train_cnt + flight_cnt,
        totalMileageKm=effective_km,
        totalHours=total_hours,
        totalAmount=round(train_amt + flight_amt, 2),
        earthCircles=round(effective_km / 40075.0, 2) if effective_km > 0 else 0.0,
        moonProgressPct=round(effective_km / 384400.0 * 100.0, 1) if effective_km > 0 else 0.0,
        stationOrAirportCount=len(stations_airports),
        favoriteTrainPrefix=fav_prefix,
        workdayTrips=workday_trips,
        weekendTrips=weekend_trips,
        topRoutes=[RouteStats(route=r, count=c) for r, c in route_counter.most_common(5)],
        monthlyTrips=[
            MonthlyFrequency(month=f"{year}-{m:02d}", count=month_trip_counter.get(m, 0))
            for m in range(1, 13)
        ],
        featuredTickets=featured_tickets,
    )

    # 17. Companions assembly
    companion_items: List[CompanionItem] = []
    for pname, pinfo in sorted_people:
        av_face: Optional[AvatarFaceCrop] = None
        def_fid = pinfo["default_face_id"]
        if def_fid and int(def_fid) in default_face_lookup:
            fpid, frect = default_face_lookup[int(def_fid)]
            av_face = AvatarFaceCrop(
                photoId=str(fpid),
                faceRect=[float(x) for x in frect] if isinstance(frect, list) and len(frect) == 4 else None,
            )
        elif pinfo["best_face"]:
            fpid, frect = pinfo["best_face"]
            av_face = AvatarFaceCrop(
                photoId=str(fpid),
                faceRect=[float(x) for x in frect] if isinstance(frect, list) and len(frect) == 4 else None,
            )

        companion_items.append(
            CompanionItem(
                name=pname,
                photoCount=len(pinfo["pids"]),
                activeDays=len(pinfo["days"]),
                citiesTogether=[c for c, _ in pinfo["cities"].most_common(5)],
                firstTogetherDate=pinfo["first_dt"].strftime("%m月%d日") if pinfo["first_dt"] else None,
                lastTogetherDate=pinfo["last_dt"].strftime("%m月%d日") if pinfo["last_dt"] else None,
                avatarFace=av_face,
                samplePhotos=make_cards(companion_sample_pids.get(pname, [])),
            )
        )

    companions_metrics = StoryCompanionsMetrics(
        namedPeopleCount=len(person_agg),
        totalFacePhotos=len(face_photo_ids_all),
        topCompanions=companion_items,
    )

    # 18. Highlights: Busiest Day, Memories, Daily Frames, Diary Captions & Life Chapters
    busiest_city = (
        daily_city_counter[busiest_date].most_common(1)[0][0]
        if (busiest_date and daily_city_counter.get(busiest_date))
        else None
    )

    start_d = date(year, 1, 1)
    end_d = date(year, 12, 31)

    diary_rows = (
        db.query(MomentDayCaption.day, MomentDayCaption.caption, MomentDayCaption.photo_count)
        .filter(
            MomentDayCaption.user_id == user_id,
            MomentDayCaption.day >= start_d,
            MomentDayCaption.day <= end_d,
        )
        .order_by(MomentDayCaption.photo_count.desc(), MomentDayCaption.day.desc())
        .limit(12)
        .all()
    )
    busiest_caption: Optional[str] = None
    if busiest_date:
        exact_cap = (
            db.query(MomentDayCaption.caption)
            .filter(MomentDayCaption.user_id == user_id, MomentDayCaption.day == busiest_date)
            .scalar()
        )
        if exact_cap:
            busiest_caption = exact_cap.strip()

    diary_snippets: List[DiarySnippet] = [
        DiarySnippet(day=d.strftime("%Y-%m-%d"), caption=cap.strip(), photoCount=int(pc or 0))
        for d, cap, pc in diary_rows[:3]
        if cap and cap.strip()
    ]

    daily_frames_cnt = int(
        db.query(func.count(DailyFrame.id))
        .filter(
            DailyFrame.owner_id == user_id,
            DailyFrame.removed == False,
            DailyFrame.day >= start_d,
            DailyFrame.day <= end_d,
        )
        .scalar()
        or 0
    )

    mem_rows = (
        db.query(Memory)
        .filter(
            Memory.owner_id == user_id,
            Memory.deleted_at.is_(None),
            Memory.status.in_([MemoryStatus.CONFIRMED, MemoryStatus.CANDIDATE]),
            Memory.start_time >= start_dt,
            Memory.start_time <= end_dt,
        )
        .order_by(
            desc(Memory.status == MemoryStatus.CONFIRMED),
            desc(func.coalesce(Memory.confidence, 0)),
            Memory.start_time.asc(),
        )
        .all()
    )

    seen_mem_titles: Set[str] = set()
    unique_mems: List[Memory] = []
    for m in mem_rows:
        tkey = (m.title or "").strip()
        if tkey and tkey not in seen_mem_titles:
            seen_mem_titles.add(tkey)
            unique_mems.append(m)

    mem_photo_counts: Dict[Any, int] = {}
    if unique_mems[:6]:
        target_mids = [m.id for m in unique_mems[:6]]
        for mid, cnt in (
            db.query(MemoryPhoto.memory_id, func.count(MemoryPhoto.id))
            .filter(MemoryPhoto.memory_id.in_(target_mids))
            .group_by(MemoryPhoto.memory_id)
            .all()
        ):
            mem_photo_counts[mid] = int(cnt or 0)

    # Prefer real camera photos inside each featured memory over ticket/screenshot covers
    mem_camera_cover: Dict[Any, Any] = {}
    if unique_mems[:4]:
        for mid, pid, itype in (
            db.query(MemoryPhoto.memory_id, Photo.id, Photo.image_type)
            .join(Photo, Photo.id == MemoryPhoto.photo_id)
            .filter(
                MemoryPhoto.memory_id.in_([m.id for m in unique_mems[:4]]),
                Photo.owner_id == user_id,
                Photo.is_deleted == False,
                covering_visible_photo(),
                Photo.image_type == ImageType.CAMERA,
            )
            .all()
        ):
            if mid not in mem_camera_cover:
                mem_camera_cover[mid] = pid

    featured_memories: List[StoryMemoryCard] = []
    for m in unique_mems[:4]:
        s_str = m.start_time.strftime("%m.%d") if m.start_time else ""
        e_str = m.end_time.strftime("%m.%d") if m.end_time else ""
        drange = s_str if (not e_str or s_str == e_str) else f"{s_str} — {e_str}"
        best_cov_id = mem_camera_cover.get(m.id) or m.cover_photo_id
        featured_memories.append(
            StoryMemoryCard(
                id=str(m.id),
                title=m.title,
                story=m.story[:90] + "…" if (m.story and len(m.story) > 90) else m.story,
                dateRange=drange,
                photoCount=mem_photo_counts.get(m.id, 0),
                coverUrl=thumbnail_url(user_id, best_cov_id, "small") if best_cov_id else None,
            )
        )

    chapter_rows = (
        db.query(LifeChapter)
        .filter(
            LifeChapter.owner_id == user_id,
            LifeChapter.deleted_at.is_(None),
            LifeChapter.is_hidden == False,
            LifeChapter.status.in_(["confirmed", "candidate"]),
            LifeChapter.start_date <= end_d,
            or_(LifeChapter.end_date.is_(None), LifeChapter.end_date >= start_d),
        )
        .order_by(LifeChapter.start_date.desc())
        .limit(4)
        .all()
    )
    active_chapters = [
        ChapterSnippet(
            title=ch.title,
            period=f"{ch.start_date.strftime('%Y.%m')} — {ch.end_date.strftime('%Y.%m') if ch.end_date else '至今'}",
            summary=ch.summary[:80] + "…" if (ch.summary and len(ch.summary) > 80) else ch.summary,
        )
        for ch in chapter_rows
    ]

    highlights_metrics = StoryHighlightsMetrics(
        busiestDay=busiest_date.strftime("%Y-%m-%d") if busiest_date else None,
        busiestDayCount=busiest_count,
        busiestDayCity=busiest_city,
        busiestDayCaption=busiest_caption,
        busiestDayPhotos=make_cards(busiest_pids),
        memoriesCount=len(unique_mems),
        featuredMemories=featured_memories,
        dailyFramesCount=daily_frames_cnt,
        diaryCaptions=diary_snippets,
        activeChapters=active_chapters,
    )

    # 19. Craft: Gear Faith & AI Masterpiece Hall
    total_cam_shots = max(1, sum(camera_counter.values()))
    top_cameras: List[CameraGearItem] = []
    for (mk, md), cnt in camera_counter.most_common(4):
        lbl = md if (mk and md.lower().startswith(mk.lower())) else f"{mk} {md}".strip()
        top_cameras.append(
            CameraGearItem(
                make=mk or "Camera",
                model=md or lbl,
                label=lbl or "相机",
                count=cnt,
                ratio=round(cnt / total_cam_shots * 100.0, 1),
            )
        )

    focal_defs = [
        ("ultra_wide", "超广角视角", "< 20mm · 适合拍辽阔风景与高大建筑"),
        ("street_wide", "日常主摄视角", "20—34mm · 随手掏出手机记录眼前的生活"),
        ("standard", "人像常用视角", "35—62mm · 适合拍身边的人和眼前的细节"),
        ("telephoto", "远景长焦视角", "65mm+ · 把远处的风景和月亮拉近到眼前"),
    ]
    total_focal = max(1, sum(focal_counter.values()))
    focal_items: List[FocalBucketItem] = []
    fav_focal_label: Optional[str] = None
    if sum(focal_counter.values()) > 0:
        for fkey, flabel, fdesc in focal_defs:
            fc = focal_counter.get(fkey, 0)
            if fc > 0:
                focal_items.append(
                    FocalBucketItem(
                        key=fkey,
                        label=flabel,
                        rangeDesc=fdesc,
                        count=fc,
                        ratio=round(fc / total_focal * 100.0, 1),
                    )
                )
        focal_items.sort(key=lambda x: -x.count)
        if focal_items:
            fav_focal_label = focal_items[0].label

    masterpiece_cards = make_cards(masterpiece_pids)
    generic_phrases = ("心里会感到温暖", "让人想好好珍惜", "这个瞬间太温暖了", "画面温馨")

    def _quote_expressiveness(c: StoryPhotoCard) -> Tuple[int, float, int]:
        txt = c.narrative or ""
        if len(txt) < 10:
            return (0, 0.0, 0)
        is_vivid = 1 if not any(gp in txt for gp in generic_phrases) else 0
        sc = (c.memoryScore or 0.0) + (c.qualityScore or 0.0)
        ideal_len = 1 if 13 <= len(txt) <= 46 else 0
        return (is_vivid + ideal_len, sc, len(txt))

    # Search across top_desc_rows first for the most poetic vivid AI quote
    best_quote_pid: Optional[Any] = None
    best_quote_rank = (-1, -1.0, -1)
    for pid, _pt, ms, qs, narr in top_desc_rows[:60]:
        cn = clean_narrative(narr)
        if not cn or len(cn) < 10:
            continue
        vivid = 1 if not any(gp in cn for gp in generic_phrases) else 0
        ideal = 1 if 13 <= len(cn) <= 46 else 0
        rk = (vivid + ideal, float(ms or 0) + float(qs or 0), min(len(cn), 40))
        if rk > best_quote_rank:
            best_quote_rank = rk
            best_quote_pid = pid

    if best_quote_pid and best_quote_pid not in photo_desc_cache:
        candidate_pids.add(best_quote_pid)
    quote_card = (
        make_card(best_quote_pid)
        if best_quote_pid
        else max(masterpiece_cards, key=_quote_expressiveness, default=None)
    )
    quote_of_year = (
        quote_card.narrative
        if quote_card and quote_card.narrative
        else "日子走得很快，好在有这些照片，替你把去过的地方和见过的人都记了下来。"
    )

    craft_metrics = StoryCraftMetrics(
        cameraCount=len(camera_counter),
        topCameras=top_cameras,
        focalBuckets=focal_items,
        favoriteFocalLabel=fav_focal_label,
        masterpieces=masterpiece_cards,
        quoteOfTheYear=quote_of_year,
        quotePhoto=quote_card or (masterpiece_cards[0] if masterpiece_cards else None),
    )

    # 20. Synthesize Personalized Photography Persona & Share Studio
    persona_metrics = _synthesize_persona(
        year=year,
        nickname=nickname,
        overview=overview,
        rhythm=rhythm,
        circadian=circadian,
        spectrum=spectrum_metrics,
        subjects=subjects_metrics,
        footprints=footprints_metrics,
        journey=journey_metrics,
        companions=companions_metrics,
        poster_cards=make_cards(poster_pool_pids),
    )

    trajectory_metrics = curator.build_year_trajectory(
        monthly_raw_counts=dict(monthly_total_counts),
        home_city=home_city,
        city_coords_fallback=CITY_COORDS_FALLBACK,
        make_card_fn=make_card,
    )

    return AnnualStoryReport(
        year=year,
        reportSerial=report_serial,
        generatedAt=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        hasAnyPhotos=total_assets > 0,
        user=user_profile,
        overview=overview,
        bookends=bookends,
        rhythm=rhythm,
        circadian=circadian,
        seasons=seasons_metrics,
        spectrum=spectrum_metrics,
        subjects=subjects_metrics,
        footprints=footprints_metrics,
        trajectory=trajectory_metrics,
        journey=journey_metrics,
        companions=companions_metrics,
        highlights=highlights_metrics,
        craft=craft_metrics,
        persona=persona_metrics,
    )


def _synthesize_persona(
    *,
    year: int,
    nickname: str,
    overview: StoryOverviewMetrics,
    rhythm: StoryRhythmMetrics,
    circadian: StoryCircadianMetrics,
    spectrum: StorySpectrumMetrics,
    subjects: StorySubjectsMetrics,
    footprints: StoryFootprintsMetrics,
    journey: StoryJourneyMetrics,
    companions: StoryCompanionsMetrics,
    poster_cards: List[StoryPhotoCard],
) -> StoryPersonaMetrics:
    if overview.totalAssets == 0:
        return StoryPersonaMetrics(
            title="等待出发的记录者",
            archetypeCode=f"{year} 年度相册",
            rarity=f"{year} 年度相册卡片",
            summary=f"{year} 年还没有留下照片。随时去拍下第一张风景、第一顿美食或第一次出行吧。",
            keywords=["全新开始", "随时出发", "记录生活"],
            badges=[
                PersonaBadge(label="全新相册", detail=f"{year} 年还没有留下照片"),
                PersonaBadge(label="随时出发", detail="期待你拍下的第一张照片"),
            ],
            posterPhotos=[],
        )

    # Determine primary archetype from actual behavioral strengths
    if footprints.cityCount >= 6 or journey.totalMileageKm >= 3000:
        title = "爱在路上看风景的人"
        code = f"{year} 年度相册关键词"
        rarity = "年度旅行与生活记录者"
    elif companions.namedPeopleCount >= 2 and companions.totalFacePhotos >= 30:
        title = "把温柔留给身边人"
        code = f"{year} 年度相册关键词"
        rarity = "年度温暖陪伴记录者"
    elif subjects.petCount >= 50:
        title = "被毛孩子治愈的一年"
        code = f"{year} 年度相册关键词"
        rarity = "年度萌宠日常记录者"
    elif circadian.goldenHourCount >= max(20, overview.cameraPhotos * 0.22):
        title = "偏爱傍晚与日落的人"
        code = f"{year} 年度相册关键词"
        rarity = "年度温柔光影记录者"
    elif circadian.lateNightCount >= 15:
        title = "爱拍夜晚灯火的人"
        code = f"{year} 年度相册关键词"
        rarity = "年度城市夜色记录者"
    else:
        title = "认真记录日常的人"
        code = f"{year} 年度相册关键词"
        rarity = "年度美好生活记录者"

    tag_poetic_map = {
        "儿童": "记录孩子成长",
        "猫": "家有猫咪",
        "狗": "家有小狗",
        "宠物": "喜爱萌宠",
        "人像": "常拍家人朋友",
        "单人肖像": "常拍家人朋友",
        "自拍": "记录当下心情",
        "风景": "爱拍好风景",
        "开阔风景": "爱看山川湖海",
        "山": "喜欢爬山看景",
        "天空云彩": "爱抬头看云",
        "美食": "好好吃饭",
        "夜景": "喜欢城市夜色",
        "动物园场景": "喜欢小动物",
        "植物": "喜欢花草春天",
    }

    keywords: List[str] = []
    if spectrum.palette:
        keywords.append(f"年度色彩·{spectrum.palette[0].poeticName}")
    keywords.append(circadian.timePersona)
    if footprints.cityCount > 0:
        keywords.append(f"去过{footprints.cityCount}座城")
    if subjects.topTags:
        raw_top = subjects.topTags[0].name
        keywords.append(tag_poetic_map.get(raw_top, f"常拍{raw_top}"))
    if overview.livePhotos > 0:
        keywords.append("常拍实况照片")
    keywords = keywords[:5]

    parts = [f"这一年，{nickname}在 {rhythm.activeDays} 天里留下了 {overview.totalAssets:,} 张照片与视频。"]
    if footprints.cityCount > 1 and footprints.farthestCity:
        parts.append(f"你去过了 {footprints.cityCount} 座城市，最远到了 {footprints.farthestDistanceKm:,} 公里外的{footprints.farthestCity}；")
    elif footprints.homeCity:
        parts.append(f"你在{footprints.homeCity}的春夏秋冬里，拍下了许多平淡又温暖的日常；")
    if companions.topCompanions:
        parts.append(f"镜头里出现最多的人是「{companions.topCompanions[0].name}」，那些一起度过的日子都被好好留了下来。")
    elif spectrum.palette:
        parts.append(f"「{spectrum.palette[0].poeticName}」是你今年照片里出现最多的色彩。")

    badges: List[PersonaBadge] = [
        PersonaBadge(label="拍照天数", detail=f"全年有 {rhythm.activeDays} 天拍了照片"),
    ]
    if rhythm.longestStreakDays >= 3:
        badges.append(PersonaBadge(label="连续记录", detail=f"最长连续 {rhythm.longestStreakDays} 天都在拍照"))
    if footprints.cityCount >= 1:
        badges.append(PersonaBadge(label="走过的地方", detail=f"去过 {footprints.provinceCount} 个省份、{footprints.cityCount} 座城市"))
    if journey.totalMileageKm > 0:
        badges.append(PersonaBadge(label="出行总里程", detail=f"全年在路上走了 {journey.totalMileageKm:,} 公里"))
    if subjects.moonCount > 0:
        badges.append(PersonaBadge(label="拍过月亮", detail=f"今年有 {subjects.moonCount} 个夜晚拍了月亮"))
    if overview.livePhotos > 0:
        badges.append(PersonaBadge(label="实况照片", detail=f"拍下了 {overview.livePhotos} 张动态照片"))

    return StoryPersonaMetrics(
        title=title,
        archetypeCode=code,
        rarity=rarity,
        summary="".join(parts),
        keywords=keywords,
        badges=badges[:6],
        posterPhotos=poster_cards[:18],
    )
