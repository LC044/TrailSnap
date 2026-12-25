"""Build the 2026-style Annual Album Report directly from a user's library.

Every number, colour share, city coordinate and persona score is derived from the
owner's visible TrailSnap photos.  The module is deliberately self contained: it
only reads database rows through the ORM and never touches another user's data.
"""

from __future__ import annotations

import math
import os
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.db.models.photo import FileType, ImageType, Photo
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
        "base": "落日、晚霞和暖灯，总能把普通的一天点亮。",
    },
    {
        "key": "blue", "name": "雾霭蓝", "en": "HAZE BLUE", "hex": "#8FA9BA", "fg": "#102028",
        "base": "湖面、海雾和傍晚的天空，蓝色是快门最常遇到的底色。",
    },
    {
        "key": "green", "name": "松针绿", "en": "PINE GREEN", "hex": "#4D6854", "fg": "#F6EEDF",
        "base": "山野、草地和树荫，绿色把远方装进了相册。",
    },
    {
        "key": "cream", "name": "奶油白", "en": "CREAM WHITE", "hex": "#EADCC5", "fg": "#1A1410",
        "base": "云、浪花、餐盘与日光，它让所有浓烈的颜色都有了呼吸的地方。",
    },
    {
        "key": "night", "name": "午夜黑", "en": "MIDNIGHT", "hex": "#1D2328", "fg": "#F6EEDF",
        "base": "夜色、桥影和暗下来的窗，是你相册里最大的一块。",
    },
]

PERSONA_TYPES = {
    "wide": {
        "nameHtml": '生活的<br><span class="hl">广角镜</span>', "flatName": "生活的广角镜",
        "en": "The Wide-Angle Wanderer",
        "desc": "你既会把镜头举向远方的山海与大桥，也愿意认真收好身边的猫、狗、一顿饭和每一次出发。你的这一年，装得下风景，也装得下日常。",
        "tags": ["# 山海收集者", "# 落日捕手", "# 周末出发", "# 生活切片爱好者"],
        "quote": "你是一个，把远方和日常都收进相册的人。",
    },
    "travel": {
        "nameHtml": '远方的<br><span class="hl">追光旅人</span>', "flatName": "远方的追光旅人",
        "en": "The Light Chaser",
        "desc": "你总在路上。城市、山野、桥梁和落日，是你最常按快门的理由。你的相册里有一种不停出发的冲动。",
        "tags": ["# 山海收集者", "# 城市漫游者", "# 落日捕手"],
        "quote": "你是一个，永远在去下一个地方的人。",
    },
    "daily": {
        "nameHtml": '日常的<br><span class="hl">拾光者</span>', "flatName": "日常的拾光者",
        "en": "The Everyday Archivist",
        "desc": "你擅长把普通的一天拍出温度：一顿饭、一只猫、一个午后。时间是温柔的，而你刚好很会看见。",
        "tags": ["# 生活切片爱好者", "# 日常收藏家", "# 慢一点"],
        "quote": "你是一个，把普通日子过出电影感的人。",
    },
    "archivist": {
        "nameHtml": '生活的<br><span class="hl">记录者</span>', "flatName": "生活的记录者",
        "en": "The Life Archivist",
        "desc": "你认真记录着属于自己的节奏。风景、朋友、餐桌与远方，都被你妥善地收进同一本相册。",
        "tags": ["# 生活切片爱好者", "# 城市漫游者", "# 保持好奇"],
        "quote": "你是一个，认真生活、也认真记住的人。",
    },
}

BAD_TAG_RE = re.compile(r"证件|证书|截图|票据|车票|机票|试卷|文档|文字|表格|二维码|名片|广告|海报")
WALL_BAD_RE = re.compile(r"证件|证书|车票|火车票|机票|截图|二维码|票务|自拍|身份证|护照|银行卡|收据|发票|试卷|文档|表格|文字|名片|广告|海报")
WALL_MAX = 20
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


