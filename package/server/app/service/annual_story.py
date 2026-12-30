"""Build the 2026-style Annual Album Report directly from a user's library.

Every number, colour share, city coordinate and persona score is derived from the
owner's visible TrailSnap photos.  The module is deliberately self contained: it
only reads database rows through the ORM and never touches another user's data.
"""

from __future__ import annotations

import colorsys
import math
from collections import Counter
from itertools import islice, product, zip_longest
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import Date, and_, case, desc, func, or_
from sqlalchemy.orm import Session, joinedload, load_only

from app.core.config_manager import config_manager
from app.crud.face import group_album_identities
from app.db.models.face import Face, FaceIdentity
from app.db.models.image_score import PhotoAnalysis
from app.service import score_policy
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.photo_color import PhotoColor
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.db.models.trip import TrainTicket
from app.service.media_urls import thumbnail_url

try:  # Pillow ships with TrailSnap; keep the report usable if it is unavailable.
    from PIL import Image
except Exception:  # pragma: no cover - defensive import
    Image = None  # type: ignore

try:
    from app.service.storage import _get_storage_root
except Exception:  # pragma: no cover - defensive import
    _get_storage_root = None  # type: ignore


MONTH_NAMES = [
    "一月", "二月", "三月", "四月", "五月", "六月",
    "七月", "八月", "九月", "十月", "十一月", "十二月",
]
MONTH_EN = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

CITY_EN_MAP = {
    "舟山": "ZHOUSHAN", "金华": "JINHUA", "宁波": "NINGBO", "新乡": "XINXIANG",
    "衢州": "QUZHOU", "湖州": "HUZHOU", "长沙": "CHANGSHA", "西安": "XI'AN",
    "北京": "BEIJING", "上海": "SHANGHAI", "杭州": "HANGZHOU", "成都": "CHENGDU",
    "重庆": "CHONGQING", "广州": "GUANGZHOU", "深圳": "SHENZHEN", "厦门": "XIAMEN",
    "苏州": "SUZHOU", "南京": "NANJING", "武汉": "WUHAN", "青岛": "QINGDAO",
    "郑州": "ZHENGZHOU", "贵阳": "GUIYANG", "昆明": "KUNMING", "大理": "DALI",
    "丽江": "LIJIANG", "拉萨": "LHASA", "乌鲁木齐": "URUMQI", "三亚": "SANYA",
    "海口": "HAIKOU", "天津": "TIANJIN", "沈阳": "SHENYANG", "哈尔滨": "HARBIN",
    "大连": "DALIAN", "济南": "JINAN", "合肥": "HEFEI", "福州": "FUZHOU",
    "南昌": "NANCHANG", "太原": "TAIYUAN", "石家庄": "SHIJIAZHUANG", "兰州": "LANZHOU",
    "银川": "YINCHUAN", "西宁": "XINING", "呼和浩特": "HOHHOT", "南宁": "NANNING",
    "桂林": "GUILIN", "温州": "WENZHOU", "嘉兴": "JIAXING", "绍兴": "SHAOXING",
    "台州": "TAIZHOU", "丽水": "LISHUI", "香港": "HONG KONG", "澳门": "MACAU",
    "台北": "TAIPEI", "珠海": "ZHUHAI", "佛山": "FOSHAN", "东莞": "DONGGUAN",
    "无锡": "WUXI", "常州": "CHANGZHOU", "南通": "NANTONG", "徐州": "XUZHOU",
    "烟台": "YANTAI", "洛阳": "LUOYANG", "开封": "KAIFENG", "咸阳": "XIANYANG",
}

BAD_TAG_RE = re.compile(r"证件|证书|截图|票据|车票|机票|试卷|文档|文字|表格|二维码|名片|广告|海报")
WALL_BAD_RE = re.compile(r"证件|证书|车票|火车票|机票|截图|二维码|票务|自拍|身份证|护照|银行卡|收据|发票|试卷|文档|表格|文字|名片|广告|海报")
# Game UI / rendered illustrations are not "your year" even when the AI scores
# them highly; keep them out of the wall and the annual highlights.
GAME_UI_RE = re.compile(r"游戏|战绩|结算|排位|段位|皮肤|抽卡|开箱|对战|副本|装备|英雄|手游|电竞|胜率|MVP|奖励界面")
ILLUSTRATION_RE = re.compile(r"动漫|动画风格|插画|卡通|漫画|表情包|二次元")
# Narrative lead-ins ("看完…/看着…/照片展示了…") are not titles.
TITLE_LEAD_RE = re.compile(r"^(看完|看着|看到|望着|凝视|欣赏|感受|享受|回忆|心里|记录|这双|这张|照片展示|照片里|画面中|画面里|这是一张|图中|让人|令人|仿佛|不禁|忍不住)")
WALL_MAX = 100
WALL_POOL = 360
# Highlights (cover, collage, annual feature, gallery, swap candidates) are
# curated from a wider pool so one photo trip cannot fill the whole report.
HIGHLIGHT_CURATE_POOL = 500
HIGHLIGHT_ORDER_LIMIT = 48
# Finer than ``_wall_family``: keeps a single zoo outing from turning the
# annual contact sheet into a bird album.
HIGHLIGHT_SUBJECT_RULES = [
    ("bird", re.compile(r"鸟|鹦鹉|孔雀|鸭|鹅|猫头鹰|企鹅|飞禽|天鹅|白鹭|鹰|鹤")),
    ("wildlife", re.compile(r"熊猫|panda|熊|猴|猩猩|chimpanzee|鹿|大象|狮子|老虎|狼|长颈鹿|河马|袋鼠|羊驼|考拉")),
    ("pet", re.compile(r"宠物|幼犬|哈士奇|柯基|猫|狗|犬")),
    ("people", re.compile(r"人物|人像|儿童|孩子|女孩|男孩|新娘|新郎|婚纱|毕业|自拍|合影|朋友|聚会|情侣|女性|男性")),
    # Generic animal wording comes after people/pet so stale "动物园场景" tags
    # on a portrait do not turn a child into wildlife.
    ("wildlife", re.compile(r"动物园|动物(?!园)")),
    ("food", re.compile(r"美食|食物|餐桌|烤肉|烤串|火锅|菜肴|饭菜|早餐|午餐|晚餐|甜品|甜点|蛋糕|咖啡|水果|饮品|奶茶|面条|米饭|餐盘|餐具|料理")),
    ("moon", re.compile(r"月亮|满月|月夜")),
    ("scene", re.compile(r"风景|山水|开阔风景|自然|山|湖|海|雪|日出|日落|夕阳|天空|云|森林|草原|沙|瀑布|河|桥|港口|夜景|城市|建筑|街|花|植物|旅行|户外|露台|游乐场|摩天轮")),
]

def _subjects(tags: Iterable[str]) -> List[str]:
    """Compact, distinct display labels. Do not infer subjects from generated prose."""
    labels = {}
    for raw in tags:
        label = " ".join(raw.split()).lstrip("#").strip()
        if not 1 <= len(label) <= 16 or not any(c.isalpha() for c in label):
            continue
        if label.casefold() in {"其他", "其它", "未分类", "未知", "unknown", "other", "照片", "图片"}:
            continue
        if any(c in label for c in "<>@") or re.search(r"\d{7,}", label):
            continue
        labels.setdefault(label.casefold(), label)
    return list(labels.values())


def _annual_theme(photos: List[Dict[str, Any]], days: List[str]) -> Tuple[str, str, List[str]]:
    """Rank by distinct dates, never by the number of files in a burst."""
    dates = {}
    labels = {}
    for photo in photos:
        for label in _subjects(photo["tags"]):
            key = label.casefold()
            labels.setdefault(key, label)
            dates.setdefault(key, set()).add(photo["dateKey"])
    ranked = sorted(dates, key=lambda k: (-len(dates[k]), k))
    keywords = _distinct_tags([labels[k] for k in ranked], 6)
    for key in ranked:
        seen = dates[key]
        months = {d[:7] for d in seen}
        if len(seen) >= 5 and len(months) >= 3:
            subject = labels[key]
            line = f"有 {len(seen)} 天的照片带着这个标签，分布在 {len(months)} 个月里。"
            return subject, line, keywords

    start, end = (d[5:].replace("-", ".") for d in (days[0], days[-1]))
    if len(days) == 1:
        return "", f"相册里只有 {start} 这一天的照片。", keywords
    return "", f"从 {start} 到 {end}，有 {len(days)} 天留下了照片。", keywords


def _city_priority(photo: Dict[str, Any]) -> int:
    text = "/".join([photo.get("description") or "", *photo.get("tags", [])])
    if re.search(r"酒店房间|客房|宾馆|卧室|床铺|酒店内|双人床|大床|床品|床单|床头|房间内", text):
        return -1
    if re.search(r"地标|天际线|古镇|古城|街道|街景|山峰|海岸|湖面|江面|大桥|城墙|风光|风景区|外景|街边|街头|沿街", text):
        return 2
    return int(_highlight_subject(photo) == "scene")


CITY_STORY_MIN_PHOTOS = 5
BURST_DAY_THRESHOLD = 500
# Keep each ``IN (...)`` query comfortably below SQLite's variable limit
# (999 on older builds) so large libraries still build on local SQLite.
TAG_QUERY_CHUNK_SIZE = 500
MIN_REPORT_YEAR = 1970


def _fmt(n: float) -> str:
    return f"{int(round(n)):,}"


def _pad2(n: int) -> str:
    return f"{int(n):02d}"


def _round1(n: float) -> float:
    return round(float(n) * 10) / 10


def _clamp(n: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, n))


def _short_city(name: Optional[str]) -> str:
    if not name:
        return ""
    return re.sub(r"(市|省|特别行政区|自治区)$", "", str(name).strip())


def _parse_maybe_json(value: Any, fallback: Any) -> Any:
    if value is None:
        return fallback
    if isinstance(value, str):
        import json

        try:
            return json.loads(value)
        except Exception:
            return fallback
    return value


def _rgb(hex_color: str) -> Tuple[int, int, int]:
    s = hex_color.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


# Names describe colour ranges only. The swatch itself comes from the library.
_HUES = (
    ("红", "RED"), ("橙", "ORANGE"), ("黄", "YELLOW"), ("黄绿", "LIME"),
    ("绿", "GREEN"), ("青绿", "JADE"), ("青", "CYAN"), ("天蓝", "AZURE"),
    ("蓝", "BLUE"), ("紫", "VIOLET"), ("紫红", "MAGENTA"), ("粉", "PINK"),
)


def _color_band(rgb):
    hue, saturation, value = colorsys.rgb_to_hsv(*(v / 255 for v in rgb))
    if value < 0.21:
        return "墨黑", "INK", "night"
    if saturation < 0.17:
        if value > 0.86:
            return "柔白", "WHITE", "neutral"
        return "银灰", "GRAY", "neutral"
    index = int(hue * 12 + 0.5) % 12
    name, en = _HUES[index]
    if index == 0 and value > 0.8 and saturation < 0.55:
        name, en = _HUES[-1]
    return name, en, "warm" if index in (0, 1, 2, 10, 11) else "cool"


