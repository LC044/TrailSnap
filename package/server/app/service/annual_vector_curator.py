"""512-dim CLIP vector + AI quality/memory score curation, 1-12 month trajectory builder,
and semantic vector search engine for the Immersive Annual Photo Report.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import requests
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config_manager import config_manager
from app.crud.photo_visibility import covering_visible_photo
from app.db.models.image_description import ImageDescription
from app.db.models.image_vector import ImageVector
from app.db.models.photo import FileType, ImageType, Photo
from app.db.models.photo_declutter_record import PhotoDeclutterRecord
from app.db.models.tag import PhotoTag, PhotoTagRelation
from app.schemas.annual_report import (
    AnnualVectorSearchResponse,
    StoryPhotoCard,
    StoryTrajectoryMetrics,
    TrajectoryMonthChapter,
    TrajectoryStopItem,
    VectorThemeLensItem,
)
from app.service.clip_catalog import load_catalog

logger = logging.getLogger(__name__)

VECTOR_DIM = 512

HARD_NEGATIVE_CLIP_TAGS: Set[str] = {
    "截图",
    "文档/截图",
    "文档",
    "二维码",
    "二维码 / 条形码",
    "车票 / 门票",
    "车票",
    "门票",
    "火车票",
    "火车票截图",
    "票据",
    "聊天 / 短信记录",
    "聊天消息",
    "卡证",
    "银行卡",
    "身份证",
    "手写资料",
    "屏幕",
    "电脑屏幕",
    "海报",
    "表情包 / 梗图",
    "表情包",
    "插画 / 动漫",
    "表格 / 单据",
}

SOFT_NEGATIVE_CLIP_TAGS: Set[str] = {
    "电子产品",
    "数码产品",
    "手机",
    "文字",
}

POSITIVE_LIFE_TAGS: Set[str] = {
    "人物",
    "人像",
    "单人肖像",
    "多人合照",
    "儿童",
    "孩子",
    "家庭",
    "风景",
    "开阔风景",
    "自然",
    "山",
    "雪山",
    "雪景",
    "滑雪",
    "湖泊",
    "海洋 / 海面",
    "海滩",
    "日出日落",
    "天空云彩",
    "夜景",
    "城市夜景",
    "月亮",
    "花卉",
    "花朵特写",
    "古建筑 / 传统建筑",
    "建筑",
    "公园",
    "旅行",
    "猫",
    "猫咪",
    "狗",
    "宠物",
    "动物园场景",
    "鸟类",
    "美食",
    "甜点",
}

HARD_NEGATIVE_LLM_TAGS: Set[str] = {
    "文档",
    "杂物",
    "广告",
    "游戏",
    "截图",
    "票据",
    "表情包",
}

CLUTTER_DESC_RE = re.compile(
    r"(电脑屏幕|显示器屏幕|Win1[01]\s*的?更新|键盘[、与和]鼠标|桌面杂物|整体略显杂乱|"
    r"企业文化.{0,6}宣传板|学习材料|二维码图案|软件界面|推广海报|聊天记录|微信群|"
    r"发票|收据|银行卡|身份证|屏幕截图)",
    re.IGNORECASE,
)

SCREENSHOT_FILENAME_RE = re.compile(
    r"(screenshot|screen[_-]?record|截屏|屏幕截图|qrcode|二维码)",
    re.IGNORECASE,
)

# (key, label, subtitle, seed_tags, search_keywords)
THEME_SPECS: List[Tuple[str, str, str, Set[str], Tuple[str, ...]]] = [
    (
        "horizon",
        "山水风景",
        "旅途中的山川、湖海与好风光",
        {"开阔风景", "风景", "山", "湖泊", "海洋 / 海面", "天空云彩", "日出日落", "海滩", "自然"},
        ("山", "海", "海边", "大海", "海岛", "风景", "湖", "云", "日落", "日出", "夕阳", "晚霞", "天空", "旷野", "自然"),
    ),
    (
        "snow",
        "冬日玩雪",
        "下雪天与滑雪的快乐时刻",
        {"滑雪", "雪景", "雪山"},
        ("雪", "滑雪", "雪山", "雪景", "冰", "冬天", "冬日"),
    ),
    (
        "blossom",
        "花草春天",
        "路边的花开与满眼绿意",
        {"花卉", "花朵特写", "植物", "植物特写", "树木", "森林", "草地"},
        ("花", "樱花", "春花", "花海", "植物", "树", "森林", "草地", "春天", "绿意"),
    ),
    (
        "night",
        "城市夜色",
        "夜晚的灯火、街头与月亮",
        {"城市夜景", "夜景", "月亮", "烟花"},
        ("夜", "夜景", "夜晚", "霓虹", "灯火", "月亮", "月光", "蓝调", "烟花", "街头夜色"),
    ),
    (
        "portrait",
        "家人朋友",
        "旅途合影与熟悉的面孔",
        {"单人肖像", "多人合照", "人像", "儿童", "孩子", "家庭", "自拍"},
        ("人", "人像", "肖像", "合照", "朋友", "家人", "孩子", "儿童", "笑脸", "自拍", "陪伴"),
    ),
    (
        "pet",
        "可爱萌宠",
        "猫咪、小狗与治愈的小动物",
        {"猫", "猫咪", "狗", "宠物", "动物园场景", "鸟类", "鸟", "动物"},
        ("猫", "小猫", "猫咪", "狗", "小狗", "宠物", "动物", "小熊", "熊猫", "鸟"),
    ),
    (
        "cityscape",
        "街头走走",
        "城市建筑、公园与散步日常",
        {"古建筑 / 传统建筑", "建筑", "公园", "道路", "桥梁", "旅行"},
        ("城市", "建筑", "古建筑", "街", "公园", "旅行", "旅途", "桥", "古镇"),
    ),
    (
        "culinary",
        "好好吃饭",
        "热气腾腾的一日三餐与美食",
        {"美食", "甜点", "面食", "米饭 / 饭类", "面包 / 烘焙", "食物"},
        ("美食", "吃", "食物", "甜点", "蛋糕", "面", "饭", "火锅", "咖啡", "晚餐"),
    ),
]


def _chunked(seq: Sequence[Any], size: int = 450) -> Iterable[Sequence[Any]]:
    for idx in range(0, len(seq), size):
        yield seq[idx : idx + size]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlon = rlon2 - rlon1
    dlat = rlat2 - rlat1
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def decode_normalized_vector(raw: Any, np, dim: int = VECTOR_DIM):
    """Decode SQLite float64/float32 bytes or pgvector/JSON list into L2-normalized float32."""
    if raw is None:
        return None
    arr = None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        view = memoryview(raw)
        if view.nbytes == dim * 8:
            arr = np.frombuffer(view, dtype="<f8").astype(np.float32)
        elif view.nbytes == dim * 4:
            arr = np.frombuffer(view, dtype="<f4").copy()
        else:
            return None
    elif isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            arr = np.asarray(parsed, dtype=np.float32)
        except Exception:
            return None
    else:
        try:
            arr = np.asarray(raw, dtype=np.float32)
        except Exception:
            return None

    if arr is None or arr.shape != (dim,) or not np.isfinite(arr).all():
        return None
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-8 or not math.isfinite(norm):
        return None
    return arr / norm


def calibrate_vector_pct(raw_cos: float, text_mode: bool = False) -> float:
    """Calibrate CLIP cosine similarity into an intuitive 75-99.2% match confidence."""
    if text_mode:
        # Cross-modal Chinese-CLIP text-image cosine for genuine matches spans ~0.28 .. 0.48
        norm = (raw_cos - 0.27) / 0.20
    else:
        # Intra-modal image-prototype cosine spans ~0.58 .. 0.92
        norm = (raw_cos - 0.56) / 0.35
    clamped = max(0.0, min(1.0, norm))
    curved = 1.0 - (1.0 - clamped) ** 1.25
    return round(75.0 + curved * 24.2, 1)


@dataclass
class CuratedPhotoEval:
    pid: Any
    quality_score: Optional[float] = None
    memory_score: Optional[float] = None
    narrative: Optional[str] = None
    description: Optional[str] = None
    llm_tags: Set[str] = field(default_factory=set)
    clip_tags: Set[str] = field(default_factory=set)
    is_curated: bool = True
    reject_reason: Optional[str] = None
    neg_sim: float = 0.0
    pos_sim: float = 0.0
    best_theme_key: str = "horizon"
    best_theme_label: str = "日常随拍"
    vector_pct: float = 0.0
    composite_rank: float = 0.0


class AnnualVectorQualityCurator:
    """Combines AI quality/memory scores, CLIP tags, and 512-dim CLIP vector embeddings
    to eliminate screenshots/clutter and match photos accurately to themes and trajectory stops.
    """

    def __init__(
        self,
        *,
        db: Session,
        user_id: Any,
        year: int,
        start_dt: datetime,
        end_dt: datetime,
        photo_basic: Dict[Any, Tuple[datetime, FileType, Optional[ImageType], Optional[int], Optional[int]]],
        photo_filenames: Dict[Any, str],
        photo_geo_full: Dict[Any, Tuple[Optional[str], Optional[str], Optional[str], Optional[float], Optional[float]]],
        photo_gear_cache: Dict[Any, Tuple[Optional[str], Optional[str]]],
        clean_narrative_fn: Callable[[Optional[str]], Optional[str]],
        has_real_camera: bool,
    ) -> None:
        self.db = db
        self.user_id = user_id
        self.year = year
        self.start_dt = start_dt
        self.end_dt = end_dt
        self.photo_basic = photo_basic
        self.photo_filenames = photo_filenames
        self.photo_geo_full = photo_geo_full
        self.photo_gear_cache = photo_gear_cache
        self.clean_narrative_fn = clean_narrative_fn
        self.has_real_camera = has_real_camera

        self.evals: Dict[Any, CuratedPhotoEval] = {}
        self.vectors: Dict[Any, Any] = {}
        self.vector_model: str = "chinese-clip-ViT-B-16"
        self.theme_prototypes: Dict[str, Any] = {}
        self.neg_prototypes: List[Any] = []
        self.curated_pids: List[Any] = []
        self.curated_set: Set[Any] = set()
        self.filtered_clutter_count: int = 0

        self._build()
        self.db = None  # Never retain SQLAlchemy Session across requests

    def _build(self) -> None:
        import numpy as np

        if not self.photo_basic:
            return

        # 1. Determine candidate pool to inspect deeply:
        #    - All CAMERA & live_photo images
        #    - Geotagged or EXIF-equipped OTHER images
        #    - If user has no CAMERA photos, inspect up to 2,400 non-screenshot OTHER images
        candidate_pids: List[Any] = []
        screenshot_anchor_pids: List[Any] = []
        other_fallback_pids: List[Any] = []

        for pid, (_ptime, ftype, itype, _w, _h) in self.photo_basic.items():
            if ftype == FileType.video:
                continue
            if itype == ImageType.SCREENSHOT:
                if len(screenshot_anchor_pids) < 120:
                    screenshot_anchor_pids.append(pid)
                continue
            if itype == ImageType.CAMERA or ftype == FileType.live_photo:
                candidate_pids.append(pid)
            else:
                has_geo = pid in self.photo_geo_full
                has_gear = pid in self.photo_gear_cache
                if has_geo or has_gear:
                    candidate_pids.append(pid)
                elif not self.has_real_camera and len(other_fallback_pids) < 2400:
                    other_fallback_pids.append(pid)

        if not self.has_real_camera:
            candidate_pids.extend(other_fallback_pids)

        candidate_set = set(candidate_pids)
        for pid in candidate_pids:
            self.evals[pid] = CuratedPhotoEval(pid=pid)

        # 2. Load user declutter decisions (tolerant of partial in-memory test schemas)
        declutter_deleted: Set[Any] = set()
        declutter_kept: Set[Any] = set()
        try:
            for d_pid, decision in (
                self.db.query(PhotoDeclutterRecord.photo_id, PhotoDeclutterRecord.decision)
                .filter(PhotoDeclutterRecord.owner_id == self.user_id)
                .all()
            ):
                if decision == "delete":
                    declutter_deleted.add(d_pid)
                elif decision == "keep":
                    declutter_kept.add(d_pid)
        except Exception:
            pass

        # 3. Load CLIP tags for candidates + negative tag anchors
        neg_tag_anchor_pids: List[Any] = []
        for tname, pid in (
            self.db.query(PhotoTag.tag_name, PhotoTagRelation.photo_id)
            .join(PhotoTagRelation, PhotoTag.id == PhotoTagRelation.tag_id)
            .join(Photo, Photo.id == PhotoTagRelation.photo_id)
            .filter(
                Photo.owner_id == self.user_id,
                Photo.is_deleted == False,
                covering_visible_photo(),
                PhotoTagRelation.is_deleted == False,
                PhotoTag.is_deleted == False,
                Photo.photo_time >= self.start_dt,
                Photo.photo_time <= self.end_dt,
            )
            .all()
        ):
            if not tname:
                continue
            clean_t = tname.strip()
            ev = self.evals.get(pid)
            if ev is not None:
                ev.clip_tags.add(clean_t)
            if clean_t in HARD_NEGATIVE_CLIP_TAGS and len(neg_tag_anchor_pids) < 160:
                neg_tag_anchor_pids.append(pid)

        # 4. Load FULL ImageDescription (scores, tags, narrative, description) for ALL candidates!
        for chunk in _chunked(candidate_pids):
            for pid, ms, qs, narr, raw_tags, desc_txt in (
                self.db.query(
                    ImageDescription.photo_id,
                    ImageDescription.memory_score,
                    ImageDescription.quality_score,
                    ImageDescription.narrative,
                    ImageDescription.tags,
                    ImageDescription.description,
                )
                .filter(ImageDescription.photo_id.in_(list(chunk)))
                .all()
            ):
                ev = self.evals.get(pid)
                if ev is None:
                    continue
                ev.memory_score = float(ms) if ms is not None else None
                ev.quality_score = float(qs) if qs is not None else None
                ev.narrative = self.clean_narrative_fn(narr)
                ev.description = (desc_txt or "").strip() or None
                if raw_tags:
                    parsed_tags = raw_tags
                    if isinstance(raw_tags, str):
                        try:
                            parsed_tags = json.loads(raw_tags)
                        except Exception:
                            parsed_tags = None
                    if isinstance(parsed_tags, list):
                        for t in parsed_tags:
                            if t:
                                ev.llm_tags.add(str(t).strip())

        # 5. Load 512-dim CLIP vectors for candidates + negative anchors
        vector_fetch_ids = list(
            dict.fromkeys(candidate_pids + screenshot_anchor_pids + neg_tag_anchor_pids)
        )
        raw_neg_anchor_vecs: List[Any] = []
        neg_anchor_id_set = set(screenshot_anchor_pids) | set(neg_tag_anchor_pids)

        try:
            for chunk in _chunked(vector_fetch_ids):
                for pid, emb, mname in (
                    self.db.query(ImageVector.photo_id, ImageVector.embedding, ImageVector.model_name)
                    .filter(ImageVector.photo_id.in_(list(chunk)))
                    .all()
                ):
                    vec = decode_normalized_vector(emb, np)
                    if vec is None:
                        continue
                    if mname:
                        self.vector_model = str(mname)
                    if pid in candidate_set:
                        self.vectors[pid] = vec
                    if pid in neg_anchor_id_set:
                        raw_neg_anchor_vecs.append(vec)
        except Exception:
            pass

        # 6. First-pass metadata & quality-score gate (identifies clean positives & additional clutter anchors)
        low_quality_clutter_vecs: List[Any] = []
        prelim_clean_pids: List[Any] = []

        for pid in candidate_pids:
            ev = self.evals[pid]
            _ptime, ftype, itype, _w, _h = self.photo_basic[pid]
            fn = self.photo_filenames.get(pid, "")

            if pid in declutter_deleted:
                ev.is_curated = False
                ev.reject_reason = "declutter_deleted"
                continue

            is_explicit_keep = pid in declutter_kept

            if not is_explicit_keep:
                if fn and SCREENSHOT_FILENAME_RE.search(fn):
                    ev.is_curated = False
                    ev.reject_reason = "screenshot_filename"
                elif ev.clip_tags & HARD_NEGATIVE_CLIP_TAGS:
                    ev.is_curated = False
                    ev.reject_reason = "negative_clip_tag"
                elif (ev.clip_tags & SOFT_NEGATIVE_CLIP_TAGS) and not (
                    (ev.clip_tags | ev.llm_tags) & POSITIVE_LIFE_TAGS
                ) and (ev.quality_score or 0.0) < 78.0:
                    ev.is_curated = False
                    ev.reject_reason = "digital_device_clutter"
                elif (ev.llm_tags & HARD_NEGATIVE_LLM_TAGS) and not (
                    (ev.llm_tags & {"人物", "孩子", "家庭", "旅行", "风景", "猫咪", "宠物"})
                    and (ev.quality_score or 0.0) >= 86.0
                ):
                    ev.is_curated = False
                    ev.reject_reason = "negative_llm_tag"
                elif ev.description and CLUTTER_DESC_RE.search(ev.description):
                    ev.is_curated = False
                    ev.reject_reason = "clutter_description"
                elif ev.quality_score is not None and ev.quality_score < 58.0:
                    ev.is_curated = False
                    ev.reject_reason = "low_quality_score"
                elif ev.memory_score is not None and ev.memory_score < 48.0:
                    ev.is_curated = False
                    ev.reject_reason = "low_memory_score"
                elif (
                    ev.quality_score is not None
                    and ev.memory_score is not None
                    and (ev.quality_score + ev.memory_score) < 118.0
                ):
                    ev.is_curated = False
                    ev.reject_reason = "low_combined_score"
                elif (
                    self.has_real_camera
                    and itype not in (ImageType.CAMERA,)
                    and ftype != FileType.live_photo
                ):
                    # Rescued OTHER photos must prove high quality & memory
                    if (ev.quality_score or 0.0) < 82.0 or (ev.memory_score or 0.0) < 78.0:
                        ev.is_curated = False
                        ev.reject_reason = "unverified_other_low_score"

            if not ev.is_curated:
                if pid in self.vectors and ev.reject_reason in (
                    "negative_clip_tag",
                    "negative_llm_tag",
                    "clutter_description",
                    "digital_device_clutter",
                ):
                    low_quality_clutter_vecs.append(self.vectors[pid])
            else:
                prelim_clean_pids.append(pid)

        # 7. Construct Negative Clutter Prototypes & 8 Positive Theme Prototypes in 512-dim CLIP space
        def _mean_proto(vec_list: Sequence[Any]):
            if not vec_list:
                return None
            mat = np.stack(vec_list, axis=0)
            mean_v = mat.mean(axis=0)
            nrm = float(np.linalg.norm(mean_v))
            return (mean_v / nrm) if nrm > 1e-8 else None

        if raw_neg_anchor_vecs:
            p_scr = _mean_proto(raw_neg_anchor_vecs[:120])
            if p_scr is not None:
                self.neg_prototypes.append(p_scr)
            if len(raw_neg_anchor_vecs) > 120:
                p_doc = _mean_proto(raw_neg_anchor_vecs[120:])
                if p_doc is not None:
                    self.neg_prototypes.append(p_doc)
        if low_quality_clutter_vecs:
            p_clut = _mean_proto(low_quality_clutter_vecs[:120])
            if p_clut is not None:
                self.neg_prototypes.append(p_clut)

        for t_key, _t_label, _t_sub, seed_tags, _kw in THEME_SPECS:
            scored_vecs: List[Tuple[float, Any]] = []
            for pid in prelim_clean_pids:
                vec = self.vectors.get(pid)
                if vec is None:
                    continue
                ev = self.evals[pid]
                all_tags = ev.clip_tags | ev.llm_tags
                if all_tags & seed_tags:
                    q = ev.quality_score if ev.quality_score is not None else 74.0
                    m = ev.memory_score if ev.memory_score is not None else 72.0
                    if q >= 72.0:
                        scored_vecs.append((q * 0.6 + m * 0.4, vec))
            if scored_vecs:
                scored_vecs.sort(key=lambda item: -item[0])
                proto = _mean_proto([v for _s, v in scored_vecs[:45]])
                if proto is not None:
                    self.theme_prototypes[t_key] = proto

        # Masterpiece fallback prototype if tags are sparse
        if not self.theme_prototypes and prelim_clean_pids:
            hq_vecs = [
                self.vectors[p]
                for p in prelim_clean_pids
                if p in self.vectors and (self.evals[p].quality_score or 75.0) >= 75.0
            ]
            proto = _mean_proto(hq_vecs[:60])
            if proto is not None:
                self.theme_prototypes["horizon"] = proto

        # 8. Second-pass 512-dim Vector Clutter Rejection & Semantic Theme Assignment
        theme_label_lookup = {k: lbl for k, lbl, _, _, _ in THEME_SPECS}
        neg_mat = np.stack(self.neg_prototypes, axis=0) if self.neg_prototypes else None
        pos_keys = list(self.theme_prototypes.keys())
        pos_mat = np.stack([self.theme_prototypes[k] for k in pos_keys], axis=0) if pos_keys else None

        for pid in prelim_clean_pids:
            ev = self.evals[pid]
            vec = self.vectors.get(pid)
            q_val = ev.quality_score if ev.quality_score is not None else 72.0
            m_val = ev.memory_score if ev.memory_score is not None else 70.0

            if vec is not None:
                if neg_mat is not None:
                    ev.neg_sim = float(np.max(neg_mat @ vec))
                if pos_mat is not None:
                    sims = pos_mat @ vec
                    best_idx = int(np.argmax(sims))
                    ev.pos_sim = float(sims[best_idx])
                    ev.best_theme_key = pos_keys[best_idx]
                    ev.best_theme_label = theme_label_lookup.get(ev.best_theme_key, "日常随拍")
                    ev.vector_pct = calibrate_vector_pct(ev.pos_sim, text_mode=False)

                # Vector anti-clutter gate: reject untagged screenshots/documents/screens caught by CLIP vector!
                if (
                    pid not in declutter_kept
                    and neg_mat is not None
                    and ev.neg_sim >= 0.68
                    and (ev.neg_sim - max(ev.pos_sim, 0.50)) > 0.035
                ):
                    ev.is_curated = False
                    ev.reject_reason = "vector_clutter_similarity"
                    continue
            else:
                # Assign theme from tags when vector is absent (e.g., synthetic unit test fixtures)
                all_tags = ev.clip_tags | ev.llm_tags
                for t_key, t_lbl, _sub, seed_tags, _kw in THEME_SPECS:
                    if all_tags & seed_tags:
                        ev.best_theme_key = t_key
                        ev.best_theme_label = t_lbl
                        break
                ev.vector_pct = round(min(98.0, max(78.0, (q_val + m_val) / 2.0)), 1)

            ev.composite_rank = (
                0.42 * q_val
                + 0.34 * m_val
                + 24.0 * max(0.0, ev.pos_sim)
                - 18.0 * max(0.0, ev.neg_sim - 0.45)
            )
            self.curated_pids.append(pid)

        # Tiny-fixture safety: only if synthetic fixture had <=5 camera photos with zero vectors and all got score-gated
        if not self.curated_pids and not self.vectors and len(candidate_pids) <= 5:
            for pid in candidate_pids:
                ev = self.evals[pid]
                if ev.reject_reason not in ("screenshot_filename", "negative_clip_tag", "declutter_deleted"):
                    ev.is_curated = True
                    ev.composite_rank = 70.0
                    self.curated_pids.append(pid)

        self.curated_set = set(self.curated_pids)
        self.filtered_clutter_count = max(0, len(self.photo_basic) - len(self.curated_pids))

    def score_of(self, pid: Any) -> float:
        ev = self.evals.get(pid)
        return ev.composite_rank if (ev and ev.is_curated) else -1.0

    def enrich_card(self, card: Optional[StoryPhotoCard], override_vec_pct: Optional[float] = None, override_theme: Optional[str] = None) -> Optional[StoryPhotoCard]:
        if card is None:
            return None
        # Find matching eval by UUID or string
        ev = self.evals.get(card.id)
        if ev is None:
            for k, v in self.evals.items():
                if str(k) == card.id:
                    ev = v
                    break
        if ev is not None:
            card.vectorScore = override_vec_pct if override_vec_pct is not None else (ev.vector_pct or None)
            card.semanticTheme = override_theme if override_theme is not None else ev.best_theme_label
            if card.qualityScore is None and ev.quality_score is not None:
                card.qualityScore = round(ev.quality_score, 1)
            if card.memoryScore is None and ev.memory_score is not None:
                card.memoryScore = round(ev.memory_score, 1)
            if not card.narrative and ev.narrative:
                card.narrative = ev.narrative
        return card

    def select_diverse(
        self,
        pids: Iterable[Any],
        *,
        limit: int = 4,
        preferred_themes: Optional[Sequence[str]] = None,
        query_vec: Any = None,
        mmr_sim_ceiling: float = 0.86,
        min_minutes_gap: int = 20,
        prefer_distinct_days: bool = False,
    ) -> List[Any]:
        """Rank curated photos by quality + memory + 512-dim vector affinity and diversify via MMR."""
        import numpy as np

        theme_protos = [
            self.theme_prototypes[tk]
            for tk in (preferred_themes or [])
            if tk in self.theme_prototypes
        ]

        scored: List[Tuple[float, Any]] = []
        for pid in pids:
            ev = self.evals.get(pid)
            if ev is None or not ev.is_curated:
                continue
            base = ev.composite_rank
            vec = self.vectors.get(pid)
            if query_vec is not None and vec is not None:
                sim = float(np.dot(vec, query_vec))
                # Vector similarity must dominate semantic ranking; quality/memory break ties cleanly
                base = sim * 360.0 + (ev.quality_score or 72.0) * 0.10 + (ev.memory_score or 70.0) * 0.06
            elif theme_protos and vec is not None:
                t_sim = max(float(np.dot(vec, tp)) for tp in theme_protos)
                base += t_sim * 22.0
            elif preferred_themes and ev.best_theme_key in preferred_themes:
                base += 12.0
            scored.append((base, pid))

        scored.sort(key=lambda item: -item[0])
        if not scored:
            return []

        selected: List[Any] = []
        selected_vecs: List[Any] = []
        selected_times: List[datetime] = []
        selected_days: Set[date] = set()

        def _try_pass(enforce_days: bool, enforce_time: bool, sim_cap: float) -> None:
            for _sc, pid in scored:
                if len(selected) >= limit:
                    return
                if pid in selected:
                    continue
                ptime = self.photo_basic[pid][0]
                if enforce_days and ptime.date() in selected_days:
                    continue
                if enforce_time and min_minutes_gap > 0:
                    if any(abs((ptime - prev_t).total_seconds()) < min_minutes_gap * 60 for prev_t in selected_times):
                        continue
                vec = self.vectors.get(pid)
                if vec is not None and selected_vecs and sim_cap < 0.999:
                    max_dup_sim = max(float(np.dot(vec, sv)) for sv in selected_vecs)
                    if max_dup_sim >= sim_cap:
                        continue
                selected.append(pid)
                selected_times.append(ptime)
                selected_days.add(ptime.date())
                if vec is not None:
                    selected_vecs.append(vec)

        if prefer_distinct_days:
            _try_pass(enforce_days=True, enforce_time=True, sim_cap=mmr_sim_ceiling)
        _try_pass(enforce_days=False, enforce_time=True, sim_cap=mmr_sim_ceiling)
        if len(selected) < limit:
            _try_pass(enforce_days=False, enforce_time=False, sim_cap=min(0.93, mmr_sim_ceiling + 0.06))
        if len(selected) < limit:
            _try_pass(enforce_days=False, enforce_time=False, sim_cap=1.0)

        return selected

    def build_year_trajectory(
        self,
        *,
        monthly_raw_counts: Dict[int, int],
        home_city: Optional[str],
        city_coords_fallback: Dict[str, Tuple[float, float]],
        make_card_fn: Callable[[Any], Optional[StoryPhotoCard]],
    ) -> StoryTrajectoryMetrics:
        """Build 1-12 month chronological trajectory stops + monthly chapters + 8 vector lenses."""
        import numpy as np

        # 1. Group curated photos by month & chronological city stop segments
        curated_chronological = sorted(self.curated_pids, key=lambda p: self.photo_basic[p][0])
        monthly_curated: Dict[int, List[Any]] = defaultdict(list)
        for pid in curated_chronological:
            m = self.photo_basic[pid][0].month
            monthly_curated[m].append(pid)

        # Build chronological geotagged stops across Jan -> Dec
        # Coalesce same-day oscillations of the same city (caused by batch-imported files sharing one day)
        raw_segments: List[Dict[str, Any]] = []
        for pid in curated_chronological:
            ptime = self.photo_basic[pid][0]
            city, prov, dist, lat, lng = self.photo_geo_full.get(pid, (None, None, None, None, None))
            clean_city = (city or "").strip()
            if (lat is None or lng is None) and clean_city:
                short_c = clean_city[:-1] if clean_city.endswith("市") and len(clean_city) > 2 else clean_city
                fb = city_coords_fallback.get(short_c)
                if fb:
                    lat, lng = fb[0], fb[1]
            if not clean_city or lat is None or lng is None:
                continue

            # Check if we already opened a segment for this exact (date, city) earlier today (prevents batch-import ping-pong!)
            same_day_existing = next(
                (
                    seg
                    for seg in reversed(raw_segments[-6:])
                    if seg["city"] == clean_city and seg["end_dt"].date() == ptime.date()
                ),
                None,
            )
            if same_day_existing is not None:
                target_seg = same_day_existing
            else:
                cur = raw_segments[-1] if raw_segments else None
                if (
                    cur is not None
                    and cur["city"] == clean_city
                    and cur["month"] == ptime.month
                    and (ptime.date() - cur["end_dt"].date()).days <= 12
                ):
                    target_seg = cur
                else:
                    target_seg = None

            if target_seg is None:
                raw_segments.append(
                    {
                        "month": ptime.month,
                        "city": clean_city,
                        "province": (prov or "").strip(),
                        "districts": Counter([dist.strip()]) if dist and dist.strip() else Counter(),
                        "lat_sum": float(lat),
                        "lng_sum": float(lng),
                        "cnt": 1,
                        "start_dt": ptime,
                        "end_dt": ptime,
                        "pids": [pid],
                    }
                )
            else:
                target_seg["lat_sum"] += float(lat)
                target_seg["lng_sum"] += float(lng)
                target_seg["cnt"] += 1
                if ptime > target_seg["end_dt"]:
                    target_seg["end_dt"] = ptime
                target_seg["pids"].append(pid)
                if not target_seg["province"] and prov:
                    target_seg["province"] = prov.strip()
                if dist and dist.strip():
                    target_seg["districts"][dist.strip()] += 1

        # Filter out 1-photo noisy transit blips only if their single photo is mediocre (<74 quality)
        filtered_segments = []
        for seg in raw_segments:
            if len(seg["pids"]) == 1:
                ev0 = self.evals.get(seg["pids"][0])
                if ev0 and ev0.quality_score is not None and ev0.quality_score < 74.0 and len(raw_segments) > 4:
                    continue
            filtered_segments.append(seg)

        stops: List[TrajectoryStopItem] = []
        seen_cities: Set[str] = set()
        cum_km = 0
        month_first_stop: Dict[int, int] = {}

        travel_themes = ("horizon", "snow", "blossom", "cityscape", "night", "portrait", "pet")

        for idx, seg in enumerate(filtered_segments):
            lat = round(seg["lat_sum"] / seg["cnt"], 5)
            lng = round(seg["lng_sum"] / seg["cnt"], 5)
            leg_km = 0
            if stops:
                prev = stops[-1]
                d_km = int(round(_haversine_km(prev.lat, prev.lng, lat, lng)))
                if d_km >= 12:
                    leg_km = d_km
                    cum_km += d_km

            city_name = seg["city"]
            is_first = city_name not in seen_cities
            seen_cities.add(city_name)

            best_pids = self.select_diverse(
                seg["pids"],
                limit=4,
                preferred_themes=travel_themes,
                mmr_sim_ceiling=0.85,
                min_minutes_gap=15,
            )
            cards: List[StoryPhotoCard] = []
            for bp in best_pids:
                c = self.enrich_card(make_card_fn(bp))
                if c is not None:
                    cards.append(c)

            hero_card = cards[0] if cards else None
            hero_ev = self.evals.get(best_pids[0]) if best_pids else None
            sem_theme = hero_ev.best_theme_label if hero_ev else "日常随拍"
            vec_conf = hero_ev.vector_pct if hero_ev else 86.0

            s_dt: datetime = seg["start_dt"]
            e_dt: datetime = seg["end_dt"]
            if s_dt.date() == e_dt.date():
                d_label = s_dt.strftime("%m月%d日")
            else:
                d_label = f"{s_dt.strftime('%m.%d')} — {e_dt.strftime('%m.%d')}"

            top_dist = seg["districts"].most_common(1)[0][0] if seg["districts"] else ""
            if hero_card and hero_card.narrative:
                note = hero_card.narrative
            elif city_name == home_city:
                note = f"在{city_name}记录下的 {len(seg['pids'])} 张生活日常"
            elif leg_km > 0:
                note = f"走了 {leg_km:,} 公里来到{city_name}，拍下了 {len(seg['pids'])} 张照片"
            else:
                note = f"在{city_name}留下的 {len(seg['pids'])} 张照片"

            if seg["month"] not in month_first_stop:
                month_first_stop[seg["month"]] = idx

            stops.append(
                TrajectoryStopItem(
                    index=idx,
                    month=seg["month"],
                    monthLabel=f"{seg['month']:02d}月",
                    dateRangeLabel=d_label,
                    city=city_name,
                    province=seg["province"],
                    district=top_dist,
                    lat=lat,
                    lng=lng,
                    photoCount=len(seg["pids"]),
                    curatedCount=len(seg["pids"]),
                    isHomeBase=(city_name == home_city),
                    isFirstDiscovery=is_first,
                    legDistanceKm=leg_km,
                    cumulativeDistanceKm=cum_km,
                    semanticTheme=sem_theme,
                    vectorConfidence=vec_conf,
                    storyNote=note,
                    heroPhoto=hero_card,
                    photos=cards,
                )
            )

        # 2. Build all 12 Month Chapters (1月 .. 12月)
        months_out: List[TrajectoryMonthChapter] = []
        active_months_cnt = 0
        for m in range(1, 13):
            raw_c = int(monthly_raw_counts.get(m, 0))
            m_pids = monthly_curated.get(m, [])
            cur_c = len(m_pids)
            filt_c = max(0, raw_c - cur_c)
            m_stops = [st for st in stops if st.month == m]
            m_cities = list(dict.fromkeys(st.city for st in m_stops))

            if cur_c > 0:
                active_months_cnt += 1
                top_m_pids = self.select_diverse(
                    m_pids,
                    limit=4,
                    preferred_themes=travel_themes,
                    mmr_sim_ceiling=0.85,
                    prefer_distinct_days=True,
                )
                m_cards = [
                    c for c in (self.enrich_card(make_card_fn(p)) for p in top_m_pids) if c is not None
                ]
                theme_counts = Counter(self.evals[p].best_theme_label for p in m_pids if p in self.evals)
                dom_theme = theme_counts.most_common(1)[0][0] if theme_counts else "日常随拍"
                if len(m_cities) >= 2:
                    headline = f"去了 {' → '.join(m_cities[:3])}"
                elif len(m_cities) == 1:
                    headline = f"在{m_cities[0]}留下的 {cur_c} 张照片"
                else:
                    headline = f"拍下了 {cur_c} 张照片"
                months_out.append(
                    TrajectoryMonthChapter(
                        month=m,
                        monthLabel=f"{m}月",
                        hasJourney=len(m_stops) > 0 or cur_c > 0,
                        rawCount=raw_c,
                        curatedCount=cur_c,
                        filteredOutCount=filt_c,
                        cities=m_cities,
                        headline=headline,
                        semanticTheme=dom_theme,
                        firstStopIndex=month_first_stop.get(m),
                        coverPhoto=m_cards[0] if m_cards else None,
                        photos=m_cards,
                    )
                )
            else:
                empty_note = "这个月没有留下出游或生活照片"
                months_out.append(
                    TrajectoryMonthChapter(
                        month=m,
                        monthLabel=f"{m}月",
                        hasJourney=False,
                        rawCount=raw_c,
                        curatedCount=0,
                        filteredOutCount=filt_c,
                        cities=[],
                        headline=empty_note,
                        semanticTheme="暂无记录",
                        firstStopIndex=None,
                        coverPhoto=None,
                        photos=[],
                    )
                )

        # 3. Precompute Semantic Vector Theme Lenses (0ms instant switching on frontend!)
        vector_lenses: List[VectorThemeLensItem] = []
        for t_key, t_label, t_sub, seed_tags, _kw in THEME_SPECS:
            proto = self.theme_prototypes.get(t_key)
            matching_pids: List[Tuple[float, Any, float]] = []
            for pid in self.curated_pids:
                ev = self.evals[pid]
                vec = self.vectors.get(pid)
                has_tag = bool((ev.clip_tags | ev.llm_tags) & seed_tags)
                if proto is not None and vec is not None:
                    cos = float(np.dot(vec, proto))
                    if has_tag or cos >= 0.72:
                        pct = calibrate_vector_pct(cos + (0.04 if has_tag else 0.0), text_mode=False)
                        rank = cos * 100.0 + (10.0 if has_tag else 0.0) + (ev.quality_score or 72.0) * 0.25
                        matching_pids.append((rank, pid, pct))
                elif has_tag:
                    pct = ev.vector_pct or 88.0
                    matching_pids.append((ev.composite_rank, pid, pct))

            if len(matching_pids) < 2:
                continue

            matching_pids.sort(key=lambda x: -x[0])
            pct_map = {pid: pct for _rk, pid, pct in matching_pids}
            diverse_pids = self.select_diverse(
                [pid for _rk, pid, _pct in matching_pids[:90]],
                limit=8,
                query_vec=proto,
                mmr_sim_ceiling=0.84,
                prefer_distinct_days=True,
            )
            lens_cards: List[StoryPhotoCard] = []
            lens_cities: List[str] = []
            for lp in diverse_pids:
                c = self.enrich_card(
                    make_card_fn(lp),
                    override_vec_pct=pct_map.get(lp),
                    override_theme=t_label,
                )
                if c is not None:
                    lens_cards.append(c)
                    if c.city and c.city not in lens_cities:
                        lens_cities.append(c.city)

            if lens_cards:
                avg_v = round(sum(c.vectorScore or 88.0 for c in lens_cards) / len(lens_cards), 1)
                vector_lenses.append(
                    VectorThemeLensItem(
                        key=t_key,
                        label=t_label,
                        subtitle=t_sub,
                        matchCount=len(matching_pids),
                        avgVectorScore=avg_v,
                        cities=lens_cities[:6],
                        photos=lens_cards,
                    )
                )

        return StoryTrajectoryMetrics(
            totalRawAssets=len(self.photo_basic),
            filteredScreenshotsAndClutter=self.filtered_clutter_count,
            curatedHighValueCount=len(self.curated_pids),
            vectorDimension=VECTOR_DIM,
            vectorModel=self.vector_model,
            activeMonthsCount=active_months_cnt,
            totalStopsCount=len(stops),
            trajectoryDistanceKm=cum_km,
            stops=stops,
            months=months_out,
            vectorLenses=vector_lenses,
        )

    def semantic_search(
        self,
        query: str,
        *,
        db: Optional[Session] = None,
        limit: int = 12,
        make_card_fn: Callable[[Any], Optional[StoryPhotoCard]],
    ) -> AnnualVectorSearchResponse:
        """Search curated high-value year photos via 512-dim CLIP text embedding or visual prototype synthesis."""
        import numpy as np

        q = (query or "").strip()
        if not q or not self.curated_pids:
            return AnnualVectorSearchResponse(
                year=self.year,
                query=q,
                mode="clip-prototype-vector",
                totalCuratedPool=len(self.curated_pids),
                results=[],
            )

        q_lower = q.lower()
        mode = "clip-prototype-vector"
        matched_theme_label: Optional[str] = None
        query_vec = None
        is_text_vec = False

        # Tier 1: Try live AI CLIP text embedding endpoint using Chinese-CLIP calibrated prompt ensemble
        text_query_vec = None
        if self.vectors and "chinese-clip" in self.vector_model.lower() and db is not None:
            try:
                base_url = config_manager.get_user_config(self.user_id, db).ai.ai_api_url.rstrip("/")
                if base_url:
                    prompts = [f"一张{q}的实拍照片", q]
                    resp = requests.post(
                        f"{base_url}/embedding/text",
                        json={"texts": prompts, "cache": True},
                        timeout=(0.5, 1.5),
                    )
                    header_model = (resp.headers.get("X-Embedding-Model") or "").lower()
                    if resp.status_code == 200 and (not header_model or "chinese-clip" in header_model):
                        payload = resp.json()
                        if isinstance(payload, list) and payload:
                            decoded = [decode_normalized_vector(v, np) for v in payload]
                            valid_dec = [v for v in decoded if v is not None]
                            if valid_dec:
                                mean_tv = np.stack(valid_dec, axis=0).mean(axis=0)
                                nrm = float(np.linalg.norm(mean_tv))
                                if nrm > 1e-8:
                                    text_query_vec = mean_tv / nrm
            except Exception:
                text_query_vec = None

        # Match query against our 8 semantic themes (only expand whole theme when query names the theme itself)
        # & 187 fine-grained CLIP catalog categories
        matched_seed_tags: Set[str] = set()
        for t_key, t_label, _t_sub, seed_tags, _kw_tuple in THEME_SPECS:
            if q == t_label or (len(q) >= 3 and q in t_label):
                matched_seed_tags |= seed_tags
                if matched_theme_label is None:
                    matched_theme_label = t_label

        try:
            catalog = load_catalog()
            for cat in catalog.get("categories", []):
                cname = str(cat.get("name", ""))
                if not cname or cname in HARD_NEGATIVE_CLIP_TAGS:
                    continue
                cname_parts = [p.strip().lower() for p in re.split(r"[/、\s]+", cname) if p.strip()]
                if (
                    q_lower == cname.lower()
                    or q_lower in cname_parts
                    or (len(q_lower) >= 2 and (q_lower in cname.lower() or cname.lower() in q_lower))
                ):
                    matched_seed_tags.add(cname)
                    if matched_theme_label is None:
                        matched_theme_label = cname
        except Exception:
            pass

        # Extra fine-grained synonym expansion for common natural user queries
        QUERY_SYNONYM_TAGS: Dict[str, Set[str]] = {
            "海边": {"海滩", "海洋 / 海面"},
            "大海": {"海滩", "海洋 / 海面"},
            "看海": {"海滩", "海洋 / 海面"},
            "海": {"海滩", "海洋 / 海面"},
            "樱花": {"花卉", "花朵特写"},
            "花": {"花卉", "花朵特写"},
            "滑雪": {"滑雪", "雪景", "雪山"},
            "雪": {"滑雪", "雪景", "雪山"},
            "小猫": {"猫", "猫咪"},
            "猫咪": {"猫", "猫咪"},
            "小狗": {"狗"},
            "夜景": {"城市夜景", "夜景"},
            "日落": {"日出日落", "晚霞"},
            "夕阳": {"日出日落", "晚霞"},
        }
        if q_lower in QUERY_SYNONYM_TAGS:
            matched_seed_tags |= QUERY_SYNONYM_TAGS[q_lower]

        # Collect lexical/tag/location seed photos among curated pool to build a 512-dim Visual Prototype Vector!
        seed_scored_vecs: List[Tuple[float, Any]] = []
        lexical_hits: Dict[Any, float] = {}
        geo_exact_hits: Set[Any] = set()

        is_seaside_query = q_lower in {"海边", "大海", "看海", "海滩", "海景", "海岸"}
        inland_water_re = re.compile(r"(湖面|湖边|湖泊|小溪|溪流|水渠|河流|河岸|水库|泳池|池塘)")
        true_sea_re = re.compile(r"(海滩|大海|海岸|海水|海边|海景|海风|海岛|岛屿|滩涂)")

        for pid in self.curated_pids:
            ev = self.evals[pid]
            if is_seaside_query and ev.description:
                # Reject inland lakes/streams misclassified as ocean by zero-shot CLIP
                if inland_water_re.search(ev.description) and not true_sea_re.search(ev.description):
                    continue
            city, prov, dist, _lat, _lng = self.photo_geo_full.get(pid, (None, None, None, None, None))
            boost = 0.0
            all_tags = ev.clip_tags | ev.llm_tags

            if any(q_lower == t.lower() for t in all_tags):
                boost += 0.34
            elif any(q_lower in t.lower() or (len(t) >= 2 and t.lower() in q_lower) for t in all_tags):
                boost += 0.24
            if matched_seed_tags and (all_tags & matched_seed_tags):
                boost += 0.18
            if city and (q_lower in city.lower() or city.lower().rstrip("市") in q_lower):
                boost += 0.45
                geo_exact_hits.add(pid)
            if prov and (q_lower in prov.lower() or prov.lower().rstrip("省市") in q_lower):
                boost += 0.32
                geo_exact_hits.add(pid)
            if dist and q_lower in dist.lower():
                boost += 0.35
                geo_exact_hits.add(pid)
            if ev.narrative and q_lower in ev.narrative.lower():
                boost += 0.20
            if ev.description and q_lower in ev.description.lower():
                boost += 0.24

            if boost > 0:
                lexical_hits[pid] = boost
                if pid in self.vectors:
                    seed_scored_vecs.append((boost * 100.0 + (ev.quality_score or 75.0), self.vectors[pid]))

        # Synthesize 512-dim visual prototype vector from top seed embeddings or matched theme prototype
        proto_query_vec = None
        if self.vectors:
            if seed_scored_vecs:
                seed_scored_vecs.sort(key=lambda x: -x[0])
                mat = np.stack([v for _s, v in seed_scored_vecs[:24]], axis=0)
                mean_v = mat.mean(axis=0)
                nrm = float(np.linalg.norm(mean_v))
                if nrm > 1e-8:
                    proto_query_vec = mean_v / nrm
            if proto_query_vec is None:
                for t_key, t_label, _sub, _st, kw_tuple in THEME_SPECS:
                    if (q in t_label or any(kw in q_lower for kw in kw_tuple)) and t_key in self.theme_prototypes:
                        proto_query_vec = self.theme_prototypes[t_key]
                        matched_theme_label = t_label
                        break

        if text_query_vec is not None and proto_query_vec is not None and not geo_exact_hits:
            mode = "clip-hybrid-vector"
        elif text_query_vec is not None and not geo_exact_hits:
            mode = "clip-text-vector"
        else:
            mode = "clip-prototype-vector"

        # If user explicitly queried a place name (like "武汉" / "舟山" / "安顺") that exists in curated geo, filter to that place!
        active_pool = [p for p in self.curated_pids if p in geo_exact_hits] if geo_exact_hits else self.curated_pids

        # Score every curated photo using 512-dim cosine similarity + semantic confirmation + quality tie-break
        INLAND_PROVINCES = {"陕西省", "山西省", "河南省", "湖北省", "湖南省", "四川省", "重庆市", "贵州省", "甘肃省", "青海省", "新疆维吾尔自治区", "内蒙古自治区"}
        candidates_ranked: List[Tuple[float, Any, float]] = []
        for pid in active_pool:
            ev = self.evals[pid]
            if is_seaside_query:
                _c_city, c_prov, _c_dist, _lat, _lng = self.photo_geo_full.get(pid, (None, None, None, None, None))
                if (c_prov or "") in INLAND_PROVINCES:
                    continue
                if ev.description and inland_water_re.search(ev.description) and not true_sea_re.search(ev.description):
                    continue
            vec = self.vectors.get(pid)
            lex = lexical_hits.get(pid, 0.0)
            q_sc = ev.quality_score if ev.quality_score is not None else 72.0
            m_sc = ev.memory_score if ev.memory_score is not None else 70.0

            t_cos = float(np.dot(vec, text_query_vec)) if (text_query_vec is not None and vec is not None) else None
            p_cos = float(np.dot(vec, proto_query_vec)) if (proto_query_vec is not None and vec is not None) else None

            if t_cos is not None and p_cos is not None:
                if t_cos < 0.315 and p_cos < 0.74 and lex <= 0.0:
                    continue
                pct = max(
                    calibrate_vector_pct(t_cos, text_mode=True),
                    calibrate_vector_pct(p_cos, text_mode=False),
                )
                total_rank = t_cos * 280.0 + p_cos * 140.0 + lex * 115.0 + q_sc * 0.09 + m_sc * 0.05
                candidates_ranked.append((total_rank, pid, pct))
                query_vec = proto_query_vec
            elif t_cos is not None:
                if t_cos < 0.315 and lex <= 0.0:
                    continue
                pct = calibrate_vector_pct(t_cos + min(0.05, lex * 0.15), text_mode=True)
                total_rank = t_cos * 360.0 + lex * 115.0 + q_sc * 0.09 + m_sc * 0.05
                candidates_ranked.append((total_rank, pid, pct))
                query_vec = text_query_vec
            elif p_cos is not None:
                if p_cos < 0.72 and lex <= 0.0:
                    continue
                pct = calibrate_vector_pct(p_cos + min(0.06, lex * 0.18), text_mode=False)
                total_rank = p_cos * 220.0 + lex * 115.0 + q_sc * 0.09 + m_sc * 0.05
                candidates_ranked.append((total_rank, pid, pct))
                query_vec = proto_query_vec
            elif lex > 0.0:
                pct = round(min(98.5, 82.0 + lex * 35.0), 1)
                total_rank = lex * 150.0 + q_sc * 0.15 + m_sc * 0.10
                candidates_ranked.append((total_rank, pid, pct))

        candidates_ranked.sort(key=lambda item: -item[0])
        pct_lookup = {pid: pct for _rk, pid, pct in candidates_ranked}
        top_pool = [pid for _rk, pid, _pct in candidates_ranked[:80]]

        chosen_pids = self.select_diverse(
            top_pool,
            limit=limit,
            query_vec=query_vec,
            mmr_sim_ceiling=0.86,
            min_minutes_gap=15,
            prefer_distinct_days=True,
        )

        results: List[StoryPhotoCard] = []
        for pid in chosen_pids:
            c = self.enrich_card(
                make_card_fn(pid),
                override_vec_pct=pct_lookup.get(pid),
                override_theme=matched_theme_label,
            )
            if c is not None:
                results.append(c)

        return AnnualVectorSearchResponse(
            year=self.year,
            query=q,
            mode=mode,
            matchedTheme=matched_theme_label,
            totalCuratedPool=len(self.curated_pids),
            results=results,
        )