def _optimized_city_route(city_list: List[Dict[str, Any]]) -> List[str]:
    """Order cities into a short, non-crossing trail through the map."""
    if len(city_list) <= 2:
        return [c["id"] for c in sorted(city_list, key=lambda c: (c["x"], c["id"]))]

    def distance(a: Dict[str, Any], b: Dict[str, Any]) -> float:
        return math.hypot(a["x"] - b["x"], a["y"] - b["y"])

    remaining = sorted(city_list, key=lambda c: (c["x"], c["y"], c["id"]))
    ordered = [remaining.pop(0)]
    while remaining:
        current = ordered[-1]
        next_city = min(remaining, key=lambda c: (distance(current, c), c["id"]))
        remaining.remove(next_city)
        ordered.append(next_city)

    # 2-opt only matters for normal-sized city lists; skip for gigantic libraries.
    if len(ordered) <= 40:
        improved = True
        passes = 0
        while improved and passes < 50:
            improved = False
            passes += 1
            for i in range(1, len(ordered) - 1):
                for j in range(i + 1, len(ordered)):
                    a, b = ordered[i - 1], ordered[i]
                    c, d = ordered[j], (ordered[j + 1] if j + 1 < len(ordered) else None)
                    old = distance(a, b) + (distance(c, d) if d else 0.0)
                    new = distance(a, c) + (distance(b, d) if d else 0.0)
                    if new + 1e-6 < old:
                        ordered[i:j + 1] = list(reversed(ordered[i:j + 1]))
                        improved = True
    return [c["id"] for c in ordered]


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
            joinedload(Photo.metadata_info),
            joinedload(Photo.image_description),
            joinedload(Photo.color_info),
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


def _auto_title(photo: Dict[str, Any]) -> str:
    first = re.split(r"[，。,.；;？?！!]", photo.get("description") or "", maxsplit=1)[0].strip()
    if len(first) > 18:
        return first[:18] + "…"
    return first or f"{photo['month']} 月的一张照片"


def _short_desc(text: str, limit: int = 42) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    return cleaned[:limit] + "…" if len(cleaned) > limit else cleaned


def _wall_label(photo: Dict[str, Any]) -> str:
    first = re.split(r"[，。,.；;？?！!]", photo.get("description") or "", maxsplit=1)[0].strip()
    if len(first) > 13:
        return first[:12] + "…"
    return first or f"{_short_city(photo.get('city')) or (photo['tags'][0] if photo['tags'] else '日常')}的一帧"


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


