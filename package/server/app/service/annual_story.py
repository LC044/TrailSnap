"""Build the 2026-style Annual Album Report directly from a user's library.

Every number, colour share, city coordinate and persona score is derived from the
owner's visible TrailSnap photos.  The module is deliberately self contained: it
only reads database rows through the ORM and never touches another user's data.
"""

from __future__ import annotations

import math
from itertools import islice, zip_longest
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import Date, and_, case, desc, func, or_
from sqlalchemy.orm import Session, joinedload, load_only

from app.db.models.face import Face, FaceIdentity
from app.db.models.image_description import ImageDescription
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

COLOR_FAMILIES = [
    {
        "key": "orange", "name": "落日橘", "en": "SUNSET ORANGE", "hex": "#F2643D", "fg": "#1A1410",
        "base": "落日、晚霞和暖灯，是你照片里最常见的暖色",
    },
    {
        "key": "blue", "name": "雾霭蓝", "en": "HAZE BLUE", "hex": "#8FA9BA", "fg": "#102028",
        "base": "湖面、海雾和傍晚的天空，拍出来总是这种蓝",
    },
    {
        "key": "green", "name": "松针绿", "en": "PINE GREEN", "hex": "#4D6854", "fg": "#F6EEDF",
        "base": "山野、草地和树荫，绿色大多来自出门的时候",
    },
    {
        "key": "cream", "name": "奶油白", "en": "CREAM WHITE", "hex": "#EADCC5", "fg": "#1A1410",
        "base": "云、浪花、餐盘和日光，是很常见的浅色",
    },
    {
        "key": "night", "name": "午夜黑", "en": "MIDNIGHT", "hex": "#1D2328", "fg": "#F6EEDF",
        "base": "夜色、桥影和关灯后的窗，是你照片里最多的暗色",
    },
]