def _album_colors(photos):
    """One vote per image, divided between its extracted colours."""
    bands, image_shares, tones = {}, {}, Counter()
    for photo in photos:
        colors = photo["colors"]
        if not colors:
            continue
        weights = [c["ratio"] if math.isfinite(c["ratio"]) and c["ratio"] > 0 else 0 for c in colors]
        if not any(weights):
            weights = [1] * len(colors)
        total = sum(weights)
        shares = Counter()
        for color, weight in zip(colors, weights):
            if not weight:
                continue
            rgb = _rgb(color["hex"])
            name, key, tone = _color_band(rgb)
            share = weight / total
            band = bands.setdefault(key, {"name": name, "samples": Counter(), "weight": 0.0})
            band["samples"][rgb] += share
            band["weight"] += share
            shares[key] += share
            tones[tone] += share
        image_shares[photo["id"]] = shares

    # Keep a real sample nearest each band's weighted centre. Merge the
    # least common bands into their closest visible swatch for small screens.
    for band in bands.values():
        samples = band["samples"]
        center = [sum(rgb[i] * w for rgb, w in samples.items()) / band["weight"] for i in range(3)]
        band["rgb"] = min(samples, key=lambda rgb: (math.dist(rgb, center), rgb))
    keys = sorted(bands, key=lambda k: (-bands[k]["weight"], k))[:5]
    mapping = {key: min(keys, key=lambda k: math.dist(band["rgb"], bands[k]["rgb"])) for key, band in bands.items()}
    groups = {key: {"members": [], "dominant": [], "weight": 0.0} for key in keys}
    for photo in photos:
        shares = image_shares.get(photo["id"])
        if not shares:
            continue
        combined = Counter()
        for key, weight in shares.items():
            combined[mapping[key]] += weight
        for key, weight in combined.items():
            groups[key]["members"].append(photo)
            groups[key]["weight"] += weight
        groups[max(combined, key=combined.get)]["dominant"].append(photo)

    count = len(image_shares)
    for key, group in groups.items():
        rgb = bands[key]["rgb"]
        linear = [v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
        luminance = sum(v * w for v, w in zip(linear, (0.2126, 0.7152, 0.0722)))
        group.update(key=key.lower(), en=key, name=bands[key]["name"], hex="#%02X%02X%02X" % rgb,
                     fg="#000000" if luminance > 0.179 else "#FFFFFF", pct=group["weight"] * 100 / count)
    # Largest remainders keep rounded percentages non-negative and summing to 100.
    remaining = 100 - sum(int(g["pct"]) for g in groups.values())
    for i, group in enumerate(sorted(groups.values(), key=lambda g: -(g["pct"] % 1))):
        group["pct"] = int(group["pct"]) + int(i < remaining)
    return count, groups.values(), {tone: round(w * 100 / count) for tone, w in tones.items()}


def _count_by(items: Iterable[Any], key_fn) -> List[Tuple[Any, int]]:
    counts: Dict[Any, int] = {}
    for item in items:
        keys = key_fn(item)
        if not isinstance(keys, (list, tuple, set)):
            keys = [keys]
        for key in keys:
            if key is None or key == "":
                continue
            counts[key] = counts.get(key, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))


def _haversine(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    radius = 6371.0
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    d_lat = math.radians(b["lat"] - a["lat"])
    d_lng = math.radians(b["lng"] - a["lng"])
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(h)))


def _collect_tickets(ticket_rows: Iterable[Any]) -> List[Dict[str, Any]]:
    """Deduplicate companion / split-segment tickets so mileage is not inflated."""
    seen: set = set()
    tickets: List[Dict[str, Any]] = []
    for t in ticket_rows:
        try:
            km = float(t.total_mileage or 0)
        except (TypeError, ValueError):
            km = 0
        if not (0 < km < 20000):
            continue
        date = t.date_time.strftime("%Y-%m-%d") if t.date_time else ""
        key = (date, t.train_code or "", t.departure_station or "", t.arrival_station or "")
        if key in seen:
            continue
        seen.add(key)
        tickets.append({
            "code": t.train_code or "",
            "from": t.departure_station or "",
            "to": t.arrival_station or "",
            "km": km,
            "date": date,
        })
    tickets.sort(key=lambda t: (t["date"], t["code"]))
    return tickets


def available_years(db: Session, user_id: Any) -> List[int]:
    """Return descending years that have at least one visible photo for the user."""
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "sqlite":
        year_expr = func.strftime("%Y", Photo.photo_time)
    else:
        year_expr = func.extract("year", Photo.photo_time)
    rows = (
        db.query(year_expr)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False),
            Photo.is_public.is_(True),
            Photo.photo_time.isnot(None),
            Photo.file_type != FileType.video,
        )
        .distinct()
        .all()
    )
    years = set()
    max_year = datetime.now().year
    for (value,) in rows:
        try:
            parsed = int(float(value))
        except (TypeError, ValueError):
            continue
        if MIN_REPORT_YEAR <= parsed <= max_year:
            years.add(parsed)
    return sorted(years, reverse=True)


def _photo_tags(db: Session, user_id: Any, ids: Sequence[Any]) -> Dict[str, List[str]]:
    tags_map: Dict[str, List[str]] = {}
    for offset in range(0, len(ids), TAG_QUERY_CHUNK_SIZE):
        chunk = ids[offset:offset + TAG_QUERY_CHUNK_SIZE]
        tag_rows = (
            db.query(PhotoTagRelation.photo_id, PhotoTag.tag_name)
            .join(PhotoTag, PhotoTag.id == PhotoTagRelation.tag_id)
            .filter(
                PhotoTagRelation.photo_id.in_(chunk),
                PhotoTagRelation.is_deleted.is_(False),
                PhotoTag.is_deleted.is_(False),
                or_(PhotoTag.owner_id == user_id, PhotoTag.owner_id.is_(None)),
            )
            .all()
        )
        for photo_id, tag_name in tag_rows:
            name = (str(tag_name) if tag_name is not None else "").strip()
            if name:
                tags_map.setdefault(str(photo_id), []).append(name)

    return tags_map


def _load_photos(db: Session, user_id: Any, year: int) -> Tuple[List[Dict[str, Any]], int]:
    start = datetime(year, 1, 1)
    end = datetime(year + 1, 1, 1)
    rows = (
        db.query(Photo)
        .options(
            load_only(Photo.id, Photo.photo_time, Photo.width, Photo.height, Photo.file_type, Photo.image_type),
            joinedload(Photo.metadata_info).load_only(
                PhotoMetadata.city, PhotoMetadata.province, PhotoMetadata.latitude, PhotoMetadata.longitude,
                PhotoMetadata.make, PhotoMetadata.model, PhotoMetadata.shooting_params,
            ),
            joinedload(Photo.analysis).load_only(
                PhotoAnalysis.tags, PhotoAnalysis.description, PhotoAnalysis.narrative,
                PhotoAnalysis.quality_score, PhotoAnalysis.memory_score, PhotoAnalysis.pass_prob, PhotoAnalysis.reject_prob,
            ),
            joinedload(Photo.color_info).load_only(PhotoColor.dominant_colors),
        )
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False),
            Photo.is_public.is_(True),
            Photo.photo_time >= start,
            Photo.photo_time < end,
        )
        .all()
    )
    rows.sort(key=lambda p: (p.photo_time or start, str(p.id)))
    image_rows = [p for p in rows if p.file_type != FileType.video]
    videos = len(rows) - len(image_rows)

    tags_map = _photo_tags(db, user_id, [p.id for p in image_rows])
    photos: List[Dict[str, Any]] = []
    for photo in image_rows:
        meta = photo.metadata_info
        desc_row = photo.analysis
        color_row = photo.color_info
        dt = photo.photo_time or start
        city = (getattr(meta, "city", None) or "").strip()
        province = (getattr(meta, "province", None) or "").strip()
        lat = getattr(meta, "latitude", None) if meta else None
        lng = getattr(meta, "longitude", None) if meta else None
        try:
            lat = float(lat) if lat is not None else None
        except (TypeError, ValueError):
            lat = None
        try:
            lng = float(lng) if lng is not None else None
        except (TypeError, ValueError):
            lng = None
        tags: List[str] = []
        for t in tags_map.get(str(photo.id), []):
            if t not in tags:
                tags.append(t)
        desc_tags = _parse_maybe_json(getattr(desc_row, "tags", None), [])
        if isinstance(desc_tags, list):
            for t in desc_tags:
                if t and isinstance(t, (str, int, float)):
                    name = str(t).strip()
                    if name and name not in tags:
                        tags.append(name)
        colors_raw = _parse_maybe_json(getattr(color_row, "dominant_colors", None), [])
        colors: List[Dict[str, Any]] = []
        if isinstance(colors_raw, list):
            for c in colors_raw:
                if isinstance(c, dict) and re.fullmatch(r"#[0-9a-fA-F]{6}", str(c.get("hex", ""))):
                    try:
                        ratio = float(c.get("ratio") or 0)
                    except (TypeError, ValueError):
                        ratio = 0
                    colors.append({"hex": str(c["hex"]), "ratio": ratio})
        shooting_params = _parse_maybe_json(getattr(meta, "shooting_params", None), None) if meta else None
        if not isinstance(shooting_params, dict):
            shooting_params = None
        photos.append({
            "id": str(photo.id),
            "year": dt.year,
            "month": dt.month,
            "day": dt.day,
            "hour": dt.hour,
            "minute": dt.minute,
            "second": dt.second,
            "dateKey": dt.strftime("%Y-%m-%d"),
            "dateShort": dt.strftime("%m.%d"),
            "dateDot": dt.strftime("%Y.%m.%d"),
            "dateFull": dt.strftime("%Y.%m.%d / %H:%M:%S"),
            "fileType": photo.file_type.value if hasattr(photo.file_type, "value") else str(photo.file_type or "image"),
            "isScreenshot": bool(photo.image_type == ImageType.SCREENSHOT),
            "camera": photo.image_type == ImageType.CAMERA,
            "width": int(photo.width or 0),
            "height": int(photo.height or 0),
            "city": city,
            "province": province,
            "lat": lat,
            "lng": lng,
            "make": (getattr(meta, "make", None) or "").strip(),
            "model": (getattr(meta, "model", None) or "").strip(),
            "shootingParams": shooting_params,
            "description": (getattr(desc_row, "description", None) or "").strip(),
            "narrative": (getattr(desc_row, "narrative", None) or "").strip(),
            "pass_prob": getattr(desc_row, "pass_prob", None),
            "reject_prob": getattr(desc_row, "reject_prob", None),
            "quality": float(getattr(desc_row, "quality_score", None) or 0),
            "memory": float(getattr(desc_row, "memory_score", None) or 0),
            "tags": tags,
            "colors": colors,
        })
    return photos, videos


def _count_visible_photos(db: Session, user_id: Any) -> int:
    return (
        db.query(func.count(Photo.id))
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False),
            Photo.is_public.is_(True),
            Photo.file_type != FileType.video,
        )
        .scalar()
        or 0
    )


class _PhotoRenderer:
    """Builds presentation-ready photo assets backed by the thumbnail endpoint."""

    def __init__(self, user_id: Any):
        self.user_id = user_id

    def url(self, photo: Dict[str, Any]) -> str:
        return thumbnail_url(self.user_id, photo["id"], "medium")

    def alt(self, photo: Dict[str, Any]) -> str:
        city = _short_city(photo.get("city")) or "本地"
        return photo.get("description") or f"{city}相册照片"

    def asset(self, photo: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "src": self.url(photo),
            "width": photo.get("width") or 1200,
            "height": photo.get("height") or 900,
            "alt": self.alt(photo),
            "date": photo.get("dateShort") or "01.01",
            "dateShort": photo.get("dateShort") or "01.01",
            "dateDot": photo.get("dateDot") or "2026.01.01",
            "dateFull": photo.get("dateFull") or "",
        }


def _clean_line(text: Any) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    return cleaned.rstrip("。.；;，, ")


def _story_line(photo: Dict[str, Any]) -> str:
    """Prefer the short display narrative; fall back to the older caption."""
    return _clean_line(photo.get("narrative")) or _clean_line(photo.get("description"))