def _pick_wall(photos: List[Dict[str, Any]], fp: _WallFingerprint) -> Tuple[List[Dict[str, Any]], int]:
    pool = []
    for p in photos:
        if p["isScreenshot"]:
            continue
        text = (p.get("description") or "") + "/" + "/".join(p.get("tags") or [])
        if WALL_BAD_RE.search(text):
            continue
        if p["width"] < 600 or p["height"] < 400:
            continue
        if (p["quality"] >= 75 and p["memory"] >= 60) or (p["quality"] >= 90 and p["memory"] >= 50):
            pool.append(p)
    if not pool:
        # Graceful fallback for libraries that have not been scored yet.
        pool = [p for p in photos if not p["isScreenshot"] and not WALL_BAD_RE.search((p.get("description") or "") + "/" + "/".join(p.get("tags") or []))][:40]
    if not pool:
        pool = photos[:WALL_MAX]
    pool = pool[:80]
    ranked = sorted(pool, key=lambda p: p["quality"] * 0.45 + p["memory"] * 0.55, reverse=True)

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

    for limits in ({"dayFam": 1, "day": 5, "fam": 6, "city": 3}, {"dayFam": 2, "day": 7, "fam": 6, "city": 3}):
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
    removed = sum(1 for p in pool if p["id"] not in chosen_ids and similar_reason(p))
    return chosen, removed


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

    def season_note(month: int) -> str:
        if month <= 2 or month == 12:
            return "天冷了，镜头开始偏爱窗内的光。"
        if month <= 5:
            return "春天一到，你按快门的频率明显变高了。"
        if month <= 8:
            return "夏天把白天拉长，你的镜头也没停下来。"
        return "秋天很适合出门，你把颜色都收了进来。"

    for idx, month in enumerate(months):
        pct = _round1(month["count"] / month_total * 100)
        if month["count"] == 0:
            month["note"] = "这个月相册空着，像胶片上留白的一格。"
        elif idx == peak_idx:
            month["note"] = f"全年最多。{month['name']}，你拍下全年 {pct}% 的照片。"
        else:
            month["note"] = f"{month['name']}拍下 {month['count']} 张，占全年的 {pct}%。"
        month["pct"] = pct
    peak_note = f"{peak['name']}，你拍下 {peak_count} 张照片，占全年的 {peak_share}%。{season_note(peak['m'])}" if peak_count else "这一年还没有照片，等待下一卷胶片。"

    hour_counts = [0] * 24
    for p in photos:
        hour_counts[p["hour"]] += 1
    peak_hour = max(range(24), key=lambda h: (hour_counts[h], -h))
    peak_hour_count = hour_counts[peak_hour]
    peak_hour_share = _round1(peak_hour_count / n * 100)
    if 5 <= peak_hour <= 9:
        hour_note = "清晨的光很轻，你起得不算晚。"
    elif 11 <= peak_hour <= 14:
        hour_note = "午后的光正好，你总在这个时刻抬头。"
    elif 17 <= peak_hour <= 20:
        hour_note = "傍晚的光线最温柔，你总忍不住停下来。"
    elif peak_hour >= 21 or peak_hour <= 4:
        hour_note = "夜色是你灵感的开关。"
    else:
        hour_note = "这个时刻，刚好有值得记录的事发生。"

    day_counts = _count_by(photos, lambda p: p["dateKey"])
    busiest_day, busiest_count = day_counts[0] if day_counts else (photos[0]["dateKey"], 1)
    busiest_display = busiest_day[5:].replace("-", ".")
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
    tickets = []
    for t in ticket_rows:
        try:
            km = float(t.total_mileage or 0)
        except (TypeError, ValueError):
            km = 0
        if 0 < km < 20000:
            tickets.append({
                "code": t.train_code or "",
                "from": t.departure_station or "",
                "to": t.arrival_station or "",
                "km": km,
                "date": t.date_time.strftime("%Y-%m-%d") if t.date_time else "",
            })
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
        tags = [t for t, _ in _count_by(sub, lambda p: p["tags"])[:3]]
        days = len({p["dateKey"] for p in sub})
        short = _short_city(name)
        city_list.append({
            "id": short, "name": short, "rawName": name, "province": sub[0].get("province") or "",
            "en": CITY_EN_MAP.get(short) or CITY_EN_MAP.get(name) or "CITY",
            "lat": lat, "lng": lng, "photos": len(sub), "days": days, "tags": tags,
            "share": _round1(len(sub) / n * 100),
        })
    located_count = sum(c["photos"] for c in city_list)
    unlocated = n - located_count
    real_city_count = len(city_list)
    if not city_list:
        city_list.append({
            "id": "unknown", "name": "未标注", "rawName": "", "province": "", "en": "UNKNOWN",
            "lat": 35.0, "lng": 105.0, "photos": n,
            "days": len({p["dateKey"] for p in photos}),
            "tags": top_tags[:3], "share": 100.0,
        })
    city_list.sort(key=lambda c: (-c["photos"], c["name"]))

    lats = [c["lat"] for c in city_list]
    lngs = [c["lng"] for c in city_list]
    min_lat, max_lat = min(lats), max(lats)
    min_lng, max_lng = min(lngs), max(lngs)
    lat_span = (max_lat - min_lat) or 1.0
    lng_span = (max_lng - min_lng) or 1.0
    x_min, x_max = 120.0, 880.0
    y_min, y_max = 120.0, 500.0
    if len(city_list) == 1:
        city_list[0]["x"], city_list[0]["y"] = 500.0, 310.0
    else:
        # Anchor every city to its geographic position, then relax overlapping
        # nodes with a deterministic spring layout.  Real libraries cluster
        # heavily around a few metros; the old one-dimensional squeeze stacked
        # those cities into a vertical line.
        points = []
        for index, c in enumerate(city_list):
            ax = x_min + ((c["lng"] - min_lng) / lng_span) * (x_max - x_min)
            ay = y_max - ((c["lat"] - min_lat) / lat_span) * (y_max - y_min)
            if lng_span <= 1e-6:
                ax = 500.0
            if lat_span <= 1e-6:
                ay = 310.0
            points.append([ax, ay, ax, ay])
        min_distance = 90.0
        for _ in range(260):
            for i in range(len(points)):
                for j in range(i + 1, len(points)):
                    dx = points[j][0] - points[i][0]
                    dy = points[j][1] - points[i][1]
                    dist = math.hypot(dx, dy)
                    if dist >= min_distance:
                        continue
                    if dist < 1e-3:
                        angle = (i * 1.7 + j * 2.3) % (math.pi * 2)
                        dx, dy, dist = math.cos(angle), math.sin(angle), 1.0
                    push = (min_distance - dist) / dist * 0.5 * 0.78
                    fx, fy = dx * push, dy * push
                    points[i][0] -= fx
                    points[i][1] -= fy
                    points[j][0] += fx
                    points[j][1] += fy
            for p in points:
                p[0] += (p[2] - p[0]) * 0.03
                p[1] += (p[3] - p[1]) * 0.03
                p[0] = _clamp(p[0], x_min, x_max)
                p[1] = _clamp(p[1], y_min, y_max)
        for c, p in zip(city_list, points):
            c["x"], c["y"] = p[0], p[1]
    for idx, c in enumerate(city_list):
        c["x"] = round(c["x"])
        c["y"] = round(c["y"])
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
        c["coord"] = f"{c['lat']:.2f}°N / {c['lng']:.2f}°E"
        tag_txt = "、".join("「" + t + "」" for t in c["tags"]) if c["tags"] else "「日常」"
        if c["id"] == "unknown" and not real_city_count:
            c["note"] = f"这一年的 {n} 张照片还没有带上坐标，但它们同样被好好收进了相册。"
        else:
            c["note"] = f"在{c['name']}，你拍下 {c['photos']} 张照片，记录了 {c['days']} 天。镜头里最多的是{tag_txt}。"

    route = _optimized_city_route(city_list)
    by_id = {c["id"]: c for c in city_list}
    default_city = city_list[0]
    north = sorted(city_list, key=lambda c: -c["lat"])[0]
    south = sorted(city_list, key=lambda c: c["lat"])[0]
    west = sorted(city_list, key=lambda c: c["lng"])[0]
    east = sorted(city_list, key=lambda c: -c["lng"])[0]

    route_km = 0.0
    for i in range(1, len(route)):
        a, b = by_id.get(route[i - 1]), by_id.get(route[i])
        if a and b:
            route_km += _haversine(a, b)
    distance_km = ticket_km or int(round(route_km)) or 0
    distance_is_ticket = ticket_km > 0

    # ---------- colours ----------
    fam_rgb = [_rgb(f["hex"]) for f in COLOR_FAMILIES]
    color_weight = [0.0] * 5
    color_photo_sets: List[set] = [set() for _ in range(5)]
    color_weight_total = 0.0
    for p in photos:
        cols = []
        for c in p["colors"]:
            r, g, b = _rgb(c["hex"])
            cols.append((r, g, b, max(float(c.get("ratio") or 0.001), 0.001)))
        if not cols:
            continue
        sw = sum(c[3] for c in cols) or 1.0
        for r, g, b, w in cols:
            best_i, best_d = 0, float("inf")
            for i, (fr, fg, fb) in enumerate(fam_rgb):
                dist = 0.3 * (r - fr) ** 2 + 0.59 * (g - fg) ** 2 + 0.11 * (b - fb) ** 2
                if dist < best_d:
                    best_d, best_i = dist, i
            color_weight[best_i] += w / sw
            color_weight_total += w / sw
            color_photo_sets[best_i].add(p["id"])
    if color_weight_total > 0:
        palette_raw = [w / color_weight_total * 100 for w in color_weight]
    else:
        palette_raw = [15.0, 25.0, 15.0, 25.0, 20.0]
    pct_ints = [int(round(v)) for v in palette_raw]
    diff = 100 - sum(pct_ints)
    if diff != 0:
        mi = max(range(len(pct_ints)), key=lambda i: pct_ints[i])
        pct_ints[mi] = max(0, pct_ints[mi] + diff)
    palette = []
    for i, fam in enumerate(COLOR_FAMILIES):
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
        palette.append({
            "key": fam["key"], "name": fam["name"], "en": fam["en"], "hex": fam["hex"], "fg": fam["fg"],
            "pct": pct_ints[i],
            "text": fam["base"] + (f" 有 {count} 张照片以它为底色。" if count else ""),
            "where": " · ".join(scenes) if scenes else f"全年 · 你的 {year}",
        })
    palette.sort(key=lambda c: (-c["pct"], c["name"]))
    pct_of = {c["key"]: c["pct"] for c in palette}
    cool_share = pct_of.get("blue", 0) + pct_of.get("green", 0)
    warm_share = pct_of.get("orange", 0) + pct_of.get("cream", 0)
    is_cool = cool_share >= warm_share
    top_palette_names = [c["name"] for c in palette[:3]]

    # ---------- photo selection ----------
    bad_tags_filtered = [
        p for p in photos
        if not p["isScreenshot"] and not any(BAD_TAG_RE.search(t) for t in p["tags"])
    ]
    auto_ranked = sorted(
        [p for p in bad_tags_filtered if p["width"] >= 800],
        key=lambda p: (-_score_photo(p), p["dateDot"], p["id"]),
    )
    if not auto_ranked:
        auto_ranked = sorted(
            bad_tags_filtered or photos,
            key=lambda p: (-_score_photo(p), p["dateDot"], p["id"]),
        )
    used_ids: set = set()

    def pick(photo_id: Optional[str], fallback_index: int) -> Dict[str, Any]:
        by_photo_id = {p["id"]: p for p in photos}
        if photo_id and photo_id in by_photo_id and photo_id not in used_ids:
            used_ids.add(photo_id)
            return by_photo_id[photo_id]
        for p in auto_ranked:
            if p["id"] not in used_ids:
                used_ids.add(p["id"])
                return p
        return auto_ranked[fallback_index % len(auto_ranked)]

    # With very small libraries, reuse the ranked pool instead of repeating one photo everywhere.
    if n >= 6:
        cover_p = pick(None, 0)
        cover_sub_p = pick(None, 1)
        collage_ps = [pick(None, i + 2) for i in range(3)]
        feature_p = pick(None, 5)
        gallery_ps = [pick(None, i + 6) for i in range(min(4, max(0, n - 6)))]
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
    feature_a = renderer.asset(feature_p)
    gallery = []
    for p in gallery_ps:
        a = renderer.asset(p)
        a["title"] = _auto_title(p)
        a["desc"] = _short_desc(p["description"]) or "这一年的某个瞬间，被你按下了快门。"
        a["tag"] = p["tags"][0] if p["tags"] else "日常"
        a["date"] = p["dateShort"]
        a["dateDot"] = p["dateDot"]
        gallery.append(a)

    # ---------- entrance wall ----------
    wall_fp = _WallFingerprint(db, user_id)
    wall_chosen, wall_removed = _pick_wall(photos, wall_fp)
    wall_items = []
    for i, p in enumerate(wall_chosen):
        a = renderer.asset(p)
        wall_items.append({
            "src": a["src"], "width": a["width"], "height": a["height"], "alt": a["alt"],
            "date": a["dateShort"], "dateShort": a["dateShort"], "dateDot": a["dateDot"],
            "no": _pad2(i + 1),
            "sub": _short_city(p.get("city")) or (p["tags"][0] if p["tags"] else "日常"),
            "label": _wall_label(p),
            "quality": round(p["quality"]),
            "memory": round(p["memory"]),
            "ratio": _wall_ratio(a["width"], a["height"]),
        })
    wall_family_count = len({_wall_family(p) for p in wall_chosen})
    wall_city_count = len({p["city"] for p in wall_chosen if p.get("city")})
    wall_avg_quality = round(sum(p["quality"] for p in wall_chosen) / len(wall_chosen)) if wall_chosen else 0
    wall_avg_memory = round(sum(p["memory"] for p in wall_chosen) / len(wall_chosen)) if wall_chosen else 0

    # ---------- feature details ----------
    sp = feature_p.get("shootingParams") or {}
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
    width, height = feature_p["width"], feature_p["height"]
    aspect = width / height if width and height else 0
    aspect_label = f"{_round1(aspect)}:1" if aspect > 1.15 else (f"1:{_round1(1 / aspect)}" if 0 < aspect < 0.87 else "1:1")
    if not exif_chips:
        exif_chips = [f"{width}×{height}", aspect_label]
    feature_title = _auto_title(feature_p)
    feat_city = _short_city(feature_p.get("city")) or "未标注地点"
    if feature_p.get("lat") is not None and feature_p.get("lng") is not None:
        geo_line = f"{feature_p['lat']:.2f}°N {feature_p['lng']:.2f}°E"
    else:
        geo_line = "无坐标"
    feature = {
        "src": feature_a["src"], "width": feature_a["width"], "height": feature_a["height"],
        "alt": feature_a["alt"], "dateDot": feature_p["dateDot"], "dateFull": feature_p["dateFull"],
        "code": f"FRAME {feature_p['id'][:4].upper()}",
        "title": feature_title,
        "titleHtml": feature_title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        "desc": feature_p["description"] or "这一年的某个瞬间，被你按下了快门。",
        "captionLeft": f"{feature_p.get('model') or '未记录设备'} · {width} × {height}",
        "captionRight": f"{feat_city} · {feature_p['dateDot']}",
        "dateLine": f"{feature_p['dateDot']} / {_pad2(feature_p['hour'])}:{_pad2(feature_p['minute'])} / {feat_city}",
        "exif": exif_chips[:5],
        "foot": [
            f"拍下于 <b>{feature_p['dateDot']}</b>",
            f"记忆分 <b>{round(feature_p['memory'])}</b> / 100" if feature_p["memory"] else f"画面评分 <b>{round(feature_p['quality']) or '—'}</b>",
            f"来自 <b>{_fmt(n)}</b> 张里的精选",
        ],
        "note": f"TrailSnap 读图备注：{_short_desc(feature_p['description'], 52) or '一张被记住的照片。'} · {geo_line}",
    }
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
            "label": (f"最常用设备 · {make}" if make else "最常用设备") + f"（{top_model[1]} 张）",
        })
    else:
        persona_facts.append({"value": str(light_score), "label": "平均画面评分"})
    persona_facts.append({"value": f"{_pad2(peak_hour)}:00", "label": "最爱快门时刻"})
    persona_facts.append({"value": f"{round(weekend_pct)}%", "label": "照片拍在周末"})

    # ---------- overview / hero ----------
    ratio_all = n / total_photos_all if total_photos_all else 1
    if total_photos_all > n:
        photo_stat_desc = f"相册里共 {_fmt(total_photos_all)} 张照片，差不多每 {max(1, round(total_photos_all / n))} 张就有 1 张来自 {year}。"
    else:
        photo_stat_desc = f"这一年，你的相册一共留下了 {_fmt(n)} 张照片。"
    stats = [{"idx": "A", "label": "PHOTOS / 照片", "value": n, "display": _fmt(n), "unit": "张", "desc": photo_stat_desc}]
    if videos > 0:
        stats.append({"idx": "B", "label": "VIDEOS / 视频", "value": videos, "display": _fmt(videos), "unit": "段", "desc": f"除了照片，你还留下了 {videos} 段会动的记忆。"})
    elif tickets:
        route_text = "，".join(f"{_short_city(t['from'])}→{_short_city(t['to'])}" for t in tickets[:2])
        stats.append({"idx": "B", "label": "TICKETS / 车票", "value": len(tickets), "display": _fmt(len(tickets)), "unit": "张", "desc": f"{route_text}。车票替你记下了出发的日期。"})
    else:
        day_n = len(day_counts)
        stats.append({"idx": "B", "label": "DAYS / 拍摄日", "value": day_n, "display": _fmt(day_n), "unit": "天", "desc": f"一年里有 {day_n} 天，你举起镜头，留下了新的照片。"})
    if real_city_count:
        city_desc = f"从{west['name']}到{east['name']}，{real_city_count} 座城市留下了带坐标的照片。"
    else:
        city_desc = "这一年的照片还没有记录地点，下一次出发记得打开位置信息。"
    stats.append({"idx": "C", "label": "CITIES / 城市", "value": real_city_count, "display": _fmt(real_city_count), "unit": "座", "desc": city_desc})
    if distance_is_ticket:
        distance_desc = f"{len(tickets)} 张 {year} 年的火车票，共 {_fmt(distance_km)} 公里。车轮滚过的路，也成了相册的一部分。"
    elif distance_km:
        distance_desc = f"按城市坐标估算的轨迹里程，大约 {_fmt(distance_km)} 公里。"
    else:
        distance_desc = "这一年的足迹还没有连成路线，故事仍在继续。"
    stats.append({"idx": "D", "label": "DISTANCE / 里程", "value": distance_km, "display": _fmt(distance_km), "unit": "公里", "desc": distance_desc})
    ticker_items = [{"value": str(c), "label": f"次{t}"} for t, c in top_tags_all[:8]]
    ticker_items.extend([
        {"value": _fmt(n), "label": "次快门"},
        {"value": str(real_city_count), "label": "座城市"},
        {"value": _fmt(distance_km), "label": "公里"},
        {"value": f"{palette[0]['pct']}%", "label": f"是{palette[0]['name']}"},
    ])

    name_html = ptype["nameHtml"]
    headline_palette = f"今年，你的相册<br><em>{'偏冷' if is_cool else '偏暖'}。</em>"
    headline_cities = (
        f'<span class="orange-text">{real_city_count}</span> 座城市，<br>'
        f'<span class="num-serif">{_fmt(distance_km)}</span> 公里。'
    )
    if real_city_count:
        cities_intro = (
            f"从{west['name']}到{east['name']}，{real_city_count} 座城市留下了带坐标的照片"
            + (f"；还有 {unlocated} 张照片，没有记录地点" if unlocated else "")
            + "。每一次出发，都被相册悄悄记了下来。"
        )
    else:
        cities_intro = f"这一年的 {n} 张照片暂时没有带上地点坐标。等下一次出发，让相册替你记住走过的路。"
    legend_text = " · ".join(filter(None, [
        f"{len(tickets)} 张车票 · {_fmt(distance_km)} km" if distance_is_ticket and tickets else (f"轨迹约 {_fmt(distance_km)} km" if distance_km else ""),
        f"{unlocated} 张未记录地点" if unlocated else "",
    ]))
    subline = (
        f"平均每 {max(1, round(365 / max(n, 1)))} 天，就有 1 次按下快门。"
        + (f"大多数时候，你拍的是{'、'.join('「' + t + '」' for t in top_tags[:3])}。" if top_tags else "每一次按下快门，都是这一年留下的坐标。")
    )
    stamp = f"ROLL {str(n).zfill(3)} / {(model_short if top_model else 'MEMORY ARCHIVE').upper()} / {year}"

    wall_sub = (
        f"从 {_fmt(n)} 张照片里，按质量分、记忆分与题材多样性挑出 {len(wall_items)} 张，"
        + (f"并过滤掉 {wall_removed} 张构图或题材相似的重复照片，" if wall_removed > 0 else "并已完成相似去重，")
        + "挂上这面墙。"
    )
    wall_criteria = [
        f"质量均分 {wall_avg_quality}", f"记忆均分 {wall_avg_memory}",
        f"{wall_family_count} 类题材", f"{wall_city_count} 座城市",
        f"已过滤 {wall_removed} 张相似" if wall_removed > 0 else "相似去重",
    ]
    gallery_count = len(gallery)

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
        },
        "wall": {
            "kicker": f"TRAILSNAP ANNUAL WALL / {year}",
            "total": _fmt(n), "count": len(wall_items),
            "avgQuality": wall_avg_quality, "avgMemory": wall_avg_memory,
            "families": wall_family_count, "cities": wall_city_count,
            "removedSimilar": wall_removed, "sub": wall_sub, "criteria": wall_criteria, "items": wall_items,
        },
        "hero": {
            "volume": "VOL. 04",
            "sideNote": f"TRAILSNAP LOCAL ARCHIVE · {_fmt(total_photos_all)} FRAMES · {year}",
            "lede": f"有些瞬间，拍照时并不知道它会成为年度记忆。现在，我们把 {year} 重新冲洗一遍。",
            "stageNote": f"LOCAL ARCHIVE · {_fmt(n)} FRAMES · {year}",
            "cover": cover_a, "coverSub": cover_sub_a,
        },
        "overview": {
            "kicker": f"如果把 {year} 摊开，它大概有这么厚——",
            "subline": subline, "stamp": stamp, "collage": collage, "stats": stats, "ticker": ticker_items,
        },
        "months": [{"m": m["m"], "count": m["count"], "note": m["note"]} for m in months],
        "rhythm": {
            "peakIdx": peak_idx, "peakMonthName": peak["name"], "peakCount": peak_count,
            "peakShare": peak_share, "aside": peak_note,
            "peakLabel": f"{MONTH_EN[peak_idx]} / {peak_count} 张" if peak_count else f"{MONTH_EN[peak_idx]} / 0 张",
            "peakNote": months[peak_idx]["note"], "max": chart_max,
            "insights": [
                {
                    "top": "01 / SHARP HOUR", "b": f"{_pad2(peak_hour)}:00",
                    "val": str(round(peak_hour_share)), "unit": "%",
                    "title": f"的照片拍在 {_pad2(peak_hour)}:00 这一小时",
                    "desc": f"全年有 {peak_hour_count} 张照片诞生在这个小时。{hour_note}",
                },
                {
                    "top": "02 / BUSIEST DAY", "b": busiest_display, "val": str(busiest_count), "unit": "次",
                    "title": "最丰收的一天", "desc": f"一天拍下 {busiest_count} 张，是全年最密集的一次记录。",
                },
                {
                    "top": "03 / WEEKEND ESCAPE", "b": "SAT / SUN", "val": str(round(weekend_pct)), "unit": "%",
                    "title": "的照片拍在周末",
                    "desc": f"全年有 {weekend_count} 张拍在周六和周日。工作日，大概都在为出发蓄力。",
                },
            ],
        },
        "palette": {
            "metaRight": f"READ FROM {_fmt(n)} PHOTOS",
            "headlineHtml": headline_palette,
            "aside": f"我们读完了 {_fmt(n)} 张照片的颜色。{year} 的关键词，是" + "、".join("「" + name + "」" for name in top_palette_names) + "。",
            "tempChip": {
                "label": "COOL TONE" if is_cool else "WARM TONE",
                "value": f"{cool_share if is_cool else warm_share}%",
                "note": f"蓝与绿占全年的 {cool_share}%" if is_cool else f"橙与奶油白占全年的 {warm_share}%",
            },
            "colors": palette,
        },
        "cities": {
            "metaRight": f"{real_city_count} CITIES / {_fmt(distance_km)} KM",
            "headlineHtml": headline_cities, "intro": cities_intro,
            "mapLabel": f"{year} · {real_city_count} CITIES · {_fmt(distance_km)} KM",
            "mapCoord": f"{north['lat']:.1f}°N / {east['lng']:.1f}°E",
            "legendText": legend_text,
            "list": [
                {k: c[k] for k in ("id", "name", "en", "x", "y", "pos", "lx", "ly", "major", "photos", "days", "share", "coord", "note")} | {"tags": c["tags"] or ["日常"]}
                for c in city_list
            ],
            "defaultId": default_city["id"], "route": route,
            "extremes": [
                {"label": "最北 / NORTH", "city": north["name"], "val": f"{north['lat']:.1f}°N"},
                {"label": "最南 / SOUTH", "city": south["name"], "val": f"{south['lat']:.1f}°N"},
                {"label": "最西 / WEST", "city": west["name"], "val": f"{west['lng']:.1f}°E"},
                {"label": "最东 / EAST", "city": east["name"], "val": f"{east['lng']:.1f}°E"},
            ],
            "far": {
                "label": "拍得最多的一座城", "value": f"{default_city['photos']} 张",
                "sub": f"{default_city['name']} · 占全年的 {default_city['share']}%",
            },
        },
        "photos": {
            "metaRight": f"{1 + gallery_count} SELECTED FROM {_fmt(n)}",
            "selectedCount": 1 + gallery_count, "feature": feature, "gallery": gallery, "lightbox": lightbox,
        },
        "persona": {
            "nameHtml": name_html, "flatName": ptype["flatName"], "en": ptype["en"], "desc": ptype["desc"],
            "tags": ptype["tags"], "serial": f"NO. TS-{year}-{str(n).zfill(4)}", "radar": radar,
            "facts": persona_facts, "keywords": top_tags[:6], "quote": ptype["quote"],
            "disclaimer": f"人格由本地相册 {_fmt(n)} 张照片的评分、标签、色彩与拍摄时间自动计算 · 仅作趣味解读",
        },
        "outro": {
            "footNote": f"© {year} TrailSnap · 基于你的本地相册数据生成 · 共 {_fmt(n)} 张照片",
            "strip": [
                {"zh": "继续出发", "en": "GO SOMEWHERE"}, {"zh": "多抬头", "en": "LOOK UP MORE"},
                {"zh": "常见面", "en": "SEE YOU SOON"}, {"zh": "慢一点", "en": "TAKE IT SLOW"},
                {"zh": "保持好奇", "en": "STAY CURIOUS"}, {"zh": f"{year + 1} 见", "en": "NEXT ROLL"},
            ],
            "shareText": (
                f"在 TrailSnap 的 {year} 里，我拍下 {_fmt(n)} 张照片，走过 {real_city_count} 座城市，攒下 {_fmt(distance_km)} 公里。\n"
                f"年度色是{palette[0]['name']}与{palette[min(1, len(palette) - 1)]['name']}，影像人格是「{ptype['flatName']}」。\n"
                f"{year} 已经冲洗完成，{year + 1} 继续按下快门。\n#TrailSnap #年度相册报告"
            ),
        },
    }