PERSONA_TYPES = {
    "wide": {
        "nameHtml": '生活的<br><span class="hl">广角镜</span>', "flatName": "生活的广角镜",
        "en": "The Wide-Angle Wanderer",
        "desc": "你既会拍远方的山和海，也会认真拍身边的猫、狗和一顿饭，风景和日常都没落下",
        "tags": ["#爱拍风景", "#爱拍日常", "#周末出门", "#什么都拍"],
        "quote": "远方和日常，你都拍得挺多",
    },
    "travel": {
        "nameHtml": '远方的<br><span class="hl">追光旅人</span>', "flatName": "远方的追光旅人",
        "en": "The Light Chaser",
        "desc": "你的照片大多是在路上拍的，城市、山野和落日都没少拍，一有空就想出门",
        "tags": ["#爱拍风景", "#爱出门", "#城市漫游", "#追着日落拍"],
        "quote": "你总在去下一个地方的路上",
    },
    "daily": {
        "nameHtml": '日常的<br><span class="hl">拾光者</span>', "flatName": "日常的拾光者",
        "en": "The Everyday Archivist",
        "desc": "你拍得最多的是一顿饭、一只猫、一个普通的下午，平常的日子被你记得很清楚",
        "tags": ["#爱拍日常", "#记录吃饭", "#家里最好拍", "#慢一点"],
        "quote": "普通的一天，你也能拍得挺好看",
    },
    "archivist": {
        "nameHtml": '生活的<br><span class="hl">记录者</span>', "flatName": "生活的记录者",
        "en": "The Life Archivist",
        "desc": "风景、朋友、吃饭、出门，你都会顺手拍下来，一年下来攒成了这本相册",
        "tags": ["#随手拍", "#记录生活", "#爱出门", "#保持好奇"],
        "quote": "你只是习惯把生活随手记下来",
    },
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
            joinedload(Photo.image_description).load_only(
                ImageDescription.tags, ImageDescription.description, ImageDescription.narrative,
                ImageDescription.quality_score, ImageDescription.memory_score,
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

    tags_map: Dict[str, List[str]] = {}
    ids = [p.id for p in image_rows]
    for offset in range(0, len(ids), TAG_QUERY_CHUNK_SIZE):
        chunk = ids[offset:offset + TAG_QUERY_CHUNK_SIZE]
        tag_rows = (
            db.query(PhotoTagRelation.photo_id, PhotoTag.tag_name)
            .join(PhotoTag, PhotoTag.id == PhotoTagRelation.tag_id)
            .filter(
                PhotoTagRelation.photo_id.in_(chunk),
                PhotoTagRelation.is_deleted.is_(False),
                PhotoTag.is_deleted.is_(False),
            )
            .all()
        )
        for photo_id, tag_name in tag_rows:
            name = (str(tag_name) if tag_name is not None else "").strip()
            if name:
                tags_map.setdefault(str(photo_id), []).append(name)

    photos: List[Dict[str, Any]] = []
    for photo in image_rows:
        meta = photo.metadata_info
        desc_row = photo.image_description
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
        or re.search(r"银行卡|信用卡|身份证|录取通知|护照|收据|界面|屏幕|聊天记录|验证码|水印|卡片|优惠券|卡号|储蓄卡|借记卡|银行|学号|校园卡|学生证|卡面|通知书|发票|凭证|账单|签名|考试|试题|通知单|登记表|条形码|PDF", text)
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
        "desc": _story_line(photo) or "没有文字描述",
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


def _tag_overlap(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[float, int]:
    ta = {str(t).strip() for t in (a.get("tags") or []) if str(t).strip()}
    tb = {str(t).strip() for t in (b.get("tags") or []) if str(t).strip()}
    union = ta | tb
    if not union:
        return 0.0, 0
    return len(ta & tb) / len(union), len(union)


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
        hamming = bin(fp_a["bits"] ^ fp_b["bits"]).count("1")
        rgb_diff = sum(abs(x - y) for x, y in zip(fp_a["rgb"], fp_b["rgb"])) / max(1, len(fp_a["rgb"]))
    else:
        hamming, rgb_diff = 64, 255.0
    tag_j, tag_union = _tag_overlap(a, b)
    same_fam = _wall_family(a) == _wall_family(b)
    same_day = bool(a.get("dateKey")) and a.get("dateKey") == b.get("dateKey")
    same_city = (a.get("city") or "") == (b.get("city") or "")
    sec_a = a["hour"] * 3600 + a["minute"] * 60 + a["second"]
    sec_b = b["hour"] * 3600 + b["minute"] * 60 + b["second"]
    within_5m = abs(sec_a - sec_b) <= 300
    text_sim = _text_sim(a.get("description") or "", b.get("description") or "")
    if fp_a and fp_b:
        if hamming <= 12:
            return "画面几乎重复"
        if hamming <= 20 and rgb_diff <= 12:
            return "构图与色调近似"
        if hamming <= 22 and rgb_diff <= 8:
            return "色调近似"
        if same_fam and hamming <= 26 and rgb_diff <= 24 and text_sim >= 0.55:
            return "同一主体连拍"
    if same_day and same_city and same_fam and tag_j >= 0.5:
        if fp_a and fp_b and hamming <= 24 and rgb_diff <= 26:
            return "同一天同主题"
        if within_5m and tag_union >= 3:
            return "同一组连拍"
    if same_day and same_city and same_fam and within_5m and text_sim >= 0.6:
        return "同一组连拍"
    return ""


def _pick_wall(photos: List[Dict[str, Any]], fp: _WallFingerprint) -> List[Dict[str, Any]]:
    pool = []
    backups = {}
    for p in photos:
        if not _is_memory_frame(p):
            continue
        text = (p.get("description") or "") + "/" + "/".join(p.get("tags") or [])
        if WALL_BAD_RE.search(text) or re.search(r"幻灯片|演示文稿|投影屏|蓝底照片|证件|PPT|招聘|宣传单", text):
            continue
        if p["width"] < 600 or p["height"] < 400:
            continue
        if (p["quality"] >= 75 and p["memory"] >= 60) or (p["quality"] >= 90 and p["memory"] >= 50):
            pool.append(p)
        else:
            backups.setdefault(p["month"], []).append(p)
    # A month without scores can still contribute a few camera photos.
    scored = {p["month"] for p in pool}
    for month, group in backups.items():
        if month not in scored:
            candidates = [p for p in group if p.get("camera") or _highlight_subject(p) != "other"]
            pool.extend(sorted(candidates, key=_score_photo, reverse=True)[:6])
    if not pool:
        pool = [p for p in photos if _is_memory_frame(p)][:WALL_POOL * 2]
    # Give quieter months a turn before a high-scoring burst fills the reel.
    monthly = {}
    for photo in sorted(pool, key=lambda p: (-p["quality"] * 0.45 - p["memory"] * 0.55, p["dateFull"], p["id"])):
        monthly.setdefault(photo["month"], []).append(photo)
    rounds = zip_longest(*(monthly[m] for m in sorted(monthly)))
    ranked = list(islice((p for group in rounds for p in group if p), WALL_POOL))

    chosen: List[Dict[str, Any]] = []
    fam: Dict[str, int] = {}
    city: Dict[str, int] = {}
    day: Dict[str, int] = {}
    day_fam: Dict[str, int] = {}
    chosen_ids = set()

    def similar_reason(p: Dict[str, Any]) -> str:
        fp_p = fp.get(p)
        for c in chosen:
            reason = _sim_reason(c, p, fp.get(c), fp_p)
            if reason:
                return reason
        return ""

    def try_add(p: Dict[str, Any], limits: Dict[str, int]) -> bool:
        f = _wall_family(p)
        c = p.get("city") or ""
        d = f"{p['month']}-{p['day']}"
        df = f"{d}|{f}"
        if day_fam.get(df, 0) >= limits["dayFam"]:
            return False
        if day.get(d, 0) >= limits["day"] or fam.get(f, 0) >= limits["fam"]:
            return False
        if c and city.get(c, 0) >= limits["city"]:
            return False
        if similar_reason(p):
            return False
        chosen.append(p)
        chosen_ids.add(p["id"])
        day_fam[df] = day_fam.get(df, 0) + 1
        day[d] = day.get(d, 0) + 1
        fam[f] = fam.get(f, 0) + 1
        if c:
            city[c] = city.get(c, 0) + 1
        return True

    for limits in ({"dayFam": 1, "day": 6, "fam": 10, "city": 6}, {"dayFam": 2, "day": 10, "fam": 14, "city": 9}):
        for p in ranked:
            if len(chosen) >= WALL_MAX:
                break
            if p["id"] not in chosen_ids:
                try_add(p, limits)
    for p in ranked:
        if len(chosen) >= WALL_MAX:
            break
        if p["id"] not in chosen_ids and not similar_reason(p):
            chosen.append(p)
            chosen_ids.add(p["id"])
    # Do not fingerprint the rest of a large library after the selection is full.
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
    pid, photo_time, width, height, city, description, narrative, tags_raw, quality, memory, image_type = row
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

    quality = ImageDescription.quality_score
    memory = ImageDescription.memory_score
    score_expr = func.coalesce(quality, 0.0) * 0.45 + func.coalesce(memory, 0.0) * 0.55
    columns = [
        Photo.id, Photo.photo_time, Photo.width, Photo.height,
        PhotoMetadata.city, ImageDescription.description, ImageDescription.narrative,
        ImageDescription.tags, quality, memory, Photo.image_type,
    ]
    base = (
        db.query(*columns)
        .outerjoin(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
        .outerjoin(ImageDescription, ImageDescription.photo_id == Photo.id)
        .filter(*base_filters)
    )
    preferred = and_(
        Photo.width >= 600, Photo.height >= 400,
        or_(and_(quality >= 75, memory >= 60), and_(quality >= 90, memory >= 50)),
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

    # Photo-tag names feed the family classifier; one query for the whole candidate set.
    if photos:
        raw_ids = [r[0] for r in rows]
        tag_names: Dict[str, List[str]] = {}
        for offset in range(0, len(raw_ids), TAG_QUERY_CHUNK_SIZE):
            chunk = raw_ids[offset:offset + TAG_QUERY_CHUNK_SIZE]
            for pid, tag_name in (
                db.query(PhotoTagRelation.photo_id, PhotoTag.tag_name)
                .join(PhotoTag, PhotoTag.id == PhotoTagRelation.tag_id)
                .filter(
                    PhotoTagRelation.photo_id.in_(chunk),
                    PhotoTagRelation.is_deleted.is_(False),
                    PhotoTag.is_deleted.is_(False),
                )
                .all()
            ):
                name = (str(tag_name) if tag_name is not None else "").strip()
                if name:
                    tag_names.setdefault(str(pid), []).append(name)
        for p in photos:
            for t in tag_names.get(p["id"], []):
                if t not in p["tags"]:
                    p["tags"].append(t)

    wall = _wall_payload(db, user_id, year, photos, total_images)
    return {"year": year, "wall": wall}


_PERSON_PLACEHOLDER_NAMES = {"未命名", "未知", "无名", "人物", "陌生人", "未识别", "unknown"}


def _build_person(
    db: Session, user_id: Any, year: int, photos: List[Dict[str, Any]],
    renderer: "_PhotoRenderer", n: int,
) -> Optional[Dict[str, Any]]:
    """The most-photographed named person of the year, framed as a relationship.

    Returns ``None`` when the library has no named face identities (or too few
    frames of one person), so the chapter simply does not appear.
    """
    start, end = datetime(year, 1, 1), datetime(year + 1, 1, 1)
    rows = (
        db.query(Face.photo_id, FaceIdentity.id, FaceIdentity.identity_name)
        .join(FaceIdentity, FaceIdentity.id == Face.face_identity_id)
        .join(Photo, Photo.id == Face.photo_id)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False),
            Photo.is_public.is_(True),
            Photo.photo_time >= start,
            Photo.photo_time < end,
            Photo.file_type != FileType.video,
            Face.is_deleted.is_(False),
            FaceIdentity.is_deleted.is_(False),
            FaceIdentity.is_hidden.is_(False),
            FaceIdentity.identity_name.isnot(None),
            FaceIdentity.identity_name != "",
        )
        .all()
    )
    if not rows:
        return None
    by_id = {p["id"]: p for p in photos}
    groups: Dict[str, Dict[str, Any]] = {}
    for pid, iid, name in rows:
        pid = str(pid)
        if pid not in by_id:
            continue
        clean = (name or "").strip()
        if not clean or clean.lower() in _PERSON_PLACEHOLDER_NAMES:
            continue
        g = groups.setdefault(str(iid), {"name": clean, "pids": set()})
        g["pids"].add(pid)
    if not groups:
        return None
    top = max(groups.values(), key=lambda g: len(g["pids"]))
    sub = [by_id[pid] for pid in top["pids"]]
    photo_count = len(sub)
    if photo_count < 3:
        return None
    days = len({p["dateKey"] for p in sub})
    city_counts = _count_by([p for p in sub if p.get("city")], lambda p: _short_city(p["city"]))
    cities = [c for c, _ in city_counts[:4]]
    top_city = cities[0] if cities else ""
    share = _round1(photo_count / n * 100) if n else 0
    ranked_sub = sorted(sub, key=lambda p: (-_score_photo(p), p["dateDot"], p["id"]))
    name = top["name"]
    lines = [f"有 {_fmt(days)} 天，镜头里有 TA 的身影"]
    if len(cities) > 1:
        lines.append(f"你们一起出现在 {_fmt(len(cities))} 座城市，最多的是{top_city}")
    elif top_city:
        lines.append(f"这些照片大多拍在{top_city}")
    return {
        "name": name,
        "photoCount": photo_count,
        "days": days,
        "cityCount": len(cities),
        "cities": cities,
        "topCity": top_city,
        "share": share,
        "cover": renderer.asset(ranked_sub[0]),
        "gallery": [renderer.asset(p) for p in ranked_sub[1:4]],
        "lede": f"这一年，{name} 是你镜头里最常出现的人",
        "lines": lines,
        "quote": "等下次见面，一起翻翻这些照片吧。",
    }


def build_annual_story(db: Session, user_id: Any, year: int) -> Optional[Dict[str, Any]]:
    """Assemble the complete annual story payload for one user and year."""
    photos, videos = _load_photos(db, user_id, year)
    if not photos:
        return None
    n = len(photos)
    total_photos_all = _count_visible_photos(db, user_id)
    renderer = _PhotoRenderer(user_id)

    top_tags_all = _count_by(photos, lambda p: p["tags"])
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
        scenery = [p for p in candidates if _highlight_subject(p) == "scene"]
        cover_p = max(scenery or candidates, key=lambda p: (_score_photo(p), p["dateDot"]), default=None)
        city_list.append({
            "id": short, "name": short, "rawName": name, "province": sub[0].get("province") or "",
            "en": CITY_EN_MAP.get(short) or CITY_EN_MAP.get(name) or "CITY",
            "lat": lat, "lng": lng, "photos": len(sub), "days": days, "tags": tags,
            "firstDate": first_date[5:].replace("-", "."),
            "passing": len(sub) < CITY_STORY_MIN_PHOTOS,
            "share": _round1(len(sub) / n * 100),
            "cover": renderer.asset(cover_p) if cover_p else None,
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
    min_lng, max_lng = min(lngs), max(lngs)
    # Use one scale for both axes. Display labels may move, geographic points may not.
    mid_lat = (min_lat + max_lat) / 2
    mid_lng = (min_lng + max_lng) / 2
    aspect = math.cos(math.radians(mid_lat))
    scale = min(820 / max(0.01, (max_lng - min_lng) * aspect), 440 / max(0.01, max_lat - min_lat))
    for idx, c in enumerate(city_list):
        c["x"] = round(500 + (c["lng"] - mid_lng) * aspect * scale, 2)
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
            c["note"] = f"这一年拍了 {_fmt(n)} 张照片，还没有位置信息"
        elif c.get("passing"):
            c["note"] = f"路过{c['name']}，留下了 {_fmt(c['photos'])} 张照片"
        else:
            c["note"] = f"在{c['name']}拍了 {_fmt(c['photos'])} 张照片，有 {c['days']} 天都在拍；拍得最多的是{tag_txt}"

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
    fam_rgb = [_rgb(f["hex"]) for f in COLOR_FAMILIES]
    color_weight = [0.0] * 5
    color_photo_sets: List[set] = [set() for _ in range(5)]
    color_weight_total = 0.0
    dominant_groups: List[List[Dict[str, Any]]] = [[] for _ in fam_rgb]
    for p in photos:
        cols = []
        for c in p["colors"]:
            r, g, b = _rgb(c["hex"])
            cols.append((r, g, b, max(float(c.get("ratio") or 0.001), 0.001)))
        if not cols:
            continue
        sw = sum(c[3] for c in cols) or 1.0
        shares = [0.0] * len(fam_rgb)
        for r, g, b, w in cols:
            best_i, best_d = 0, float("inf")
            for i, (fr, fg, fb) in enumerate(fam_rgb):
                dist = 0.3 * (r - fr) ** 2 + 0.59 * (g - fg) ** 2 + 0.11 * (b - fb) ** 2
                if dist < best_d:
                    best_d, best_i = dist, i
            shares[best_i] += w / sw
            color_weight[best_i] += w / sw
            color_weight_total += w / sw
            color_photo_sets[best_i].add(p["id"])
        if _is_memory_frame(p):
            main = shares.index(max(shares))
            dominant_groups[main].append(p)
    # Each analysed image contributes exactly one unit, irrespective of its color count.
    analysed = round(color_weight_total)
    pct_ints = [round(w / color_weight_total * 100) for w in color_weight] if analysed else []
    if pct_ints:
        peak_color = pct_ints.index(max(pct_ints))
        pct_ints[peak_color] += 100 - sum(pct_ints)
    fingerprints = _WallFingerprint(db, user_id)
    palette = []
    for i, fam in enumerate(COLOR_FAMILIES if analysed else []):
        sub = [p for p in photos if p["id"] in color_photo_sets[i]]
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
        for image in sorted(dominant_groups[i], key=_score_photo, reverse=True)[:48]:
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
            "pct": pct_ints[i],
            "text": fam["base"] + (f"，在 {_fmt(count)} 张照片的主要色彩中出现过" if count else ""),
            "where": " · ".join(scenes) if scenes else f"全年 · 你的 {year}",
        })
    palette.sort(key=lambda c: (-c["pct"], c["name"]))
    pct_of = {c["key"]: c["pct"] for c in palette}
    # Cream and midnight are neutrals: they do not vote warm or cool.
    cool_share = pct_of.get("blue", 0) + pct_of.get("green", 0)
    warm_share = pct_of.get("orange", 0)
    night_share = pct_of.get("night", 0)
    tone_diff = warm_share - cool_share
    if abs(tone_diff) >= 8 and max(warm_share, cool_share) >= 20:
        tone = "warm" if tone_diff > 0 else "cool"
    elif night_share >= 35:
        tone = "night"
    else:
        tone = "balanced"
    top_palette_names = [c["name"] for c in palette[:3] if c["pct"]]

    # ---------- photo selection ----------
    bad_tags_filtered = [
        p for p in photos
        if _is_memory_frame(p)
    ]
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
            bad_tags_filtered or photos,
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
        gallery_ps = [pick(i + 6) for i in range(min(4, max(0, n - 6)))]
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
        a["desc"] = _short_desc(_story_line(p)) or "没有文字描述"
        a["tag"] = p["tags"][0] if p["tags"] else "日常"
        a["date"] = p["dateShort"]
        a["dateDot"] = p["dateDot"]
        gallery.append(a)

    # ---------- entrance wall ----------
    wall = _wall_payload(db, user_id, year, photos, n)
    # ---------- feature details ----------
    feature = _feature_payload(feature_p, renderer, n)
    feature_title = feature["title"]
    feat_city = _short_city(feature_p.get("city")) or "未标注地点"
    # A contact sheet of alternates so the user can overrule the auto pick.
    candidates = [_feature_payload(p, renderer, n) for p in candidate_ranked[:14]]
    lightbox = [{
        "src": feature["src"], "alt": feature["alt"], "title": feature_title,
        "desc": feature["desc"], "meta": f"{feature_p['dateDot']} · {feat_city} · #{feature_p['tags'][0] if feature_p['tags'] else '精选'}",
    }]
    for g, p in zip(gallery, gallery_ps):
        lightbox.append({
            "src": g["src"], "alt": g["alt"], "title": g["title"], "desc": g["desc"],
            "meta": f"{p['dateDot']} · {_short_city(p.get('city')) or '未标注地点'} · #{g['tag']}",
        })
    lightbox = lightbox[:5]

    # ---------- persona ----------
    def mean(values: Sequence[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    scored_q = [p["quality"] for p in photos if p["quality"] > 0]
    scored_m = [p["memory"] for p in photos if p["memory"] > 0]
    q_avg, m_avg = mean(scored_q), mean(scored_m)
    travel_tags = {"旅行", "风景", "自然", "建筑", "交通", "滑雪", "运动", "桥梁", "城市", "月亮", "夜景"}
    daily_tags = {"日常", "人物", "孩子", "宠物", "宠物狗", "宠物猫", "猫咪", "食物", "美食", "聚餐", "家庭", "动物"}
    travel_count = sum(1 for p in photos if any(t in travel_tags for t in p["tags"]))
    daily_count = sum(1 for p in photos if any(t in daily_tags for t in p["tags"]))
    travel_share, daily_share = travel_count / n * 100, daily_count / n * 100
    sat_list = []
    hue_buckets = set()
    for p in photos:
        cs = p["colors"][:5]
        if cs:
            s_total, w_total = 0.0, 0.0
            for c in cs:
                r, g, b = _rgb(c["hex"])
                mx, mn = max(r, g, b), min(r, g, b)
                sat = (mx - mn) / mx if mx else 0
                weight = float(c.get("ratio") or 1)
                s_total += sat * weight
                w_total += weight
            sat_list.append(s_total / w_total if w_total else 0)
        for c in p["colors"][:4]:
            r, g, b = [v / 255 for v in _rgb(c["hex"])]
            mx, mn = max(r, g, b), min(r, g, b)
            d = mx - mn
            if d < 0.12:
                continue
            if mx == r:
                h = ((g - b) / d) % 6
            elif mx == g:
                h = (b - r) / d + 2
            else:
                h = (r - g) / d + 4
            hue_buckets.add(int((((h * 60) + 360) % 360) // 30))
    avg_sat = mean(sat_list)
    light_score = int(_clamp(round(q_avg or 72), 40, 98))
    color_score = int(_clamp(round(55 + len(hue_buckets) * 2.5 + avg_sat * 20), 40, 98))
    adventure_score = int(_clamp(round(40 + travel_share * 0.5 + min(real_city_count, 10) * 1.2), 40, 98))
    daily_score = int(_clamp(round(50 + daily_share * 0.5), 40, 98))
    emotion_score = int(_clamp(round(45 + max(m_avg, q_avg * 0.8) * 0.45), 40, 98))
    radar = [
        {"label": "光影感知", "value": light_score},
        {"label": "色彩敏锐", "value": color_score},
        {"label": "冒险指数", "value": adventure_score},
        {"label": "日常偏爱", "value": daily_score},
        {"label": "情绪浓度", "value": emotion_score},
    ]
    if travel_share > 50 and daily_share > 35:
        ptype = PERSONA_TYPES["wide"]
    elif travel_share > daily_share + 22:
        ptype = PERSONA_TYPES["travel"]
    elif daily_share > travel_share + 15:
        ptype = PERSONA_TYPES["daily"]
    else:
        ptype = PERSONA_TYPES["archivist"]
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
            "label": (f"最常用设备 · {make}" if make else "最常用设备") + f"（{_fmt(top_model[1])} 张）",
        })
    else:
        persona_facts.append({"value": str(light_score), "label": "平均画面评分"})
    persona_facts.append({"value": f"{_pad2(peak_hour)}:00", "label": "最爱快门时刻"})
    persona_facts.append({"value": f"{round(weekend_pct)}%", "label": "照片拍在周末"})

    # ---------- overview / hero ----------
    ratio_all = n / total_photos_all if total_photos_all else 1
    if total_photos_all > n:
        photo_stat_desc = f"占相册全部 {_fmt(total_photos_all)} 张照片的 {_round1(ratio_all * 100)}%"
    else:
        photo_stat_desc = f"这一年的照片都在这里了"
    stats = [{"idx": "A", "label": "PHOTOS / 照片", "value": n, "display": _fmt(n), "unit": "张", "desc": photo_stat_desc}]
    if videos > 0:
        stats.append({"idx": "B", "label": "VIDEOS / 视频", "value": videos, "display": _fmt(videos), "unit": "段", "desc": f"另外还有 {_fmt(videos)} 段视频"})
    elif tickets:
        route_text = "、".join(f"{_short_city(t['from'])}→{_short_city(t['to'])}" for t in tickets[:2])
        stats.append({"idx": "B", "label": "TICKETS / 车票", "value": len(tickets), "display": _fmt(len(tickets)), "unit": "张", "desc": f"常走的线路：{route_text}"})
    else:
        day_n = len(day_counts)
        stats.append({"idx": "B", "label": "DAYS / 拍摄日", "value": day_n, "display": _fmt(day_n), "unit": "天", "desc": f"有 {day_n} 天拍了照片"})
    if real_city_count > 1:
        city_desc = f"从{west['name']}到{east['name']}，一共去了 {real_city_count} 座城市"
    elif real_city_count == 1:
        city_desc = f"这一年的照片都拍在{city_list[0]['name']}"
    else:
        city_desc = "这一年的照片还没有位置信息"
    stats.append({"idx": "C", "label": "CITIES / 城市", "value": real_city_count, "display": _fmt(real_city_count), "unit": "座", "desc": city_desc})
    if distance_is_ticket:
        distance_desc = f"{len(tickets)} 张火车票的累计里程（已合并同行人 / 分段票），共 {_fmt(distance_km)} 公里"
    elif distance_km:
        distance_desc = f"按城市位置估算，大约 {_fmt(distance_km)} 公里"
    else:
        distance_desc = "还没有能连成路线的位置信息"
    stats.append({"idx": "D", "label": "DISTANCE / 车票里程" if distance_is_ticket else "DISTANCE / 里程", "value": distance_km, "display": _fmt(distance_km), "unit": "公里", "desc": distance_desc})
    shutter_count = max(0, n - screenshots)
    shutter_unit = "次快门" if shutter_count else "张照片"
    ticker_items = [{"value": _fmt(c), "label": f"{t}照片"} for t, c in top_tags_all[:8]]
    ticker_items.extend([
        {"value": _fmt(len(calendar_days)), "label": "个有照片的日子"},
        {"value": str(real_city_count), "label": "座城市"},
        {"value": _fmt(distance_km), "label": "公里车票里程" if distance_is_ticket else "公里"},
    ])
    if palette:
        ticker_items.append({"value": f"{palette[0]['pct']}%", "label": f"是{palette[0]['name']}"})

    name_html = ptype["nameHtml"]
    tone_word = {"warm": "偏暖", "cool": "偏冷", "night": "夜色偏多", "balanced": "冷暖均衡"}[tone]
    headline_palette = f"今年拍的照片<br><em>{tone_word}</em>"
    if real_city_count > 1:
        headline_cities = (
            f'<span class="orange-text">{real_city_count}</span> 座城市，<br>'
            f'<span class="num-serif">{_fmt(located_count)}</span> 张有迹可循'
        )
    elif real_city_count == 1:
        headline_cities = (
            f'照片都拍在<br><span class="orange-text">{city_list[0]["name"]}</span>'
        )
    else:
        headline_cities = '这一年，<br>还没留下坐标'
    if real_city_count > 1:
        passing_count = sum(1 for c in city_list if c.get("passing"))
        if len(anchored) == 1:
            cities_intro = (
                f"带位置的照片大多拍在{anchored[0]['name']}，另外 {passing_count} 座城市只是路过"
            )
        else:
            cities_intro = (
                f"从{west['name']}到{east['name']}，你在 {real_city_count} 座城市拍照片"
            )
    elif real_city_count == 1:
        cities_intro = (
            f"这一年你的带位置照片都拍在{city_list[0]['name']}"
        )
    else:
        cities_intro = f"这一年拍了 {_fmt(n)} 张照片，还没有位置信息"
    legend_text = " · ".join(filter(None, [
        f"{_fmt(len(tickets))} 张车票 · 里程 {_fmt(distance_km)} 公里" if distance_is_ticket and tickets else (f"首次记录连线约 {_fmt(distance_km)} 公里" if distance_km else ""),
        f"{_fmt(unlocated)} 张没有位置" if unlocated else "",
    ]))
    active_days = len(day_counts)
    avg_per_day = max(1, round(n / max(active_days, 1)))
    subline = (
        f"有照片的 {active_days} 天里，平均每天 {_fmt(avg_per_day)} 张"
        + (f"。全年有 {_fmt(screenshots)} 张截图" if screenshots else "")
        + (f"，最常见的主题是{'、'.join(top_tags[:3])}" if top_tags else "")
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
            "volume": "VOL. 04",
            "sideNote": f"TRAILSNAP LOCAL ARCHIVE · {_fmt(total_photos_all)} FRAMES · {year}",
            "lede": f"从 {calendar_days[0][5:].replace('-', '.')} 到 {calendar_days[-1][5:].replace('-', '.')}，有 {active_days} 天留下了照片",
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
        },
        "rhythm": {
            "peakIdx": peak_idx, "peakMonthName": peak["name"], "peakCount": peak_count,
            "peakShare": peak_share, "aside": peak_note,
            "peakLabel": f"{MONTH_EN[peak_idx]} / {_fmt(peak_count)} 张" if peak_count else f"{MONTH_EN[peak_idx]} / 0 张",
            "peakNote": months[peak_idx]["note"], "max": chart_max,
            "insights": [
                {
                    "top": "01 / SHARP HOUR", "b": f"{_pad2(peak_hour)}:00",
                    "val": str(round(peak_hour_share)), "unit": "%",
                    "title": f"的照片集中在 {_pad2(peak_hour)} 点这一小时",
                    "desc": f"照片时间落在这一小时的有 {_fmt(peak_hour_count)} 张",
                },
                {
                    "top": "02 / BUSIEST DAY", "b": busiest_display, "val": _fmt(busiest_count), "unit": "张",
                    "title": "最热闹的一天" if busiest_count > BURST_DAY_THRESHOLD else "拍得最多的一天",
                    "desc": (
                        f"同一天的照片很多，可能包含批量导入"
                        if busiest_count > BURST_DAY_THRESHOLD
                        else f"这一天的照片最多"
                    ),
                },
                {
                    "top": "03 / WEEKEND ESCAPE", "b": "SAT / SUN", "val": str(round(weekend_pct)), "unit": "%",
                    "title": "的照片来自周末",
                    "desc": f"周六、周日一共 {_fmt(weekend_count)} 张",
                },
            ],
        },
        "palette": {
            "metaRight": f"READ FROM {_fmt(analysed)} PHOTOS",
            "headlineHtml": headline_palette if analysed else "还没有照片色彩数据",
            "aside": f"从 {_fmt(analysed)} 张照片中，读出了" + "、".join(top_palette_names) if analysed else "",
            "tempChip": {
                "label": {"warm": "WARM TONE", "cool": "COOL TONE", "night": "NIGHT TONE", "balanced": "BALANCED"}[tone],
                "value": f"{max(warm_share, cool_share) if tone in ('warm', 'cool') else (night_share if tone == 'night' else warm_share + cool_share)}%",
                "note": f"暖色 {warm_share}% · 冷色 {cool_share}%" + (" · 中性色不参与判定" if tone == "balanced" else ""),
            },
            "colors": palette,
        },
        "cities": {
            "metaRight": f"{real_city_count} CITIES / {_fmt(located_count)} FRAMES",
            "headlineHtml": headline_cities, "intro": cities_intro,
            "mapLabel": f"{year} · {real_city_count} CITIES · {_fmt(located_count)} FRAMES",
            "mapCoord": f"{north['lat']:.1f}°N / {east['lng']:.1f}°E",
            "legendText": legend_text,
            "list": [
                {k: c[k] for k in ("id", "name", "en", "x", "y", "pos", "lx", "ly", "major", "photos", "days", "share", "coord", "note", "firstDate", "passing")} | {"lat": round(c["lat"], 2), "lng": round(c["lng"], 2), "tags": c["tags"] or ["日常"], "cover": c.get("cover")}
                for c in city_list
            ],
            "defaultId": default_city["id"], "route": route,
            "tickets": tickets[:60],
            "extremes": [
                {"label": "最北 / NORTH", "city": north["name"], "val": f"{north['lat']:.1f}°N"},
                {"label": "最南 / SOUTH", "city": south["name"], "val": f"{south['lat']:.1f}°N"},
                {"label": "最西 / WEST", "city": west["name"], "val": f"{west['lng']:.1f}°E"},
                {"label": "最东 / EAST", "city": east["name"], "val": f"{east['lng']:.1f}°E"},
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
            "nameHtml": name_html, "flatName": ptype["flatName"], "en": ptype["en"], "desc": ptype["desc"],
            "tags": ptype["tags"], "serial": f"NO. TS-{year}-{str(n).zfill(4)}", "radar": radar,
            "facts": persona_facts, "keywords": top_tags[:6], "quote": ptype["quote"],
            "disclaimer": "只是根据这一年的照片算出来的，图个乐就好",
        },
        "person": _build_person(db, user_id, year, photos, renderer, n),
        "outro": {
            "bookends": bookends,
            "footNote": f"© {year} TrailSnap · 基于你的本地相册数据生成 · 共 {_fmt(n)} 张照片",
            "strip": [
                {"zh": "继续出发", "en": "GO SOMEWHERE"}, {"zh": "多抬头", "en": "LOOK UP MORE"},
                {"zh": "常见面", "en": "SEE YOU SOON"}, {"zh": "慢一点", "en": "TAKE IT SLOW"},
                {"zh": "保持好奇", "en": "STAY CURIOUS"}, {"zh": f"{year + 1} 见", "en": "NEXT ROLL"},
            ],
            "shareText": (
                f"我的 TrailSnap {year} 年度报告\n"
                f"留下 {_fmt(n)} 张照片，{real_city_count} 座城市留下坐标"
                + (f"，{len(tickets)} 张车票累计 {_fmt(distance_km)} 公里" if distance_is_ticket else "")
                + "\n"
                + (f"年度色：{'、'.join(top_palette_names[:2])}｜" if palette else "")
                + f"影像人格：{ptype['flatName']}\n"
                "#TrailSnap #年度相册报告"
            ),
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
    return "|".join(str(x) for x in row)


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


def _day_frames(db: Session, user_id: Any, year: int, *, diversify: bool = False) -> Dict[str, Dict[str, Any]]:
    """One ranked thumbnail per month/day. Do not decode a whole wall for a five-frame strip."""
    score = func.coalesce(ImageDescription.memory_score, 0) + func.coalesce(ImageDescription.quality_score, 0)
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
        .outerjoin(ImageDescription, ImageDescription.photo_id == Photo.id)
        .filter(
            Photo.owner_id == user_id, Photo.is_deleted.is_(False), Photo.is_public.is_(True),
            Photo.photo_time >= datetime(year, 1, 1), Photo.photo_time < datetime(year + 1, 1, 1),
            Photo.file_type != FileType.video,
            or_(Photo.image_type.is_(None), Photo.image_type != ImageType.SCREENSHOT),
        ).subquery()
    )
    rows = (
        db.query(candidates, ImageDescription.description, ImageDescription.tags, ImageDescription.narrative)
        .outerjoin(ImageDescription, ImageDescription.photo_id == candidates.c.id)
        .filter(candidates.c.position <= 4)
        .order_by(
            (candidates.c.volume > BURST_DAY_THRESHOLD), candidates.c.camera.desc(),
            candidates.c.score.desc(), candidates.c.photo_time, candidates.c.id,
        )
    )
    renderer = _PhotoRenderer(user_id)
    frames = {}
    subjects = {}
    for row in rows:
        day_key = row.photo_time.strftime("%m.%d")
        if day_key in frames:
            continue
        tags = _parse_maybe_json(row.tags, [])
        metadata = {
            "description": (row.description or "") + "/" + (row.narrative or ""),
            "tags": [str(t) for t in tags] if isinstance(tags, list) else [],
        }
        if not _is_memory_frame(metadata):
            continue
        subject = _highlight_subject(metadata)
        # In the public-facing retrospective, avoid unrecognised imports without camera metadata.
        if diversify and subject == "other" and not row.camera:
            continue
        subjects[day_key] = subject
        frames[day_key] = renderer.asset({
            "id": str(row.id), "width": row.width, "height": row.height,
            "dateDot": f"{year}.{day_key}", "dateShort": day_key, "description": f"{year} 年 {day_key} 的照片",
        })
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


def build_timeline(db: Session, user_id: Any) -> Dict[str, Any]:
    """Cross-year retrospective with three spare frames per year for unavailable thumbnails."""
    years = sorted(available_years(db, user_id))  # ascending
    # Keep the retrospective focused: the most recent 10 years that have photos,
    # so a library spanning decades of stray frames still reads as a clean wall.
    years = years[-10:]
    items: List[Dict[str, Any]] = []
    total_photos = 0
    total_active = 0
    for y in years:
        brief = _year_brief(db, user_id, y)
        top = list(_day_frames(db, user_id, y, diversify=True).values())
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
        "years": items,
        "yearCount": len(years),
        "totalPhotos": total_photos,
        "totalActiveDays": total_active,
        "spanDays": span_days,
        "latestYear": years[-1] if years else None,
    }