def _meaningful_clauses(text: str) -> List[str]:
    clauses = [c.strip() for c in re.split(r"[，。,.；;？?！!：:]", str(text or "")) if c.strip()]
    return [c for c in clauses if not TITLE_LEAD_RE.match(c)]


def _is_synthetic(photo: Dict[str, Any]) -> bool:
    """Game screenshots / rendered illustrations are excluded from highlights."""
    text = (photo.get("description") or "") + "/" + "/".join(photo.get("tags") or [])
    return bool(GAME_UI_RE.search(text) or ILLUSTRATION_RE.search(text))


def _is_memory_frame(photo: Dict[str, Any]) -> bool:
    """Skip UI captures, documents and graphics, even if imported as ordinary photos."""
    text = (photo.get("description") or "") + "/" + "/".join(photo.get("tags") or [])
    return not (
        photo.get("isScreenshot") or _is_synthetic(photo) or BAD_TAG_RE.search(text)
        or re.search(r"银行卡|信用卡|身份证|录取通知|护照|收据|界面|屏幕|聊天记录|验证码|水印|卡片|优惠券|卡号|储蓄卡|借记卡|银行|学号|校园卡|学生证|卡面|通知书|发票|凭证|账单|签名|考试|试题|通知单|登记表|条形码|PDF|投影仪|投影幕|投影布|幻灯片|演示文稿|会议投影|汇报现场|答辩现场|(?:PPT|ppt)|王者荣耀|小地图|血条|技能图标|对局截图", text)
    )


def _auto_title(photo: Dict[str, Any]) -> str:
    for source in (_story_line(photo), photo.get("description") or ""):
        clauses = _meaningful_clauses(source)
        if clauses:
            first = clauses[0]
            return first[:18] + "…" if len(first) > 18 else first
    tag = photo["tags"][0] if photo.get("tags") else ""
    city = _short_city(photo.get("city"))
    if tag and city:
        return f"{city}的{tag}"
    if tag:
        return f"{tag}的一帧"
    if city:
        return f"{city}的一帧"
    return f"{photo['month']} 月的一张照片"


def _short_desc(text: str, limit: int = 42) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) > limit:
        return cleaned[:limit] + "…"
    return cleaned


def _distinct_tags(tags: List[str], limit: int = 3) -> List[str]:
    picked: List[str] = []
    for raw in tags:
        tag = str(raw or "").strip()
        if not tag or any(tag in kept or kept in tag for kept in picked):
            continue
        picked.append(tag)
        if len(picked) >= limit:
            break
    return picked


def _wall_label(photo: Dict[str, Any]) -> str:
    for source in (photo.get("narrative") or "", photo.get("description") or ""):
        clauses = _meaningful_clauses(source)
        if clauses:
            first = clauses[0]
            return first[:12] + "…" if len(first) > 12 else first
    return f"{_short_city(photo.get('city')) or (photo['tags'][0] if photo['tags'] else '日常')}的一帧"


def _score_photo(photo: Dict[str, Any]) -> float:
    score = photo["memory"] * 0.55 + photo["quality"] * 0.35
    if photo["width"] >= 1400:
        score += 8
    aspect = photo["width"] / photo["height"] if photo["width"] and photo["height"] else 1.4
    score += (1 - min(1, abs(aspect - 1.45) / 1.5)) * 6
    if any(re.search(r"风景|旅行|自然|建筑|宠物|动物|美食|月亮|滑雪|夜景", t) for t in photo["tags"]):
        score += 8
    if any(BAD_TAG_RE.search(t) for t in photo["tags"]):
        score -= 80
    if photo["width"] and photo["height"] and min(photo["width"], photo["height"]) < 500:
        score -= 20
    return score


def _wall_family(photo: Dict[str, Any]) -> str:
    text = "/".join(photo.get("tags") or []) + "/" + (photo.get("description") or "")
    if re.search(r"宠物|动物|猫咪|狗|猫|鸟|熊猫|哈士奇", text):
        return "life"
    if re.search(r"美食|食物|聚餐|烤串|餐桌|菜", text):
        return "food"
    if re.search(r"人物|孩子|朋友|家庭|女孩|并肩|合影", text):
        return "people"
    if re.search(r"月亮|夜晚|夜景|月夜", text) and not re.search(r"风景|旅行", "/".join(photo.get("tags") or [])):
        return "moon"
    if re.search(r"风景|旅行|自然|建筑|桥梁|城市|滑雪|运动|天空|夕阳|雕像", text):
        return "scene"
    return "other"


def _wall_ratio(width: int, height: int) -> str:
    aspect = width / height if width and height else 1.33
    if aspect >= 1.28:
        return "wide"
    if aspect >= 0.95:
        return "square"
    if aspect >= 0.72:
        return "portrait"
    return "tall"


def _feature_payload(photo: Dict[str, Any], renderer: "_PhotoRenderer", n: int) -> Dict[str, Any]:
    """Presentation-ready annual-photo object; reused for swap candidates."""
    sp = photo.get("shootingParams") or {}
    exif_chips: List[str] = []
    if isinstance(sp, dict):
        try:
            if sp.get("focal_length_35mm") not in (None, ""):
                exif_chips.append(f"{round(float(sp['focal_length_35mm']))}mm")
        except (TypeError, ValueError):
            pass
        try:
            if sp.get("f_number") not in (None, ""):
                exif_chips.append(f"f/{float(sp['f_number']):.1f}")
        except (TypeError, ValueError):
            pass
        try:
            if sp.get("exposure_time") not in (None, ""):
                et = float(sp["exposure_time"])
                exif_chips.append(f"1/{round(1 / et)}s" if et < 1 else f"{et:g}s")
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        try:
            if sp.get("iso") not in (None, ""):
                exif_chips.append(f"ISO {round(float(sp['iso']))}")
        except (TypeError, ValueError):
            pass
    width, height = photo["width"], photo["height"]
    aspect = width / height if width and height else 0
    aspect_label = f"{_round1(aspect)}:1" if aspect > 1.15 else (f"1:{_round1(1 / aspect)}" if 0 < aspect < 0.87 else "1:1")
    if not exif_chips:
        exif_chips = [f"{width}×{height}", aspect_label]
    title = _auto_title(photo)
    city = _short_city(photo.get("city"))
    a = renderer.asset(photo)
    return {
        "id": photo["id"],
        "src": a["src"], "width": a["width"], "height": a["height"],
        "alt": a["alt"], "dateDot": photo["dateDot"], "dateFull": photo["dateFull"],
        "code": f"FRAME {photo['id'][:4].upper()}",
        "title": title,
        "titleHtml": title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        "desc": _story_line(photo) or "",
        "captionLeft": " · ".join(filter(None, [photo.get("model"), f"{width} × {height}" if width and height else ""])),
        "captionRight": city,
        "dateLine": f"{photo['dateDot']} / {_pad2(photo['hour'])}:{_pad2(photo['minute'])}" + (f" / {city}" if city else ""),
        "exif": exif_chips[:5],
        "foot": [
            f"拍下于 <b>{photo['dateDot']}</b>",
            "入选 <b>年度精选</b>",
            f"来自 <b>{_fmt(n)}</b> 张照片",
        ],
        "note": "、".join(photo["tags"][:3]),
    }


def _norm_text(text: str) -> str:
    return re.sub(r"[\s，。,.；;？?！!、：:]", "", str(text or ""))


def _text_sim(a: str, b: str) -> float:
    def grams(s: str) -> set:
        return {s[i:i + 2] for i in range(max(0, len(s) - 1))}

    ga, gb = grams(_norm_text(a)), grams(_norm_text(b))
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / min(len(ga), len(gb))


class _WallFingerprint:
    """Tiny dHash + 3x3 colour fingerprint read from the existing small thumbnail."""

    def __init__(self, db: Session, user_id: Any):
        self.db = db
        self.user_id = user_id
        self.root = None
        self.cache: Dict[str, Optional[Dict[str, Any]]] = {}
        if _get_storage_root is not None and Image is not None:
            try:
                self.root = os.path.join(str(_get_storage_root(user_id, db)), "thumbnails")
            except Exception:
                self.root = None

    def get(self, photo: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        pid = photo["id"]
        if pid in self.cache:
            return self.cache[pid]
        fp = None
        if self.root and Image is not None:
            compact = pid.replace("-", "")
            base = os.path.join(self.root, compact[:2], compact[2:4])
            candidates = [
                os.path.join(base, f"{compact}-thumb.webp"),
                os.path.join(base, f"{compact}-thumb.jpg"),
                os.path.join(base, f"{compact}.webp"),
                os.path.join(base, f"{compact}.jpg"),
            ]
            path = next((p for p in candidates if os.path.isfile(p)), None)
            if path:
                try:
                    with Image.open(path) as img:
                        rgb_img = img.convert("RGB")
                        gray = rgb_img.convert("L").resize((9, 8))
                        bits = 0
                        for y in range(8):
                            for x in range(8):
                                bits <<= 1
                                if gray.getpixel((x, y)) > gray.getpixel((x + 1, y)):
                                    bits |= 1
                        tiny = list(rgb_img.resize((3, 3)).getdata())
                        fp = {"bits": bits, "rgb": [c for px in tiny for c in px]}
                except Exception:
                    fp = None
        self.cache[pid] = fp
        return fp


def _sim_reason(a: Dict[str, Any], b: Dict[str, Any], fp_a: Optional[Dict[str, Any]], fp_b: Optional[Dict[str, Any]]) -> str:
    if fp_a and fp_b:
        hamming = (fp_a["bits"] ^ fp_b["bits"]).bit_count()
        if hamming <= 12:
            return "画面几乎重复"
        if hamming > 26:
            return ""
        rgb_diff = sum(abs(x - y) for x, y in zip(fp_a["rgb"], fp_b["rgb"])) / max(1, len(fp_a["rgb"]))
        if hamming <= 20 and rgb_diff <= 12:
            return "构图与色调近似"
        if hamming <= 22 and rgb_diff <= 8:
            return "色调近似"
        if rgb_diff > 24:
            return ""
    if _wall_family(a) != _wall_family(b):
        return ""
    desc_a, desc_b = a.get("description") or "", b.get("description") or ""
    if fp_a and fp_b:
        if _text_sim(desc_a, desc_b) >= .55:
            return "同一主体连拍"
    elif (a.get("city") == b.get("city") and min(len(desc_a), len(desc_b)) >= 12
          and _text_sim(desc_a, desc_b) >= .9):
        return "同一场景描述高度相似"
    return ""


def _pick_wall(photos: List[Dict[str, Any]], fp: _WallFingerprint) -> List[Dict[str, Any]]:
    pool = []
    backups = {}
    for p in photos:
        if not _is_memory_frame(p):
            continue
        text = "/".join([p.get("description") or "", p.get("narrative") or "", *p.get("tags", [])])
        if WALL_BAD_RE.search(text) or re.search(r"幻灯片|演示文稿|投影屏|蓝底照片|证件|PPT|招聘|宣传单", text):
            continue
        if p["width"] < 600 or p["height"] < 400:
            continue
        if score_policy.preferred(p["quality"], p["memory"], p.get("pass_prob"), p.get("reject_prob")):
            pool.append(p)
        else:
            backups.setdefault(p["month"], []).append(p)
    # Preserve the content filters even when a month has no scored images.
    scored = {p["month"] for p in pool}
    for month, group in backups.items():
        if month not in scored:
            pool.extend(group)

    # Keep unclassified imports available for libraries without recognition results.
    known = [p for p in pool if p.get("camera") or p.get("description") or p.get("tags")]
    if len({p["dateKey"] for p in known}) >= WALL_MAX:
        pool = known

    # Rank days before bursts so that a busy day cannot exhaust the candidate budget.
    monthly = {}
    day_rank = Counter()
    for photo in sorted(pool, key=lambda p: (-p["quality"] * 0.45 - p["memory"] * 0.55, p["dateFull"], p["id"])):
        day = photo["dateKey"]
        monthly.setdefault(photo["month"], []).append((day_rank[day], photo))
        day_rank[day] += 1
    for month, entries in monthly.items():
        monthly[month] = [p for _, p in sorted(entries, key=lambda entry: entry[0])]
    rounds = zip_longest(*(monthly[m] for m in sorted(monthly)))
    ranked = list(islice((p for group in rounds for p in group if p), WALL_POOL))

    chosen: List[Dict[str, Any]] = []
    days = set()
    months = set()
    subjects = Counter()
    # Cover each available month first. Later passes may relax the subject
    # preference, never the day limit or the visual duplicate check.
    for pass_no in range(3):
        for photo in ranked:
            if len(chosen) >= WALL_MAX:
                return chosen
            if photo["dateKey"] in days or (pass_no == 0 and photo["month"] in months):
                continue
            subject = _highlight_subject(photo)
            if pass_no == 1 and subjects[subject] >= WALL_MAX // 5:
                continue
            fingerprint = fp.get(photo)
            if any(_sim_reason(c, photo, fp.get(c), fingerprint) for c in chosen):
                continue
            chosen.append(photo)
            days.add(photo["dateKey"])
            months.add(photo["month"])
            subjects[subject] += 1
    return chosen


def _highlight_subject(photo: Dict[str, Any]) -> str:
    """Coarse subject bucket for the annual highlights (bird / pet / people / ...)."""
    text = "/".join(photo.get("tags") or []) + "/" + (photo.get("description") or "")
    for key, pattern in HIGHLIGHT_SUBJECT_RULES:
        if pattern.search(text):
            return key
    return "other"


def _is_visual_twin(a: Dict[str, Any], fa: Optional[Dict[str, Any]], fb: Optional[Dict[str, Any]]) -> bool:
    """Near-identical frames (same capture / re-exported copy), even across days."""
    if not fa or not fb:
        return False
    hamming = bin(fa["bits"] ^ fb["bits"]).count("1")
    if hamming <= 12:
        return True
    if hamming <= 20:
        rgb_diff = sum(abs(x - y) for x, y in zip(fa["rgb"], fb["rgb"])) / max(1, len(fa["rgb"]))
        return rgb_diff <= 12
    return False


def _curate_highlights(
    ranked: List[Dict[str, Any]],
    fp: "Optional[_WallFingerprint]" = None,
) -> List[Dict[str, Any]]:
    """Turn the raw score order into a varied shortlist for the annual story.

    Raw AI scores saturate during trips/outings, and ties fall back to date/id,
    so plain ``ranked[:14]`` is just the first afternoon of a single zoo visit.
    Here we:
      1. drop near-identical frames (same picture, even if dated differently);
      2. pick round-robin across months so every season gets a turn;
      3. cap each day, each subject bucket and each month, then relax the caps
         only if the library is too thin to fill the shortlist;
      4. avoid placing the same subject twice in a row, so the cover, collage,
         feature and gallery never open on a wall of birds.
    """
    if not ranked:
        return []
    unique: List[Dict[str, Any]] = []
    for p in ranked[:HIGHLIGHT_CURATE_POOL]:
        f = fp.get(p) if fp else None
        if any(_is_visual_twin(p, f, fp.get(q) if fp else None) for q in unique):
            continue
        unique.append(p)

    by_month: Dict[int, List[Dict[str, Any]]] = {}
    for p in unique:  # already in score order
        by_month.setdefault(p["month"], []).append(p)
    month_order = sorted(by_month, key=lambda m: (-_score_photo(by_month[m][0]), m))

    chosen: List[Dict[str, Any]] = []
    chosen_ids: set = set()
    day_count: Dict[str, int] = {}
    subject_count: Dict[str, int] = {}
    month_count: Dict[int, int] = {}
    last_subject: Optional[str] = None

    # (max per day, max per subject bucket, max per month) — strictest first.
    # Deliberately stops before becoming unbounded: if a library cannot fill a
    # varied shortlist, fewer candidates is better than ten birds in a row.
    tiers = [(1, 2, 2), (1, 3, 3), (2, 4, 4), (2, 6, 5)]
    for day_cap, subject_cap, month_cap in tiers:
        while len(chosen) < HIGHLIGHT_ORDER_LIMIT:
            progressed = False
            for month in month_order:
                if len(chosen) >= HIGHLIGHT_ORDER_LIMIT:
                    break
                if month_count.get(month, 0) >= month_cap:
                    continue
                picked: Optional[Dict[str, Any]] = None
                # Prefer a different subject than the previous pick, but fall
                # back to the same one when a thin month has nothing else.
                for avoid_repeat in (True, False):
                    for p in by_month[month]:
                        if p["id"] in chosen_ids:
                            continue
                        if day_count.get(p["dateKey"], 0) >= day_cap:
                            continue
                        subject = _highlight_subject(p)
                        if subject_count.get(subject, 0) >= subject_cap:
                            continue
                        if avoid_repeat and subject == last_subject:
                            continue
                        picked = p
                        break
                    if picked is not None:
                        break
                if picked is None:
                    continue
                subject = _highlight_subject(picked)
                chosen.append(picked)
                chosen_ids.add(picked["id"])
                day_count[picked["dateKey"]] = day_count.get(picked["dateKey"], 0) + 1
                subject_count[subject] = subject_count.get(subject, 0) + 1
                month_count[month] = month_count.get(month, 0) + 1
                last_subject = subject
                progressed = True
            if not progressed:
                break
    return chosen


def _wall_payload(
    db: Session,
    user_id: Any,
    year: int,
    photos: List[Dict[str, Any]],
    total_images: int,
) -> Dict[str, Any]:
    """Presentation payload for the entrance photo wall."""
    wall_fp = _WallFingerprint(db, user_id)
    wall_chosen = sorted(_pick_wall(photos, wall_fp), key=lambda p: (p["dateFull"], p["id"]))
    renderer = _PhotoRenderer(user_id)
    items = []
    for i, p in enumerate(wall_chosen):
        a = renderer.asset(p)
        items.append({
            "src": a["src"], "width": a["width"], "height": a["height"], "alt": a["alt"],
            "date": a["dateShort"], "dateShort": a["dateShort"], "dateDot": a["dateDot"],
            "no": _pad2(i + 1),
            "sub": _short_city(p.get("city")) or (p["tags"][0] if p["tags"] else "日常"),
            "label": _wall_label(p),
            "ratio": _wall_ratio(a["width"], a["height"]),
        })
    sub = (
        f"从这一年的照片里，挑出了 {len(items)} 张最想给你看的"
        if items else "这一年还没有照片"
    )
    return {
        "kicker": f"TRAILSNAP ANNUAL WALL / {year}",
        "total": _fmt(total_images),
        "count": len(items),
        "sub": sub,
        "items": items,
    }


def _wall_row_to_photo(row: Any, start: datetime) -> Dict[str, Any]:
    """Convert a lightweight wall query row into the dict shape ``_pick_wall`` expects."""
    pid, photo_time, width, height, city, description, narrative, tags_raw, quality, memory, image_type, *probabilities = row
    dt = photo_time or start
    tags: List[str] = []
    for t in _parse_maybe_json(tags_raw, []):
        if t and not isinstance(t, (dict, list)):
            name = str(t).strip()
            if name and name not in tags:
                tags.append(name)
    return {
        "id": str(pid),
        "year": dt.year, "month": dt.month, "day": dt.day,
        "hour": dt.hour, "minute": dt.minute, "second": dt.second,
        "dateKey": dt.strftime("%Y-%m-%d"),
        "dateShort": dt.strftime("%m.%d"),
        "dateDot": dt.strftime("%Y.%m.%d"),
        "dateFull": dt.strftime("%Y.%m.%d / %H:%M:%S"),
        "fileType": "image",
        "isScreenshot": False, "camera": image_type == ImageType.CAMERA,
        "width": int(width or 0),
        "height": int(height or 0),
        "city": (city or "").strip(),
        "province": "",
        "description": (description or "").strip(),
        "narrative": (narrative or "").strip(),
        "pass_prob": probabilities[0] if probabilities else None,
        "reject_prob": probabilities[1] if probabilities else None,
        "quality": float(quality or 0),
        "memory": float(memory or 0),
        "tags": tags,
    }


def build_annual_wall(db: Session, user_id: Any, year: int) -> Optional[Dict[str, Any]]:
    """Fast path for the entrance wall: only a few columns, never the whole story."""
    start = datetime(year, 1, 1)
    end = datetime(year + 1, 1, 1)
    base_filters = [
        Photo.owner_id == user_id,
        Photo.is_deleted.is_(False),
        Photo.is_public.is_(True),
        Photo.photo_time >= start,
        Photo.photo_time < end,
        Photo.file_type != FileType.video,
    ]
    total_images = int(db.query(func.count(Photo.id)).filter(*base_filters).scalar() or 0)
    if total_images <= 0:
        return None

    quality = PhotoAnalysis.quality_score
    memory = PhotoAnalysis.memory_score
    score_expr = func.coalesce(quality, 0.0) * 0.45 + func.coalesce(memory, 0.0) * 0.55
    columns = [
        Photo.id, Photo.photo_time, Photo.width, Photo.height,
        PhotoMetadata.city, PhotoAnalysis.description, PhotoAnalysis.narrative,
        PhotoAnalysis.tags, quality, memory, Photo.image_type, PhotoAnalysis.pass_prob, PhotoAnalysis.reject_prob,
    ]
    base = (
        db.query(*columns)
        .outerjoin(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
        .outerjoin(PhotoAnalysis, PhotoAnalysis.photo_id == Photo.id)
        .filter(*base_filters)
    )
    preferred = and_(
        Photo.width >= 600, Photo.height >= 400,
        score_policy.preferred_sql(PhotoAnalysis),
    )
    month_rank = func.row_number().over(
        partition_by=func.extract("month", Photo.photo_time),
        order_by=[case((preferred, 0), (Photo.image_type == ImageType.CAMERA, 1), else_=2),
                  desc(score_expr), Photo.photo_time, Photo.id],
    )
    rows = (
        base.filter(or_(Photo.image_type.is_(None), Photo.image_type != ImageType.SCREENSHOT))
        .order_by(month_rank, Photo.photo_time, Photo.id)
        .limit(WALL_POOL * 2)
        .all()
    )
    photos = [_wall_row_to_photo(r, start) for r in rows]

    tag_names = _photo_tags(db, user_id, [row[0] for row in rows])
    for photo in photos:
        for tag in tag_names.get(photo["id"], []):
            if tag not in photo["tags"]:
                photo["tags"].append(tag)

    wall = _wall_payload(db, user_id, year, photos, total_images)
    return {"year": year, "wall": wall}


_PERSON_PLACEHOLDER_NAMES = {"未命名", "未知", "无名", "人物", "陌生人", "未识别", "unknown"}


def _people_chapters(db: Session, user_id: Any, year: int, photos, renderer):
    """Only an explicit self tag establishes who the viewer is."""
    identities = db.query(
        FaceIdentity.id, FaceIdentity.identity_name, FaceIdentity.tags
    ).filter(
        FaceIdentity.owner_id == user_id, FaceIdentity.is_deleted.is_(False),
        FaceIdentity.is_hidden.is_(False),
    ).all()
    names = {iid: (name or "").strip() for iid, name, _ in identities}
    own = {iid for iid, _, tags in identities if "自己" in (tags or [])}
    rows = db.query(Face.photo_id, Face.face_identity_id).join(Photo, Face.photo_id == Photo.id).filter(
        Photo.owner_id == user_id, Photo.is_public.is_(True), Photo.is_deleted.is_(False),
        Photo.photo_time >= datetime(year, 1, 1), Photo.photo_time < datetime(year + 1, 1, 1),
        Face.is_deleted.is_(False),
    )
    faces = {}
    for pid, iid in rows:
        faces.setdefault(str(pid), []).append(iid)
    threshold = config_manager.get_user_config(user_id, db).ai.face_recognition_min_photos
    eligible = group_album_identities(db, threshold, user_id) if len(names) >= 2 else {}
    mine, groups = [], {}
    for photo in photos:
        ids = faces.get(photo["id"], [])
        if not ids or any(i is not None and i not in names for i in ids):
            continue
        if own.intersection(ids):
            mine.append(photo)
        members = frozenset(eligible.keys() & set(ids))
        if len(members) < 2 or (own and not own.intersection(members)):
            continue
        groups.setdefault(members, []).append(photo)

    def chapter(name, items, portrait=False):
        # Prefer solo portraits / two-person pictures and avoid repeated bursts.
        def rank(p):
            return (len(faces[p["id"]]) != (1 if portrait else 2), -_score_photo(p), p["id"])
        ranked = sorted(items, key=rank)
        daily = {}
        for photo in ranked:
            daily.setdefault(photo["dateKey"], photo)
        picks = list(daily.values())
        if portrait:
            ordered = sorted(daily)
            indices = sorted({0, len(ordered) // 2, len(ordered) - 1})
            picks = [daily[ordered[i]] for i in indices]
        elif len(picks) < 4:
            picks.extend(p for p in ranked if daily[p["dateKey"]] is not p)
        cities = sorted({_short_city(p["city"]) for p in items if p.get("city")})
        return {
            "name": name, "photoCount": len(items), "days": len(daily), "cityCount": len(cities),
            "cities": cities[:4], "cover": renderer.asset(picks[0]),
            "gallery": [renderer.asset(p) for p in picks[1:4]], "lede": "", "lines": [],
        }

    def group_name(members):
        labels = sorted(names[i] for i in members - own)
        if any(not label or label.lower() in _PERSON_PLACEHOLDER_NAMES for label in labels):
            return ""
        return "、".join(labels)

    ordered_groups = sorted(groups, key=lambda members: (
        -len({p["dateKey"] for p in groups[members]}), -len(groups[members]),
        group_name(members), sorted(map(str, members))
    ))
    companions = [chapter(group_name(members), groups[members]) for members in ordered_groups]
    return {
        "person": chapter("我", mine, portrait=True) if mine else None,
        "companions": companions,
    }


def build_annual_story(db: Session, user_id: Any, year: int) -> Optional[Dict[str, Any]]:
    """Assemble the complete annual story payload for one user and year."""
    photos, videos = _load_photos(db, user_id, year)
    if not photos:
        return None
    n = len(photos)
    total_photos_all = _count_visible_photos(db, user_id)
    renderer = _PhotoRenderer(user_id)

    memory_frames = [p for p in photos if _is_memory_frame(p)]
    if not memory_frames:
        return None
    top_tags_all = _count_by(memory_frames, lambda p: p["tags"])
    top_tags = [t for t, _ in top_tags_all]

    # ---------- months & rhythm ----------
    months = []
    for i in range(1, 13):
        count = sum(1 for p in photos if p["month"] == i)
        months.append({"m": i, "count": count, "name": MONTH_NAMES[i - 1], "note": ""})
    month_total = sum(m["count"] for m in months) or 1
    ranked_months = sorted(months, key=lambda m: (-m["count"], m["m"]))
    peak = ranked_months[0]
    peak_idx = peak["m"] - 1
    peak_count = peak["count"]
    peak_share = _round1(peak_count / month_total * 100) if peak_count else 0
    max_month_count = max(1, max(m["count"] for m in months))
    chart_max = max(5, math.ceil(max_month_count * 1.15 / 10) * 10)

    for idx, month in enumerate(months):
        pct = _round1(month["count"] / month_total * 100)
        if month["count"] == 0:
            month["note"] = "这个月没拍照片"
        elif idx == peak_idx:
            month["note"] = f"全年最多，拍了 {_fmt(month['count'])} 张，占 {pct}%"
        else:
            month["note"] = f"拍了 {_fmt(month['count'])} 张，占全年 {pct}%"
        month["pct"] = pct
    peak_note = (
        f"{peak['name']}拍了 {_fmt(peak_count)} 张，占全年的 {peak_share}%"
        if peak_count else "这一年还没有照片"
    )

    hour_counts = [0] * 24
    for p in photos:
        hour_counts[p["hour"]] += 1
    peak_hour = max(range(24), key=lambda h: (hour_counts[h], -h))
    peak_hour_count = hour_counts[peak_hour]
    peak_hour_share = _round1(peak_hour_count / n * 100)
    day_counts = _count_by(photos, lambda p: p["dateKey"])
    busiest_day, busiest_count = day_counts[0] if day_counts else (photos[0]["dateKey"], 1)
    busiest_display = busiest_day[5:].replace("-", ".")
    calendar_days = sorted({p["dateKey"] for p in photos})
    weekend_count = sum(1 for p in photos if datetime(p["year"], p["month"], p["day"]).weekday() >= 5)
    weekend_pct = _round1(weekend_count / n * 100)

    # One representative per time window, in chronological order.
    day_picks = {}
    for photo in memory_frames:
        if photo["dateKey"] == busiest_day:
            window = photo["hour"] // 3
            if window not in day_picks or _score_photo(photo) > _score_photo(day_picks[window]):
                day_picks[window] = photo

    # ---------- tickets / cities / distance ----------
    start = datetime(year, 1, 1)
    end = datetime(year + 1, 1, 1)
    ticket_rows = (
        db.query(TrainTicket)
        .filter(
            TrainTicket.owner_id == user_id,
            TrainTicket.date_time >= start,
            TrainTicket.date_time < end,
        )
        .all()
    )
    tickets = _collect_tickets(ticket_rows)
    ticket_km = int(round(sum(t["km"] for t in tickets)))

    city_groups: Dict[str, List[Dict[str, Any]]] = {}
    for p in photos:
        if p["city"]:
            city_groups.setdefault(p["city"], []).append(p)
    city_list: List[Dict[str, Any]] = []
    for name, sub in city_groups.items():
        geo = [p for p in sub if p["lat"] is not None and p["lng"] is not None]
        if not geo:
            continue
        lat = sum(p["lat"] for p in geo) / len(geo)
        lng = sum(p["lng"] for p in geo) / len(geo)
        raw_tags = [t for t, _ in _count_by(sub, lambda p: p["tags"])[:8]]
        tags = _distinct_tags(raw_tags, 3)
        days = len({p["dateKey"] for p in sub})
        first_date = min(p["dateKey"] for p in sub)
        short = _short_city(name)
        candidates = [p for p in sub if _is_memory_frame(p)]
        # City prints favor recognizable places over indoor portraits or pets.
        cover_p = max(candidates, key=lambda p: (_city_priority(p), _score_photo(p), p["dateDot"]), default=None)
        city_list.append({
            "id": short, "name": short, "rawName": name, "province": sub[0].get("province") or "",
            "en": CITY_EN_MAP.get(short) or CITY_EN_MAP.get(name) or "CITY",
            "lat": lat, "lng": lng, "photos": len(sub), "days": days, "tags": tags,
            "firstDate": first_date[5:].replace("-", "."),
            "passing": len(sub) < CITY_STORY_MIN_PHOTOS,
            "share": _round1(len(sub) / n * 100),
            "cover": renderer.asset(cover_p) if cover_p else None,
            "alternates": [renderer.asset(p) for p in sorted(
                (p for p in candidates if p is not cover_p), key=_score_photo, reverse=True
            )[:4]],
        })
    located_count = sum(c["photos"] for c in city_list)
    unlocated = n - located_count
    real_city_count = len(city_list)
    if not city_list:
        city_list.append({
            "id": "unknown", "name": "未标注", "rawName": "", "province": "", "en": "UNKNOWN",
            "lat": 35.0, "lng": 105.0, "photos": n,
            "days": len({p["dateKey"] for p in photos}),
            "tags": top_tags[:3], "firstDate": "", "passing": False, "share": 100.0,
        })
    # Insertion order follows the first timestamp, including stops on the same date.
    route = [c["id"] for c in city_list if c["id"] != "unknown"]
    city_list.sort(key=lambda c: (-c["photos"], c["name"]))

    lats = [c["lat"] for c in city_list]
    lngs = [c["lng"] for c in city_list]
    min_lat, max_lat = min(lats), max(lats)
    # Leave the largest empty longitude gap outside the poster (e.g. Pacific trips).
    ordered = sorted(lngs)
    gaps = [b - a for a, b in zip(ordered, [*ordered[1:], ordered[0] + 360])]
    west_edge = ordered[(gaps.index(max(gaps)) + 1) % len(ordered)]

    def project_lng(lng):
        return lng if lng >= west_edge else lng + 360

    min_lng, max_lng = west_edge, max(map(project_lng, lngs))
    # Use one scale for both axes. Display labels may move, geographic points may not.
    mid_lat = (min_lat + max_lat) / 2
    mid_lng = (min_lng + max_lng) / 2
    aspect = max(0.01, math.cos(math.radians(mid_lat)))
    scale = min(820 / max(0.01, (max_lng - min_lng) * aspect), 440 / max(0.01, max_lat - min_lat))
    for idx, c in enumerate(city_list):
        c["x"] = round(500 + (project_lng(c["lng"]) - mid_lng) * aspect * scale, 2)
        c["y"] = round(310 - (c["lat"] - mid_lat) * scale, 2)
        if c["x"] >= 845:
            c["pos"] = "left"
        elif c["x"] <= 155:
            c["pos"] = "right"
        elif c["y"] <= 145:
            c["pos"] = "bottom"
        else:
            c["pos"] = "top"
        c["lx"] = 0
        c["ly"] = 0
        c["major"] = idx < 3
        c["coord"] = f"{abs(c['lat']):.2f}°{'N' if c['lat'] >= 0 else 'S'} / {abs(c['lng']):.2f}°{'E' if c['lng'] >= 0 else 'W'}" if real_city_count else ""
        tag_txt = "、".join(c["tags"]) if c["tags"] else "日常"
        if c["id"] == "unknown" and not real_city_count:
            c["note"] = f"这一年拍了 {_fmt(n)} 张照片，还没有记下拍摄地点"
        elif c.get("passing"):
            c["note"] = f"在{c['name']}留下了 {_fmt(c['photos'])} 张照片"
        else:
            c["note"] = f"在{c['name']}，镜头里常出现{tag_txt}"

    by_id = {c["id"]: c for c in city_list}
    default_city = city_list[0]
    # Only cities with enough photos anchor the narrative and the four extremes;
    # a single geotagged frame should not redefine "from X to Y".
    anchored = [c for c in city_list if not c.get("passing") and c["id"] != "unknown"] or city_list
    north = sorted(anchored, key=lambda c: -c["lat"])[0]
    south = sorted(anchored, key=lambda c: c["lat"])[0]
    west = sorted(anchored, key=lambda c: c["lng"])[0]
    east = sorted(anchored, key=lambda c: -c["lng"])[0]

    route_km = 0.0
    for i in range(1, len(route)):
        a, b = by_id.get(route[i - 1]), by_id.get(route[i])
        if a and b:
            route_km += _haversine(a, b)
    distance_km = ticket_km or int(round(route_km)) or 0
    distance_is_ticket = ticket_km > 0
    distance_source = "tickets" if distance_is_ticket else ("route" if route_km else "none")
    screenshots = sum(1 for p in photos if p["isScreenshot"])

    # ---------- colours ----------
    analysed, bands, tone_shares = _album_colors(photos)
    fingerprints = _WallFingerprint(db, user_id)
    palette = []
    for fam in bands:
        sub = fam["members"]
        scenes = []
        if sub:
            top_month = _count_by(sub, lambda p: p["month"])
            top_city = _count_by(sub, lambda p: p["city"])
            top_tag = _count_by(sub, lambda p: p["tags"])
            if top_month:
                scenes.append(f"{top_month[0][0]}月")
            if top_city:
                scenes.append(_short_city(top_city[0][0]))
            if top_tag:
                scenes.append(str(top_tag[0][0]))
        count = len(sub)
        # A swatch should show three distinct days, not a burst of near-identical frames.
        selected = []
        seen_days = set()
        for image in sorted(fam["dominant"], key=_score_photo, reverse=True)[:48]:
            if image["dateKey"] in seen_days:
                continue
            if any(_is_visual_twin(image, fingerprints.get(image), fingerprints.get(other)) for other in selected):
                continue
            selected.append(image)
            seen_days.add(image["dateKey"])
            if len(selected) == 3:
                break
        examples = [renderer.asset(image) for image in selected]
        palette.append({
            "examples": examples,
            "key": fam["key"], "name": fam["name"], "en": fam["en"], "hex": fam["hex"], "fg": fam["fg"],
            "pct": fam["pct"],
            "text": f"{_fmt(count)} 张照片中含有相近的颜色",
            "where": " · ".join(scenes) if scenes else "",
        })
    palette.sort(key=lambda c: (-c["pct"], c["name"]))
    cool_share = tone_shares.get("cool", 0)
    warm_share = tone_shares.get("warm", 0)
    night_share = tone_shares.get("night", 0)
    tone_diff = warm_share - cool_share
    if abs(tone_diff) >= 8 and max(warm_share, cool_share) >= 20:
        tone = "warm" if tone_diff > 0 else "cool"
    elif night_share >= 35:
        tone = "night"
    else:
        tone = "balanced"
    top_palette_names = [c["name"] for c in palette[:3] if c["pct"]]

    # ---------- photo selection ----------
    bad_tags_filtered = memory_frames
    auto_ranked = sorted(
        [p for p in bad_tags_filtered if p["width"] >= 800],
        key=lambda p: (-_score_photo(p), p["dateDot"], p["id"]),
    )
    month_covers = {}
    for image in auto_ranked or bad_tags_filtered:
        if image["month"] not in month_covers:
            month_covers[image["month"]] = renderer.asset(image)
    if not auto_ranked:
        auto_ranked = sorted(
            bad_tags_filtered,
            key=lambda p: (-_score_photo(p), p["dateDot"], p["id"]),
        )
        candidate_ranked = auto_ranked
    else:
        # Keep the highest-scoring photo first, but break up bursts and twins so
        # the cover, gallery and swap candidates actually represent the year.
        candidate_ranked = _curate_highlights(auto_ranked, fingerprints)
        curated_ids = {p["id"] for p in candidate_ranked}
        rest = [p for p in auto_ranked if p["id"] not in curated_ids][:64]
        auto_ranked = candidate_ranked + rest
    used_ids: set = set()

    def pick(fallback_index: int) -> Dict[str, Any]:
        for p in auto_ranked:
            if p["id"] not in used_ids:
                used_ids.add(p["id"])
                return p
        return auto_ranked[fallback_index % len(auto_ranked)]

    # With very small libraries, reuse the ranked pool instead of repeating one photo everywhere.
    if n >= 6:
        cover_p = pick(0)
        cover_sub_p = pick(1)
        collage_ps = [pick(i + 2) for i in range(3)]
        feature_p = pick(5)
        gallery_ps = [p for p in candidate_ranked if p["id"] not in used_ids][:4]
    else:
        cover_p = auto_ranked[0]
        cover_sub_p = auto_ranked[min(1, len(auto_ranked) - 1)]
        collage_ps = [cover_sub_p, auto_ranked[min(1, len(auto_ranked) - 1)], cover_p]
        feature_p = auto_ranked[min(1, len(auto_ranked) - 1)] if len(auto_ranked) > 1 else cover_p
        gallery_ps = []

    cover_a = renderer.asset(cover_p)
    cover_sub_a = renderer.asset(cover_sub_p)
    cover_a["caption"] = _auto_title(cover_p)
    cover_sub_a["caption"] = _auto_title(cover_sub_p)
    collage = []
    for p in collage_ps:
        a = renderer.asset(p)
        a["caption"] = f"{_pad2(p['month'])}.{_pad2(p['day'])} / {_auto_title(p)}"
        collage.append(a)
    gallery = []
    for p in gallery_ps:
        a = renderer.asset(p)
        a["title"] = _auto_title(p)
        a["desc"] = _short_desc(_story_line(p)) or ""
        a["tag"] = p["tags"][0] if p["tags"] else "日常"
        a["date"] = p["dateShort"]
        a["dateDot"] = p["dateDot"]
        gallery.append(a)

    # ---------- entrance wall ----------
    wall = _wall_payload(db, user_id, year, photos, n)
    # ---------- feature details ----------
    feature = _feature_payload(feature_p, renderer, n)
    feature_title = feature["title"]
    feat_city = _short_city(feature_p.get("city"))
    # A contact sheet of alternates so the user can overrule the auto pick.
    candidates = [_feature_payload(p, renderer, n) for p in ([feature_p] + [p for p in candidate_ranked if p["id"] != feature_p["id"]])[:14]]
    lightbox = [{
        "src": feature["src"], "alt": feature["alt"], "title": feature_title,
        "desc": feature["desc"], "meta": " · ".join(filter(None, [feature_p["dateDot"], feat_city])),
    }]
    for g, p in zip(gallery, gallery_ps):
        lightbox.append({
            "src": g["src"], "alt": g["alt"], "title": g["title"], "desc": g["desc"],
            "meta": " · ".join(filter(None, [p["dateDot"], _short_city(p.get("city")), "#" + g["tag"]])),
        })
    lightbox = lightbox[:5]

    # ---------- persona ----------
    # Share of annual photos by time of day, in percent.
    radar = [
        {"label": label, "value": round(sum(hour_counts[h] for h in range(start, end)) * 100 / n)}
        for label, start, end in (
            ("凌晨", 0, 6), ("上午", 6, 12), ("中午", 12, 14), ("下午", 14, 18), ("晚上", 18, 24)
        )
    ]
    subject, personal_line, keywords = _annual_theme(memory_frames, calendar_days)
    title = subject or (f"{len(calendar_days)} 天的记录" if len(calendar_days) > 1 else "这一天")
    model_counts = _count_by(photos, lambda p: p.get("model") or "")
    top_model = model_counts[0] if model_counts else None
    model_short = ""
    if top_model:
        sample = next((p for p in photos if p.get("model") == top_model[0]), None)
        make = (sample or {}).get("make") or ""
        model_short = re.sub(r"^" + re.escape(make) + r"\s*", "", top_model[0], flags=re.I).strip() or top_model[0]
    persona_facts = []
    if top_model:
        sample = next((p for p in photos if p.get("model") == top_model[0]), None)
        make = (sample or {}).get("make") or ""
        persona_facts.append({
            "value": model_short,
            "label": (f"最常用的相机 · {make}" if make else "最常用的相机") + f"（{_fmt(top_model[1])} 张）",
        })
    else:
        persona_facts.append({"value": str(len(day_counts)), "label": "有照片的日子"})
    persona_facts.append({"value": f"{_pad2(peak_hour)}:00", "label": "照片最多的时段"})
    persona_facts.append({"value": f"{round(weekend_pct)}%", "label": "照片拍在周末"})

    # ---------- overview / hero ----------
    ratio_all = n / total_photos_all if total_photos_all else 1
    if total_photos_all > n:
        photo_stat_desc = f"占历年照片的 {_round1(ratio_all * 100)}%"
    else:
        photo_stat_desc = "这一年的照片都在这里了"
    stats = [{"idx": "A", "label": "照片", "value": n, "display": _fmt(n), "unit": "张", "desc": photo_stat_desc}]
    if videos > 0:
        stats.append({"idx": "B", "label": "视频", "value": videos, "display": _fmt(videos), "unit": "段", "desc": ""})
    elif tickets:
        route_text = "、".join(f"{_short_city(t['from'])}→{_short_city(t['to'])}" for t in tickets[:2])
        stats.append({"idx": "B", "label": "车票", "value": len(tickets), "display": _fmt(len(tickets)), "unit": "张", "desc": f"车票上的行程 · {route_text}"})
    else:
        day_n = len(day_counts)
        stats.append({"idx": "B", "label": "有照片的日子", "value": day_n, "display": _fmt(day_n), "unit": "天", "desc": ""})
    if real_city_count:
        stats.append({"idx": "C", "label": "照片里的城市", "value": real_city_count, "display": _fmt(real_city_count),
                      "unit": "座", "desc": f"有 {_fmt(default_city['photos'])} 张拍在{default_city['name']}"})
    if distance_is_ticket:
        distance_desc = f"按车票去重，共 {len(tickets)} 条行程"
    elif distance_km:
        distance_desc = f"按拍照城市估算，大约 {_fmt(distance_km)} 公里"
    else:
        distance_desc = "照片里还没留下足够的地点信息"
    if distance_km:
        stats.append({"idx": "D", "label": "车票里程" if distance_is_ticket else "城市连线约", "value": distance_km, "display": _fmt(distance_km), "unit": "公里", "desc": distance_desc})
    shutter_count = max(0, n - screenshots)
    shutter_unit = "次快门" if shutter_count else "张照片"
    ticker_items = [{"value": _fmt(c), "label": f"{t}照片"} for t, c in top_tags_all[:8]]
    ticker_items.append({"value": _fmt(len(calendar_days)), "label": "天有照片"})
    if real_city_count:
        ticker_items.append({"value": str(real_city_count), "label": "座城市"})
    if distance_km:
        ticker_items.append({"value": _fmt(distance_km), "label": "公里车票里程" if distance_is_ticket else "公里城市连线"})
    if palette:
        ticker_items.append({"value": f"{palette[0]['pct']}%", "label": f"是{palette[0]['name']}"})

    tone_word = {"warm": "偏暖", "cool": "偏冷", "night": "深色偏多", "balanced": "冷暖均衡"}[tone]
    headline_palette = f"这一年的照片<br><em>{tone_word}</em>"
    headline_cities = f'<span class="orange-text">{_fmt(located_count)}</span> 张照片，<br>来自 {real_city_count} 座城市'
    cities_intro = f"照片最多的是{default_city['name']}，共 {_fmt(default_city['photos'])} 张" if real_city_count else ""
    legend_text = " · ".join(filter(None, [
        f"{_fmt(len(tickets))} 张车票，累计 {_fmt(distance_km)} 公里" if distance_is_ticket and tickets else (f"按拍照城市估算，约 {_fmt(distance_km)} 公里" if distance_km else ""),
        f"{_fmt(unlocated)} 张照片没记下地点" if unlocated else "",
    ]))
    active_days = len(day_counts)
    avg_per_day = max(1, round(n / max(active_days, 1)))
    subline = (
        f"有照片的 {active_days} 天里，平均每天 {_fmt(avg_per_day)} 张"
        if active_days > 1 else f"这些照片的日期都是 {calendar_days[0][5:].replace('-', '.')}"
    )
    stamp = f"ROLL {str(n).zfill(3)} / {(model_short if top_model else 'MEMORY ARCHIVE').upper()} / {year}"

    gallery_count = len(gallery)
    # Chronological bookends from the same visible, non-screenshot photo pool.
    camera_photos = [p for p in bad_tags_filtered if p.get("model")] or bad_tags_filtered
    bookends = [renderer.asset(camera_photos[0])] if camera_photos else []
    if len(camera_photos) > 1:
        bookends.append(renderer.asset(camera_photos[-1]))

    return {
        "meta": {
            "year": year,
            "generatedAt": datetime.now().strftime("%Y-%m-%d"),
            "source": "TrailSnap",
            "totalPhotosAll": total_photos_all,
        },
        "totals": {
            "photos": n, "videos": videos, "cities": real_city_count,
            "distanceKm": distance_km, "tickets": len(tickets),
            "unlocated": unlocated, "located": located_count, "totalPhotosAll": total_photos_all,
            "screenshots": screenshots, "distanceSource": distance_source,
        },
        "wall": wall,
        "hero": {
            "volume": f"VOL. {year}",
            "sideNote": f"TRAILSNAP PHOTO ALBUM · {_fmt(n)} FRAMES · {year}",
            "lede": f"从 {calendar_days[0][5:].replace('-', '.')} 到 {calendar_days[-1][5:].replace('-', '.')}，有 {active_days} 天留下了照片" if active_days > 1 else f"这一天，留下了 {_fmt(n)} 张照片",
            "stageNote": f"LOCAL ARCHIVE · {_fmt(n)} FRAMES · {year}",
            "cover": cover_a, "coverSub": cover_sub_a,
        },
        "overview": {
            "kicker": f"{year} 年的相册里",
            "subline": subline, "stamp": stamp, "collage": collage, "stats": stats, "ticker": ticker_items,
            "shutterCount": shutter_count or n, "shutterUnit": shutter_unit,
        },
        "months": [{"m": m["m"], "count": m["count"], "note": m["note"], "cover": month_covers.get(m["m"])} for m in months],
        "calendar": {
            "activeDays": len(calendar_days),
            "days": calendar_days,
            "bestDay": busiest_display,
            "bestDayCount": busiest_count,
            "frames": [renderer.asset(day_picks[h]) for h in sorted(day_picks)],
        },
        "rhythm": {
            "peakIdx": peak_idx, "peakMonthName": peak["name"], "peakCount": peak_count,
            "peakShare": peak_share, "aside": peak_note,
            "peakLabel": f"{MONTH_EN[peak_idx]} / {_fmt(peak_count)} 张" if peak_count else f"{MONTH_EN[peak_idx]} / 0 张",
            "peakNote": months[peak_idx]["note"], "max": chart_max,
            "insights": [
                {
                    "top": "01 / PEAK HOUR", "b": f"{_pad2(peak_hour)}:00",
                    "val": str(round(peak_hour_share)), "unit": "%",
                    "title": "照片最多的时段",
                    "desc": f"全年这个时段共有 {_fmt(peak_hour_count)} 张照片",
                },
                {
                    "top": "02 / BUSIEST DAY", "b": busiest_display, "val": _fmt(busiest_count), "unit": "张",
                    "title": f"这一天占全年照片的 {_round1(busiest_count * 100 / n):g}%",
                    "desc": (
                        "按照片日期统计，连拍、导入时间也可能影响结果"
                        if busiest_count > BURST_DAY_THRESHOLD
                        else "还记得那天发生了什么吗？"
                    ),
                },
                {
                    "top": "03 / WEEKEND", "b": "SAT / SUN", "val": str(round(weekend_pct)), "unit": "%",
                    "title": "周末的照片",
                    "desc": f"周六、周日一共 {_fmt(weekend_count)} 张",
                },
            ],
        },
        "palette": {
            "metaRight": f"READ FROM {_fmt(analysed)} PHOTOS",
            "headlineHtml": headline_palette if analysed else "还没有照片色彩数据",
            "aside": f"相册里的主要色彩有{'、'.join(top_palette_names)}" if analysed else "",
            "tempChip": {
                "label": {"warm": "整体偏暖", "cool": "整体偏冷", "night": "深色偏多", "balanced": "冷暖均衡"}[tone],
                "value": f"{max(warm_share, cool_share) if tone in ('warm', 'cool') else (night_share if tone == 'night' else warm_share + cool_share)}%",
                "note": (
                    f"深色 {night_share}% · 暖色 {warm_share}% · 冷色 {cool_share}%"
                    if tone == "night"
                    else f"暖色 {warm_share}% · 冷色 {cool_share}%"
                ),
            },
            "colors": palette,
        },
        "cities": {
            "metaRight": f"{real_city_count} CITIES / {_fmt(located_count)} FRAMES",
            "headlineHtml": headline_cities, "intro": cities_intro,
            "mapLabel": f"{year} · {real_city_count} CITIES · {_fmt(located_count)} FRAMES",
            "mapCoord": f"{abs(north['lat']):.1f}°{'N' if north['lat'] >= 0 else 'S'} / {abs(east['lng']):.1f}°{'E' if east['lng'] >= 0 else 'W'}",
            "legendText": legend_text,
            "list": [
                {k: c[k] for k in ("id", "name", "en", "x", "y", "pos", "lx", "ly", "major", "photos", "days", "share", "coord", "note", "firstDate", "passing")} | {"lat": round(c["lat"], 2), "lng": round(c["lng"], 2), "tags": c["tags"] or ["日常"], "cover": c.get("cover"), "alternates": c.get("alternates", [])}
                for c in city_list
            ],
            "defaultId": default_city["id"], "route": route,
            "tickets": tickets,
            "extremes": [
                {"label": "最北 / NORTH", "city": north["name"], "val": f"{abs(north['lat']):.1f}°{'N' if north['lat'] >= 0 else 'S'}"},
                {"label": "最南 / SOUTH", "city": south["name"], "val": f"{abs(south['lat']):.1f}°{'N' if south['lat'] >= 0 else 'S'}"},
                {"label": "最西 / WEST", "city": west["name"], "val": f"{abs(west['lng']):.1f}°{'E' if west['lng'] >= 0 else 'W'}"},
                {"label": "最东 / EAST", "city": east["name"], "val": f"{abs(east['lng']):.1f}°{'E' if east['lng'] >= 0 else 'W'}"},
            ],
            "far": {
                "label": "拍得最多的一座城", "value": f"{_fmt(default_city['photos'])} 张",
                "sub": f"{default_city['name']} · 占全年的 {default_city['share']}%",
            },
        },
        "photos": {
            "metaRight": f"{1 + gallery_count} SELECTED FROM {_fmt(n)}",
            "selectedCount": 1 + gallery_count, "feature": feature, "gallery": gallery, "lightbox": lightbox,
            "candidates": candidates,
        },
        "persona": {
            "nameHtml": title, "flatName": title, "en": "Recurring Theme" if subject else "Days in Frames",
            "desc": personal_line, "subject": subject,
            "tags": [f"#{tag}" for tag in keywords[:4]], "serial": f"NO. TS-{year}-{str(n).zfill(4)}", "radar": radar,
            "facts": persona_facts, "keywords": keywords, "quote": personal_line,
            "disclaimer": "按各时段照片占全年照片的比例统计",
        },
        **_people_chapters(db, user_id, year, memory_frames, renderer),
        "outro": {
            "bookends": bookends,
            "footNote": f"© {year} TrailSnap · 记录每一段旅程",
            "strip": [
                {"zh": "继续出发", "en": "GO SOMEWHERE"}, {"zh": "多抬头", "en": "LOOK UP MORE"},
                {"zh": "常见面", "en": "SEE YOU SOON"}, {"zh": "慢一点", "en": "TAKE IT SLOW"},
                {"zh": "保持好奇", "en": "STAY CURIOUS"}, {"zh": f"{year + 1} 见", "en": "NEXT ROLL"},
            ],
            "shareText": f"我的 {year}，有 {active_days} 天留在了照片里。",
        },
    }


# ---------------------------------------------------------------------------
# Cached access: rebuilding a 40k-photo story on every visit is wasteful.
# ---------------------------------------------------------------------------
_STORY_CACHE: Dict[str, Tuple[str, float, Dict[str, Any]]] = {}
_WALL_CACHE: Dict[str, Tuple[str, float, Dict[str, Any]]] = {}
_STORY_CACHE_LOCK = threading.Lock()
_STORY_CACHE_TTL = 600.0
_STORY_CACHE_MAX = 64


def _library_version(db: Session, user_id: Any) -> str:
    row = (
        db.query(
            func.count(Photo.id),
            func.max(Photo.upload_time),
            func.max(Photo.photo_time),
            func.max(Photo.deleted_at),
        )
        .filter(Photo.owner_id == user_id)
        .one()
    )
    # Visibility changes can leave counts and max timestamps unchanged.
    private = db.query(Photo.id).filter(
        Photo.owner_id == user_id, Photo.is_public.isnot(True), Photo.is_deleted.is_(False)
    ).order_by(Photo.id).all()
    names = db.query(FaceIdentity.id, FaceIdentity.identity_name, FaceIdentity.tags).filter(
        FaceIdentity.owner_id == user_id, FaceIdentity.is_deleted.is_(False),
        FaceIdentity.is_hidden.is_(False),
    ).order_by(FaceIdentity.id).all()
    face_version = db.query(func.count(Face.id), func.max(Face.update_time)).join(
        Photo, Photo.id == Face.photo_id
    ).filter(Photo.owner_id == user_id, Face.is_deleted.is_(False)).one()
    threshold = config_manager.get_user_config(user_id, db).ai.face_recognition_min_photos
    return repr((threshold, tuple(row), [str(pid) for pid, in private], [tuple(r) for r in names], tuple(face_version)))


def build_annual_story_cached(db: Session, user_id: Any, year: int) -> Optional[Dict[str, Any]]:
    key = f"{user_id}:{year}"
    version = _library_version(db, user_id)
    now = time.time()
    with _STORY_CACHE_LOCK:
        hit = _STORY_CACHE.get(key)
        if hit and hit[0] == version and now - hit[1] < _STORY_CACHE_TTL:
            return hit[2]
    story = build_annual_story(db, user_id, year)
    if story is not None:
        with _STORY_CACHE_LOCK:
            _STORY_CACHE[key] = (version, now, story)
            _WALL_CACHE[key] = (version, now, {"year": year, "wall": story["wall"]})
            for cache in (_STORY_CACHE, _WALL_CACHE):
                if len(cache) > _STORY_CACHE_MAX:
                    oldest = min(cache, key=lambda k: cache[k][1])
                    cache.pop(oldest, None)
    return story


def build_annual_wall_cached(db: Session, user_id: Any, year: int) -> Optional[Dict[str, Any]]:
    """Entrance wall only — loads in a fraction of a second so the report can build behind it."""
    key = f"{user_id}:{year}"
    version = _library_version(db, user_id)
    now = time.time()
    with _STORY_CACHE_LOCK:
        story_hit = _STORY_CACHE.get(key)
        if story_hit and story_hit[0] == version and now - story_hit[1] < _STORY_CACHE_TTL:
            return {"year": year, "wall": story_hit[2]["wall"]}
        hit = _WALL_CACHE.get(key)
        if hit and hit[0] == version and now - hit[1] < _STORY_CACHE_TTL:
            return hit[2]
    data = build_annual_wall(db, user_id, year)
    if data is not None:
        with _STORY_CACHE_LOCK:
            _WALL_CACHE[key] = (version, now, data)
            if len(_WALL_CACHE) > _STORY_CACHE_MAX:
                oldest = min(_WALL_CACHE, key=lambda k: _WALL_CACHE[k][1])
                _WALL_CACHE.pop(oldest, None)
    return data


def _year_brief(db: Session, user_id: Any, year: int) -> Dict[str, Any]:
    """Lightweight SQL aggregates for the cross-year Time Machine chapter."""
    start, end = datetime(year, 1, 1), datetime(year + 1, 1, 1)
    base = [
        Photo.owner_id == user_id,
        Photo.is_deleted.is_(False),
        Photo.is_public.is_(True),
        Photo.photo_time >= start,
        Photo.photo_time < end,
    ]
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    month_expr = func.strftime("%m", Photo.photo_time) if dialect == "sqlite" else func.extract("month", Photo.photo_time)
    day_expr = func.date(Photo.photo_time) if dialect == "sqlite" else func.cast(Photo.photo_time, Date)
    photos = db.query(func.count(Photo.id)).filter(*base, Photo.file_type != FileType.video).scalar() or 0
    videos = db.query(func.count(Photo.id)).filter(*base, Photo.file_type == FileType.video).scalar() or 0
    screenshots = db.query(func.count(Photo.id)).filter(*base, Photo.file_type != FileType.video, Photo.image_type == ImageType.SCREENSHOT).scalar() or 0
    active_days = db.query(func.count(func.distinct(day_expr))).filter(*base, Photo.file_type != FileType.video).scalar() or 0
    geo = (
        db.query(PhotoMetadata.city, func.count(Photo.id))
        .join(Photo, Photo.id == PhotoMetadata.photo_id)
        .filter(*base, Photo.file_type != FileType.video, PhotoMetadata.latitude.isnot(None), PhotoMetadata.longitude.isnot(None), PhotoMetadata.city.isnot(None))
        .group_by(PhotoMetadata.city)
        .all()
    )
    city_names = {_short_city(c) for c, _ in geo if c}
    located = sum(cnt for _, cnt in geo)
    month_rows = (
        db.query(month_expr, func.count(Photo.id))
        .filter(*base, Photo.file_type != FileType.video)
        .group_by(month_expr)
        .all()
    )
    peak_month = 0
    if month_rows:
        peak_month = int(float(max(month_rows, key=lambda r: r[1])[0] or 0))
    ticket_rows = db.query(TrainTicket).filter(TrainTicket.owner_id == user_id, TrainTicket.date_time >= start, TrainTicket.date_time < end).all()
    distance_km = int(round(sum(t["km"] for t in _collect_tickets(ticket_rows))))
    cached = _STORY_CACHE.get(f"{user_id}:{year}")
    keywords = list(cached[2]["persona"]["keywords"]) if cached else []
    return {
        "year": year, "photos": photos, "screenshots": screenshots, "videos": videos,
        "activeDays": active_days, "cities": len(city_names), "located": located,
        "peakMonth": peak_month, "distanceKm": distance_km, "keywords": keywords,
        "_cityNames": sorted(city_names),
    }


def _day_frames(db: Session, user_id: Any, year: int, *, diversify: bool = False, locations: Optional[list] = None) -> Dict[str, Dict[str, Any]]:
    """One ranked thumbnail per month/day. Do not decode a whole wall for a five-frame strip."""
    score = func.coalesce(PhotoAnalysis.memory_score, 0) + func.coalesce(PhotoAnalysis.quality_score, 0)
    camera = case((Photo.image_type == ImageType.CAMERA, 1), else_=0)
    day = func.date(Photo.photo_time)
    rank = func.row_number().over(
        partition_by=day, order_by=[camera.desc(), score.desc(), Photo.photo_time, Photo.id],
    )
    candidates = (
        db.query(
            Photo.id, Photo.photo_time, Photo.width, Photo.height, score.label("score"),
            camera.label("camera"), rank.label("position"), func.count().over(partition_by=day).label("volume"),
        )
        .outerjoin(PhotoAnalysis, PhotoAnalysis.photo_id == Photo.id)
        .filter(
            Photo.owner_id == user_id, Photo.is_deleted.is_(False), Photo.is_public.is_(True),
            Photo.photo_time >= datetime(year, 1, 1), Photo.photo_time < datetime(year + 1, 1, 1),
            Photo.file_type != FileType.video,
            or_(Photo.image_type.is_(None), Photo.image_type != ImageType.SCREENSHOT),
        ).subquery()
    )
    rows = (
        db.query(candidates, PhotoAnalysis.description, PhotoAnalysis.tags, PhotoAnalysis.narrative)
        .outerjoin(PhotoAnalysis, PhotoAnalysis.photo_id == candidates.c.id)
        .filter(candidates.c.position <= 4)
        .order_by(
            (candidates.c.volume > BURST_DAY_THRESHOLD), candidates.c.camera.desc(),
            candidates.c.score.desc(), candidates.c.photo_time, candidates.c.id,
        )
    )
    renderer = _PhotoRenderer(user_id)
    frames = {}
    subjects = {}
    if locations is not None:
        rows = rows.outerjoin(PhotoMetadata, PhotoMetadata.photo_id == candidates.c.id).add_columns(
            PhotoMetadata.latitude, PhotoMetadata.longitude, PhotoMetadata.city,
        ).all()
        tag_map = _photo_tags(db, user_id, [row.id for row in rows])
    for row in rows:
        day_key = row.photo_time.strftime("%m.%d")
        if day_key in frames and locations is None:
            continue
        tags = _parse_maybe_json(row.tags, [])
        metadata = {
            "description": (row.description or "") + "/" + (row.narrative or ""),
            "tags": [str(t) for t in tags] if isinstance(tags, list) else [],
        }
        if locations is not None:
            metadata["tags"].extend(tag_map.get(str(row.id), []))
        if not _is_memory_frame(metadata):
            continue
        subject = _highlight_subject(metadata)
        # In the public-facing retrospective, avoid unrecognised imports without camera metadata.
        labels = _subjects(metadata["tags"]) if locations is not None else []
        if diversify and subject == "other" and not row.camera and not labels:
            continue
        if day_key in frames and (locations is None or row.latitude is None):
            continue
        asset = renderer.asset({
            "id": str(row.id), "width": row.width, "height": row.height,
            "dateDot": f"{year}.{day_key}", "dateShort": day_key, "description": f"{year} 年 {day_key} 的照片",
        })
        if locations is not None and row.latitude is not None and row.longitude is not None:
            lat, lng = float(row.latitude), float(row.longitude)
            if -90 <= lat <= 90 and -180 <= lng <= 180 and (lat or lng):
                locations.append({
                    "lat": lat, "lng": lng, "city": _short_city(row.city), "date": row.photo_time.date(),
                    "tags": {t.casefold() for t in labels}, "asset": asset, "rank": row.position,
                })
        if day_key not in frames:
            subjects[day_key] = subject
            frames[day_key] = asset
    if not diversify:
        return frames

    # Favor varied subjects and months. Use original quality order to resolve ties.
    result = {}
    seen_subjects, seen_months = set(), set()
    while frames and len(result) < 8:
        key = min(frames, key=lambda k: (
            subjects[k] == "other", subjects[k] in seen_subjects, k[:2] in seen_months,
        ))
        result[key] = frames.pop(key)
        seen_subjects.add(subjects[key])
        seen_months.add(key[:2])
    return result


def build_year_compare(db: Session, user_id: Any, year: int) -> Dict[str, Any]:
    years = available_years(db, user_id)
    previous = next((y for y in years if y < year), None)
    current = _year_brief(db, user_id, year)
    prev_brief = _year_brief(db, user_id, previous) if previous else None
    new_cities: List[str] = []
    gone_cities: List[str] = []
    if prev_brief:
        cur_set, prev_set = set(current["_cityNames"]), set(prev_brief["_cityNames"])
        new_cities = sorted(cur_set - prev_set)[:8]
        gone_cities = sorted(prev_set - cur_set)[:8]
    pairs = []
    if previous:
        before = _day_frames(db, user_id, previous)
        after = _day_frames(db, user_id, year)
        common = [day for day in after if day in before]
        # Prefer good frames on both sides, then spread the choices across months.
        rank = {day: index for index, day in enumerate(before)}
        order = {day: index for index, day in enumerate(after)}
        common.sort(key=lambda day: rank[day] + order[day])
        by_month = {}
        for day in common:
            by_month.setdefault(day[:2], day)
        for day in list(by_month.values())[:6]:
            pairs.append([before[day], after[day]])
        if not pairs and before and after:
            pairs.append([next(iter(before.values())), next(iter(after.values()))])
    current.pop("_cityNames", None)
    if prev_brief:
        prev_brief.pop("_cityNames", None)
    return {
        "year": year, "previousYear": previous,
        "current": current, "previous": prev_brief,
        "newCities": new_cities, "goneCities": gone_cities, "pairs": pairs,
    }


def _revisit(locations, year):
    """Find one geographically close pair. Only coarse distance, never GPS, leaves the service."""
    # Use 100 m cubes on the globe so the lookup also works at the date line.
    def cell(p):
        lat, lng = math.radians(p["lat"]), math.radians(p["lng"])
        r = 63710
        return (math.floor(r * math.cos(lat) * math.cos(lng)),
                math.floor(r * math.cos(lat) * math.sin(lng)), math.floor(r * math.sin(lat)))

    previous = {}
    for p in locations:
        if p["date"].year < year:
            # Bound comparisons at frequently photographed places. Rows are quality ordered.
            previous.setdefault(cell(p), {}).setdefault(p["date"].year, []).append(p)

    best, result = None, None
    for after in locations:
        if after["date"].year != year:
            continue
        x, y, z = cell(after)
        for dx, dy, dz in product((-1, 0, 1), repeat=3):
            for group in previous.get((x + dx, y + dy, z + dz), {}).values():
                for before in group[:4]:
                    days = (after["date"] - before["date"]).days
                    if days < 365:
                        continue
                    meters = _haversine(before, after) * 1000
                    if meters > 100:
                        continue
                    shared = before["tags"] & after["tags"]
                    if not shared and (meters > 25 or (before["tags"] and after["tags"])):
                        continue
                    # Prefer infrequent places and comparable subjects over the longest span alone.
                    rank = (len(group) < 12, bool(shared), min(3, len(shared)),
                            -int(meters // 25), days, -before["rank"] - after["rank"])
                    if best is None or rank > best:
                        best = rank
                        result = {
                            "days": days, "withinMeters": max(10, math.ceil(meters / 10) * 10),
                            "city": after["city"] if after["city"] == before["city"] else "",
                            "frames": [before["asset"], after["asset"]],
                        }
    return result


def build_timeline(db: Session, user_id: Any, year: Optional[int] = None) -> Dict[str, Any]:
    """Cross-year retrospective with three spare frames per year for unavailable thumbnails."""
    years = sorted(y for y in available_years(db, user_id) if year is None or y <= year)
    # Keep the retrospective focused: the most recent 10 years that have photos,
    # so a library spanning decades of stray frames still reads as a clean wall.
    years = years[-10:]
    items: List[Dict[str, Any]] = []
    total_photos = 0
    total_active = 0
    locations = []
    for y in years:
        brief = _year_brief(db, user_id, y)
        top = list(_day_frames(db, user_id, y, diversify=True, locations=locations).values())
        items.append({
            "year": y,
            "photos": brief["photos"],
            "activeDays": brief["activeDays"],
            "cities": brief["cities"],
            "distanceKm": brief["distanceKm"],
            "keywords": brief["keywords"],
            "topPhotos": top,
        })
        total_photos += brief["photos"]
        total_active += brief["activeDays"]
    span_days = (datetime(years[-1] + 1, 1, 1) - datetime(years[0], 1, 1)).days if years else 0
    return {
        "revisit": _revisit(locations, year or years[-1]) if len(years) > 1 else None,
        "years": items,
        "yearCount": len(years),
        "totalPhotos": total_photos,
        "totalActiveDays": total_active,
        "spanDays": span_days,
        "latestYear": years[-1] if years else None,
    }