"""Owner-scoped, evidence-backed, one-hop memory exploration.

The two SQL membership sets are projections of live business data, not a stored
graph. In particular, stale inferred MemoryPerson/MemoryPlace rows are never
enough to keep a relationship alive after its photo evidence disappears.
"""

from __future__ import annotations

import base64
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import String, and_, case, cast, func, literal, or_, select, union
from sqlalchemy.orm import Session, load_only

from app.db.models.face import Face, FaceIdentity
from app.db.models.image_vector import ImageVector
from app.db.models.memory import (
    Memory,
    MemoryPerson,
    MemoryPhoto,
    MemoryPlace,
    MemoryStatus,
)
from app.crud.photo_visibility import visible_photo
from app.db.models.photo import Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene

TYPES = ("person", "place", "memory", "photo")
REGION_FIELDS = ("country", "province", "city", "district")
PHOTO_DIVERSITY_POOL = 120
PHOTO_SIMILARITY_THRESHOLD = 0.88


def diversify_photos(keys: list[str], embeddings: dict[str, object]) -> list[str]:
    """Keep the existing rank, but postpone near-duplicates until other views appear."""
    import numpy as np

    vectors = {}
    for key in keys:
        embedding = embeddings.get(key)
        if embedding is None:
            continue
        vector = np.asarray(embedding, dtype=np.float32)
        length = np.linalg.norm(vector)
        if length > 0:
            vectors[key] = vector / length
    remaining = list(keys)
    result = []
    chosen_vectors = []
    while remaining:
        selected = next(
            (
                key for key in remaining
                if key not in vectors or all(
                    float(np.dot(vectors[key], previous)) < PHOTO_SIMILARITY_THRESHOLD
                    for previous in chosen_vectors
                )
            ),
            remaining[0],
        )
        remaining.remove(selected)
        result.append(selected)
        if selected in vectors:
            chosen_vectors.append(vectors[selected])
    return result


def uuid_key(kind: str, value) -> str:
    return f"{kind}:{UUID(str(value)).hex}"


def region_key(level: str, values: list[str]) -> str:
    return f"place:region:{level}:" + "".join(f"{len(v)}:{v}" for v in values)


def parse_key(value: str) -> tuple[str, object]:
    try:
        if len(value) > 2000:
            raise ValueError()
        if value.startswith("place:region:"):
            _, _, level, remaining = value.split(":", 3)
            if level not in REGION_FIELDS[1:]:
                raise ValueError()
            values = []
            for _ in range(REGION_FIELDS.index(level) + 1):
                size, remaining = remaining.split(":", 1)
                size = int(size)
                if size < 0 or size > 100 or len(remaining) < size:
                    raise ValueError()
                values.append(remaining[:size])
                remaining = remaining[size:]
            if remaining or not values[-1] or any(v != v.strip() for v in values):
                raise ValueError()
            return "place", (level, values)
        if value.startswith("place:scene:"):
            return "place", UUID(value.removeprefix("place:scene:"))
        if value.startswith("place:unresolved:"):
            number = int(value.removeprefix("place:unresolved:"))
            if number < 1:
                raise ValueError()
            return "place", number
        kind, raw = value.split(":", 1)
        if kind not in ("person", "memory", "photo"):
            raise ValueError()
        return kind, UUID(raw)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "无效的关联对象") from None


def canonical_key(value: str) -> str:
    kind, raw = parse_key(value)
    if isinstance(raw, UUID):
        return uuid_key("place:scene" if kind == "place" else kind, raw)
    if isinstance(raw, tuple):
        return region_key(*raw)
    return f"place:unresolved:{raw}"


def _uuid_expr(kind, column):
    return literal(kind + ":") + func.replace(cast(column, String), "-", "")


def _region_expr(level, metadata_cols=None):
    result = literal(f"place:region:{level}:")
    for field in REGION_FIELDS[: REGION_FIELDS.index(level) + 1]:
        if metadata_cols is not None:
            value = metadata_cols[field]
        else:
            value = func.coalesce(func.trim(getattr(PhotoMetadata, field)), "")
        result = result + cast(func.length(value), String) + literal(":") + value
    return result


def _trimmed_eq(column, val: str):
    """Exact trimmed equality with an index-sargable range prefilter for non-empty values."""
    exact_trim = func.coalesce(func.trim(column), "") == val
    if not val:
        return exact_trim
    # Every string with TRIM(col) == val either starts directly with val (followed by optional
    # spaces < '!') or has leading whitespace (< '!'), allowing B-tree indexes like
    # ix_photo_metadata_city_photo to seek instead of full-scanning 78k+ rows.
    sargable = or_(
        column == val,
        and_(column >= f"{val} ", column < f"{val}!"),
        and_(column >= "\x01", column < "!"),
    )
    return and_(sargable, exact_trim)


def region_conditions(key: str):
    """Exact path predicates shared with the existing location photo endpoint."""
    kind, raw = parse_key(key)
    if kind != "place" or not isinstance(raw, tuple):
        raise HTTPException(400, "需要标准行政区地点")
    level, values = raw
    return [
        _trimmed_eq(getattr(PhotoMetadata, field), value)
        for field, value in zip(REGION_FIELDS, values)
    ]


class Relations:
    def __init__(self, db: Session, owner_id: UUID):
        self.db, self.owner = db, owner_id
        self.photo_scope = and_(Photo.owner_id == owner_id, Photo.is_deleted.is_(False), visible_photo())
        self.person_scope = and_(
            FaceIdentity.owner_id == owner_id,
            FaceIdentity.is_hidden.is_(False),
            FaceIdentity.is_deleted.is_(False),
        )
        self.memory_scope = and_(
            Memory.owner_id == owner_id,
            Memory.status == MemoryStatus.CONFIRMED,
            Memory.deleted_at.is_(None),
        )
        self.scene_scope = or_(Scene.owner_id == owner_id, Scene.owner_id.is_(None))
        self._pm_cache = None
        self._places_cache = None
        self._mm_cache = None
        self._anchor_ids_cache: dict[str, list[UUID]] = {}

    @property
    def pm(self):
        if self._pm_cache is None:
            self._pm_cache = self._build_pm()
        return self._pm_cache

    @property
    def places(self):
        if self._places_cache is None:
            self._places_cache = self._build_places()
        return self._places_cache

    @property
    def mm(self):
        if self._mm_cache is None:
            self._mm_cache = self._build_mm()
        return self._mm_cache

    def _build_places(self, memory_filter=None, cte_prefix: str = "relation"):
        mem_preds = [self.memory_scope]
        if memory_filter is not None:
            mem_preds.append(memory_filter)

        # Resolve historical name-only memory places only from a unique path in
        # that memory's live photos. Otherwise preserve the text row's identity.
        matches = []
        for level in REGION_FIELDS[1:]:
            matches.append(
                select(
                    MemoryPlace.id.label("link_id"), _region_expr(level).label("node")
                )
                .select_from(MemoryPlace)
                .join(Memory, Memory.id == MemoryPlace.memory_id)
                .join(MemoryPhoto, MemoryPhoto.memory_id == Memory.id)
                .join(Photo, Photo.id == MemoryPhoto.photo_id)
                .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .where(
                    *mem_preds,
                    self.photo_scope,
                    MemoryPlace.scene_id.is_(None),
                    MemoryPlace.level.in_([level, "custom"]),
                    func.trim(MemoryPlace.name)
                    == func.trim(getattr(PhotoMetadata, level)),
                    func.trim(getattr(PhotoMetadata, level)) != "",
                )
            )
        candidates = union(*matches).cte(f"{cte_prefix}_place_candidates")
        resolved = (
            select(candidates.c.link_id, func.min(candidates.c.node).label("node"))
            .group_by(candidates.c.link_id)
            .having(func.count(func.distinct(candidates.c.node)) == 1)
            .cte(f"{cte_prefix}_resolved_places")
        )
        scene_evidence = (
            select(Photo.id)
            .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
            .join(MemoryPhoto, MemoryPhoto.photo_id == Photo.id)
            .where(
                self.photo_scope,
                MemoryPhoto.memory_id == MemoryPlace.memory_id,
                PhotoMetadata.scene_id == MemoryPlace.scene_id,
            )
            .correlate(MemoryPlace)
            .exists()
        )
        return (
            select(
                MemoryPlace.id.label("link_id"),
                MemoryPlace.memory_id,
                case(
                    (Scene.id.isnot(None), _uuid_expr("place:scene", Scene.id)),
                    (resolved.c.node.isnot(None), resolved.c.node),
                    else_=literal("place:unresolved:") + cast(MemoryPlace.id, String),
                ).label("node"),
            )
            .select_from(MemoryPlace)
            .join(Memory, Memory.id == MemoryPlace.memory_id)
            .outerjoin(Scene, and_(Scene.id == MemoryPlace.scene_id, self.scene_scope))
            .outerjoin(resolved, resolved.c.link_id == MemoryPlace.id)
            .where(
                *mem_preds,
                or_(MemoryPlace.scene_id.is_(None), Scene.id.isnot(None)),
                or_(
                    MemoryPlace.source == "user",
                    resolved.c.node.isnot(None),
                    scene_evidence,
                ),
            )
            .cte(f"{cte_prefix}_memory_places")
        )

    def _build_mm(
        self,
        memory_filter=None,
        cte_prefix: str = "relation",
        allowed_types: set[str] | None = None,
    ):
        mem_preds = [self.memory_scope]
        if memory_filter is not None:
            mem_preds.append(memory_filter)

        pm_types = (
            None
            if allowed_types is None
            else (allowed_types - {"memory"})
        )
        memory_parts = []
        if pm_types is None or pm_types:
            memory_photo_ids = (
                select(MemoryPhoto.photo_id)
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .where(*mem_preds)
            )
            memory_pm = self._build_pm(
                Photo.id.in_(memory_photo_ids),
                cte_name=f"{cte_prefix}_memory_photo_members",
                allowed_types=pm_types,
            )
            memory_parts.append(
                select(memory_pm.c.node, memory_pm.c.kind, Memory.id.label("memory_id"))
                .select_from(memory_pm)
                .join(MemoryPhoto, MemoryPhoto.photo_id == memory_pm.c.photo_id)
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .where(*mem_preds, memory_pm.c.kind != "memory")
            )
        if allowed_types is None or "memory" in allowed_types:
            memory_parts.append(
                select(
                    _uuid_expr("memory", Memory.id).label("node"),
                    literal("memory").label("kind"),
                    Memory.id.label("memory_id"),
                ).where(*mem_preds)
            )
        if allowed_types is None or "person" in allowed_types:
            memory_parts.append(
                select(
                    _uuid_expr("person", FaceIdentity.id).label("node"),
                    literal("person").label("kind"),
                    Memory.id.label("memory_id"),
                )
                .select_from(Memory)
                .join(MemoryPerson, MemoryPerson.memory_id == Memory.id)
                .join(FaceIdentity, FaceIdentity.id == MemoryPerson.face_identity_id)
                .where(*mem_preds, self.person_scope, MemoryPerson.source == "user")
            )
        if allowed_types is None or "place" in allowed_types:
            places_cte = (
                self.places
                if memory_filter is None
                else self._build_places(memory_filter=memory_filter, cte_prefix=cte_prefix)
            )
            memory_parts.append(
                select(
                    places_cte.c.node.label("node"),
                    literal("place").label("kind"),
                    places_cte.c.memory_id.label("memory_id"),
                )
            )
        return union(*memory_parts).cte(f"{cte_prefix}_memory_members")

    def _candidate_memory_ids(self, node: str) -> list[UUID] | None:
        """Fast superset of confirmed memory IDs that could contain ``node``."""
        try:
            kind, raw = parse_key(node)
        except HTTPException:
            return None
        if kind == "memory":
            return [raw]
        if kind == "photo":
            stmt = (
                select(func.distinct(MemoryPhoto.memory_id))
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .where(self.memory_scope, MemoryPhoto.photo_id == raw)
            )
            return list(self.db.scalars(stmt).all())
        if kind == "person":
            via_photo = (
                select(MemoryPhoto.memory_id)
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .join(Face, Face.photo_id == MemoryPhoto.photo_id)
                .where(
                    self.memory_scope,
                    Face.is_deleted.is_(False),
                    Face.face_identity_id == raw,
                )
            )
            via_user = (
                select(MemoryPerson.memory_id)
                .join(Memory, Memory.id == MemoryPerson.memory_id)
                .where(
                    self.memory_scope,
                    MemoryPerson.face_identity_id == raw,
                    MemoryPerson.source == "user",
                )
            )
            return list(self.db.scalars(union(via_photo, via_user)).all())
        if isinstance(raw, int):
            stmt = (
                select(MemoryPlace.memory_id)
                .join(Memory, Memory.id == MemoryPlace.memory_id)
                .where(self.memory_scope, MemoryPlace.id == raw)
            )
            return list(self.db.scalars(stmt).all())
        if isinstance(raw, UUID):
            via_photo = (
                select(MemoryPhoto.memory_id)
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .join(PhotoMetadata, PhotoMetadata.photo_id == MemoryPhoto.photo_id)
                .where(self.memory_scope, PhotoMetadata.scene_id == raw)
            )
            via_place = (
                select(MemoryPlace.memory_id)
                .join(Memory, Memory.id == MemoryPlace.memory_id)
                .where(self.memory_scope, MemoryPlace.scene_id == raw)
            )
            return list(self.db.scalars(union(via_photo, via_place)).all())
        if isinstance(raw, tuple):
            level, values = raw
            anchor_ids = self._resolved_photo_ids(node)
            clauses = []
            if anchor_ids:
                from app.db.sql import in_uuid_values
                clauses.append(
                    select(MemoryPhoto.memory_id)
                    .join(Memory, Memory.id == MemoryPhoto.memory_id)
                    .where(
                        self.memory_scope,
                        in_uuid_values(self.db, MemoryPhoto.photo_id, anchor_ids),
                    )
                )
            clauses.append(
                select(MemoryPlace.memory_id)
                .join(Memory, Memory.id == MemoryPlace.memory_id)
                .where(
                    self.memory_scope,
                    MemoryPlace.scene_id.is_(None),
                    MemoryPlace.level.in_([level, "custom"]),
                    func.trim(MemoryPlace.name) == values[-1],
                )
            )
            stmt = clauses[0] if len(clauses) == 1 else union(*clauses)
            return list(self.db.scalars(stmt).all())
        return []

    def _build_pm(
        self,
        photo_filter=None,
        cte_name: str = "relation_photo_members",
        allowed_types: set[str] | None = None,
    ):
        photo_predicates = [self.photo_scope]
        if photo_filter is not None:
            photo_predicates.append(photo_filter)

        # Columns: node ID, node kind, photo ID. UNION deduplicates face boxes.
        photo_parts = []
        if allowed_types is None or "photo" in allowed_types:
            photo_parts.append(
                select(
                    _uuid_expr("photo", Photo.id).label("node"),
                    literal("photo").label("kind"),
                    Photo.id.label("photo_id"),
                ).where(*photo_predicates)
            )
        if allowed_types is None or "person" in allowed_types:
            photo_parts.append(
                select(
                    _uuid_expr("person", FaceIdentity.id).label("node"),
                    literal("person").label("kind"),
                    Photo.id.label("photo_id"),
                )
                .select_from(Photo)
                .join(Face, Face.photo_id == Photo.id)
                .join(FaceIdentity, FaceIdentity.id == Face.face_identity_id)
                .where(*photo_predicates, self.person_scope, Face.is_deleted.is_(False))
            )
        if allowed_types is None or "place" in allowed_types:
            meta_base = (
                select(
                    Photo.id.label("photo_id"),
                    PhotoMetadata.scene_id.label("scene_id"),
                    func.coalesce(func.trim(PhotoMetadata.country), "").label("country"),
                    func.coalesce(func.trim(PhotoMetadata.province), "").label("province"),
                    func.coalesce(func.trim(PhotoMetadata.city), "").label("city"),
                    func.coalesce(func.trim(PhotoMetadata.district), "").label("district"),
                )
                .select_from(Photo)
                .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .where(*photo_predicates)
                .cte(f"{cte_name}_meta")
                .prefix_with("MATERIALIZED", dialect="sqlite")
            )
            for level in REGION_FIELDS[1:]:
                photo_parts.append(
                    select(
                        _region_expr(level, meta_base.c).label("node"),
                        literal("place").label("kind"),
                        meta_base.c.photo_id.label("photo_id"),
                    ).where(meta_base.c[level] != "")
                )
            photo_parts.append(
                select(
                    _uuid_expr("place:scene", Scene.id).label("node"),
                    literal("place").label("kind"),
                    meta_base.c.photo_id.label("photo_id"),
                )
                .select_from(meta_base)
                .join(Scene, Scene.id == meta_base.c.scene_id)
                .where(self.scene_scope)
            )
        if allowed_types is None or "memory" in allowed_types:
            photo_parts.append(
                select(
                    _uuid_expr("memory", Memory.id).label("node"),
                    literal("memory").label("kind"),
                    Photo.id.label("photo_id"),
                )
                .select_from(Photo)
                .join(MemoryPhoto, MemoryPhoto.photo_id == Photo.id)
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .where(*photo_predicates, self.memory_scope)
            )
        if len(photo_parts) == 1:
            return photo_parts[0].distinct().cte(cte_name)
        return union(*photo_parts).cte(cte_name)

    def _node_photo_ids(self, node: str):
        kind, raw = parse_key(node)
        if kind == "photo":
            return select(Photo.id.label("photo_id")).where(self.photo_scope, Photo.id == raw)
        if kind == "person":
            return (
                select(Photo.id.label("photo_id"))
                .select_from(Face)
                .join(Photo, Photo.id == Face.photo_id)
                .join(FaceIdentity, FaceIdentity.id == Face.face_identity_id)
                .where(
                    self.photo_scope,
                    self.person_scope,
                    Face.is_deleted.is_(False),
                    FaceIdentity.id == raw,
                )
            )
        if kind == "memory":
            return (
                select(Photo.id.label("photo_id"))
                .select_from(MemoryPhoto)
                .join(Photo, Photo.id == MemoryPhoto.photo_id)
                .join(Memory, Memory.id == MemoryPhoto.memory_id)
                .where(self.photo_scope, self.memory_scope, Memory.id == raw)
            )
        if isinstance(raw, UUID):
            return (
                select(Photo.id.label("photo_id"))
                .select_from(Photo)
                .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .join(Scene, Scene.id == PhotoMetadata.scene_id)
                .where(self.photo_scope, self.scene_scope, Scene.id == raw)
            )
        if isinstance(raw, tuple):
            level, values = raw
            return (
                select(Photo.id.label("photo_id"))
                .select_from(Photo)
                .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .where(
                    self.photo_scope,
                    func.trim(getattr(PhotoMetadata, level)) != "",
                    *[
                        _trimmed_eq(getattr(PhotoMetadata, field), val)
                        for field, val in zip(REGION_FIELDS, values)
                    ],
                )
            )
        return select(Photo.id.label("photo_id")).where(literal(False))

    def _resolved_photo_ids(self, node: str) -> list[UUID]:
        cached = self._anchor_ids_cache.get(node)
        if cached is not None:
            return cached
        ids = list(self.db.scalars(self._node_photo_ids(node)).all())
        self._anchor_ids_cache[node] = ids
        return ids

    def photo_ids(self, node):
        if isinstance(node, str):
            return self._node_photo_ids(node)
        return select(self.pm.c.photo_id).where(self.pm.c.node == node)

    def memory_ids(self, node):
        return select(self.mm.c.memory_id).where(self.mm.c.node == node)

    def require(self, value: str) -> dict:
        key = canonical_key(value)
        kind, raw = parse_key(key)
        if kind == "person":
            valid = self.db.scalar(
                select(FaceIdentity.id).where(self.person_scope, FaceIdentity.id == raw)
            )
        elif kind == "memory":
            valid = self.db.scalar(
                select(Memory.id).where(self.memory_scope, Memory.id == raw)
            )
        elif kind == "photo":
            valid = self.db.scalar(
                select(Photo.id).where(self.photo_scope, Photo.id == raw)
            )
        else:
            owned_scene = (
                self.db.scalar(
                    select(Scene.id).where(
                        Scene.id == raw, Scene.owner_id == self.owner
                    )
                )
                if isinstance(raw, UUID)
                else None
            )
            valid = (
                owned_scene
                or bool(self._resolved_photo_ids(key))
                or bool(
                    cand_ids := self._candidate_memory_ids(key),
                )
                and self.db.scalar(
                    select(
                        mm_chk := self._build_mm(
                            memory_filter=Memory.id.in_(cand_ids),
                            cte_prefix="relation_req",
                            allowed_types={"place"},
                        ).c.node
                    )
                    .where(mm_chk == key)
                    .limit(1)
                )
            )
        if not valid:
            raise HTTPException(404, "内容已不可用")
        return self.hydrate([key])[0]

    def hydrate(self, keys: list[str]) -> list[dict]:
        """Bounded batch hydration; never use a hidden face as a person's avatar."""
        if not keys:
            return []
        parsed = {key: parse_key(key) for key in keys}
        groups = {
            kind: [
                raw for k, raw in parsed.values() if k == kind and isinstance(raw, UUID)
            ]
            for kind in TYPES
        }
        people = (
            {
                row.id: row
                for row in self.db.scalars(
                    select(FaceIdentity).where(
                        self.person_scope, FaceIdentity.id.in_(groups["person"])
                    )
                )
            }
            if groups["person"]
            else {}
        )
        portraits = (
            dict(
                self.db.execute(
                    select(Face.face_identity_id, func.min(cast(Photo.id, String)))
                    .select_from(Face)
                    .join(Photo, Photo.id == Face.photo_id)
                    .where(
                        self.photo_scope,
                        Face.is_deleted.is_(False),
                        Face.face_identity_id.in_(list(people)),
                    )
                    .group_by(Face.face_identity_id)
                ).all()
            )
            if people
            else {}
        )
        memories = (
            {
                row.id: row
                for row in self.db.scalars(
                    select(Memory)
                    .options(
                        load_only(
                            Memory.id,
                            Memory.title,
                            Memory.start_time,
                            Memory.cover_photo_id,
                        )
                    )
                    .where(self.memory_scope, Memory.id.in_(groups["memory"]))
                )
            }
            if groups["memory"]
            else {}
        )
        photo_ids = groups["photo"] + [
            row.cover_photo_id for row in memories.values() if row.cover_photo_id
        ]
        photos = (
            {
                row.id: row
                for row in self.db.scalars(
                    select(Photo)
                    .options(
                        load_only(
                            Photo.id,
                            Photo.filename,
                            Photo.photo_time,
                            Photo.owner_id,
                            Photo.is_deleted,
                            Photo.is_hidden,
                            Photo.vault_id,
                        )
                    )
                    .where(self.photo_scope, Photo.id.in_(photo_ids))
                )
            }
            if photo_ids
            else {}
        )
        photo_locations = (
            {
                row.photo_id: row
                for row in self.db.scalars(
                    select(PhotoMetadata)
                    .options(
                        load_only(
                            PhotoMetadata.photo_id,
                            PhotoMetadata.city,
                            PhotoMetadata.district,
                            PhotoMetadata.address,
                        )
                    )
                    .where(PhotoMetadata.photo_id.in_(groups["photo"]))
                )
            }
            if groups["photo"]
            else {}
        )
        scenes = (
            {
                row.id: row
                for row in self.db.scalars(
                    select(Scene).where(self.scene_scope, Scene.id.in_(groups["place"]))
                )
            }
            if groups["place"]
            else {}
        )
        text_ids = [
            raw
            for kind, raw in parsed.values()
            if kind == "place" and isinstance(raw, int)
        ]
        texts = (
            {
                row.id: row
                for row in self.db.scalars(
                    select(MemoryPlace)
                    .join(Memory, Memory.id == MemoryPlace.memory_id)
                    .where(self.memory_scope, MemoryPlace.id.in_(text_ids))
                )
            }
            if text_ids
            else {}
        )
        result = []
        for key, (kind, raw) in parsed.items():
            node = {
                "id": key,
                "type": kind,
                "label": "",
                "subtitle": "",
                "photo_id": None,
                "detail_target": None,
            }
            if kind == "person" and raw in people:
                node.update(
                    label=people[raw].identity_name or "未命名人物",
                    photo_id=str(UUID(portraits[raw])) if raw in portraits else None,
                    detail_target={"kind": "person", "id": str(raw)},
                )
            elif kind == "memory" and raw in memories:
                row = memories[raw]
                node.update(
                    label=row.title,
                    subtitle=(
                        row.start_time.isoformat() if row.start_time else "时间待确认"
                    ),
                    photo_id=(
                        str(row.cover_photo_id)
                        if row.cover_photo_id in photos
                        else None
                    ),
                    detail_target={"kind": "memory", "id": str(raw)},
                )
            elif kind == "photo" and raw in photos:
                row = photos[raw]
                metadata = photo_locations.get(raw)
                date = (
                    f"{row.photo_time.year}年{row.photo_time.month}月{row.photo_time.day}日"
                    if row.photo_time
                    else "时间待确认"
                )
                location = (
                    " · ".join(v for v in (metadata.city, metadata.district) if v)
                    if metadata
                    else ""
                )
                if metadata and not location:
                    location = (metadata.address or "").strip()
                node.update(
                    label=row.filename or "照片",
                    subtitle=" · ".join(v for v in (date, location) if v),
                    photo_id=str(raw),
                    detail_target={"kind": "photo", "id": str(raw)},
                )
            elif kind == "place" and isinstance(raw, tuple):
                level, values = raw
                node.update(
                    label=values[-1],
                    subtitle=" · ".join(v for v in values[:-1] if v),
                    detail_target={
                        "kind": "place",
                        "name": values[-1],
                        "level": level,
                        "place_key": key,
                    },
                )
            elif kind == "place" and raw in scenes:
                node.update(
                    label=scenes[raw].name,
                    subtitle=scenes[raw].address or "地点",
                    detail_target={
                        "kind": "place",
                        "name": scenes[raw].name,
                        "level": "scene",
                        "sceneId": str(raw),
                    },
                )
            elif kind == "place" and raw in texts:
                node.update(
                    label=texts[raw].name,
                    subtitle="未关联标准地点 · 查看来源记忆",
                    detail_target={"kind": "memory", "id": str(texts[raw].memory_id)},
                )
            else:
                continue
            result.append(node)
        return result

    def _cursor(self, cursor, context):
        if not cursor:
            return None
        try:
            data = json.loads(
                base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
            )
            if data["scope"] != self._scope(context) or not isinstance(
                data["last"], list
            ):
                raise ValueError()
            return data["last"]
        except (ValueError, KeyError, TypeError, UnicodeError):
            raise HTTPException(400, "分页条件已改变，请刷新") from None

    def _scope(self, context):
        return hashlib.sha256(
            json.dumps([str(self.owner), context], ensure_ascii=False).encode()
        ).hexdigest()

    def _next(self, last, context):
        # Cursor is context-bound, not an authorization token. Every page uses
        # the same live SQL permission predicates even for a forged cursor.
        return (
            base64.urlsafe_b64encode(
                json.dumps({"scope": self._scope(context), "last": last}).encode()
            )
            .decode()
            .rstrip("=")
        )

    def neighbors(self, root: str, types: list[str], limit=20, cursor=None):
        center = self.require(root)
        root = center["id"]
        types = sorted(set(types))
        if (
            not types
            or any(kind not in TYPES for kind in types)
            or not 1 <= limit <= 40
        ):
            raise HTTPException(400, "请选择有效类型，数量须为1至40")

        context = ["neighbors", root, types, limit, "visual-diversity-v1"]
        last = self._cursor(cursor, context)
        if last is not None and (
            len(last) != 2
            or not isinstance(last[0], int)
            or not isinstance(last[1], str)
        ):
            raise HTTPException(400, "无效分页")

        effective_types = [
            t for t in types if not (center["type"] in ("memory", "photo") and t == center["type"])
        ]
        if not effective_types:
            return {
                "center": center,
                "nodes": [],
                "edges": [],
                "has_more": False,
                "next_cursor": None,
            }

        allowed_set = set(effective_types)
        from app.db.sql import in_uuid_values

        anchor_id_list = self._resolved_photo_ids(root)
        anchor_filter = (
            in_uuid_values(self.db, Photo.id, anchor_id_list)
            if anchor_id_list
            else literal(False)
        )
        scoped_pm = self._build_pm(
            anchor_filter,
            cte_name="relation_neighbor_pm",
            allowed_types=allowed_set,
        )
        ps = (
            select(
                scoped_pm.c.node,
                scoped_pm.c.kind,
                literal(0).label("memories"),
                func.count(func.distinct(scoped_pm.c.photo_id)).label("photos"),
                func.max(Photo.photo_time).label("latest"),
            )
            .join(Photo, Photo.id == scoped_pm.c.photo_id)
            .group_by(scoped_pm.c.node, scoped_pm.c.kind)
        )

        # Memory associations only apply to non-photo roots and non-photo targets
        # (photo neighbors require direct photo evidence pc > 0, and photo roots require pc > 0).
        mm_target_types = allowed_set - {"photo"}
        cand_mem_ids = (
            self._candidate_memory_ids(root)
            if center["type"] != "photo" and mm_target_types
            else []
        )
        if cand_mem_ids:
            scoped_mm = self._build_mm(
                memory_filter=Memory.id.in_(cand_mem_ids),
                cte_prefix="relation_neighbor",
                allowed_types=mm_target_types | {center["type"]},
            )
            ms = (
                select(
                    scoped_mm.c.node,
                    scoped_mm.c.kind,
                    func.count(func.distinct(scoped_mm.c.memory_id)).label("memories"),
                    literal(0).label("photos"),
                    func.max(Memory.start_time).label("latest"),
                )
                .join(Memory, Memory.id == scoped_mm.c.memory_id)
                .where(
                    scoped_mm.c.memory_id.in_(
                        select(scoped_mm.c.memory_id).where(scoped_mm.c.node == root)
                    )
                )
                .group_by(scoped_mm.c.node, scoped_mm.c.kind)
            )
            evidence = ps.union_all(ms).subquery()
        else:
            evidence = ps.subquery()

        ranked = select(
            evidence.c.node,
            evidence.c.kind,
            func.sum(evidence.c.memories).label("mc"),
            func.sum(evidence.c.photos).label("pc"),
            func.max(evidence.c.latest).label("latest"),
        ).where(evidence.c.node != root, evidence.c.kind.in_(effective_types))
        ranked = ranked.group_by(evidence.c.node, evidence.c.kind).subquery()
        # A photo's neighbors must actually occur in that photo, not merely in
        # another photo belonging to the same event.
        direct = select(ranked).where(or_(ranked.c.kind != "photo", ranked.c.pc > 0))
        if center["type"] == "photo":
            direct = direct.where(ranked.c.pc > 0)
        if center["type"] == "place":
            direct = direct.where(or_(ranked.c.kind != "place", ranked.c.mc > 0))
        ranked = direct.subquery()
        if "photo" in effective_types:
            # A recent burst of shots must not crowd every other day and place
            # off the first page. Keep the rank in SQL so cursors stay stable.
            geographic_path = (
                func.coalesce(func.trim(PhotoMetadata.country), "")
                + literal("/")
                + func.coalesce(func.trim(PhotoMetadata.province), "")
                + literal("/")
                + func.coalesce(func.trim(PhotoMetadata.city), "")
                + literal("/")
                + func.coalesce(func.trim(PhotoMetadata.district), "")
            )
            photo_context = (
                select(
                    _uuid_expr("photo", Photo.id).label("node"),
                    cast(func.date(Photo.photo_time), String).label("day"),
                    Photo.photo_time.label("shot_time"),
                    func.coalesce(
                        cast(PhotoMetadata.scene_id, String),
                        func.nullif(func.trim(PhotoMetadata.address), ""),
                        func.nullif(geographic_path, "///"),
                        "未记录地点",
                    ).label("place"),
                )
                .select_from(Photo)
                .outerjoin(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .where(
                    self.photo_scope,
                    anchor_filter,
                )
                .subquery()
            )
            candidates = (
                select(ranked, photo_context.c.day, photo_context.c.place, photo_context.c.shot_time)
                .outerjoin(
                    photo_context,
                    and_(
                        ranked.c.kind == "photo",
                        ranked.c.node == photo_context.c.node,
                    ),
                )
                .subquery()
            )
            day_bucket = case(
                (candidates.c.kind == "photo", func.coalesce(candidates.c.day, "未记录日期")),
                else_=candidates.c.node,
            )
            place_bucket = case(
                (candidates.c.kind == "photo", func.coalesce(candidates.c.place, "未记录地点")),
                else_=candidates.c.node,
            )
            balanced = select(
                candidates,
                func.row_number()
                .over(
                    partition_by=(candidates.c.kind, day_bucket),
                    order_by=(candidates.c.shot_time.desc().nullslast(), candidates.c.node),
                )
                .label("day_rank"),
                func.row_number()
                .over(
                    partition_by=(candidates.c.kind, place_bucket),
                    order_by=(candidates.c.shot_time.desc().nullslast(), candidates.c.node),
                )
                .label("place_rank"),
            ).subquery()
            ranked = balanced
            first_diversity_rank = case(
                (ranked.c.day_rank < ranked.c.place_rank, ranked.c.day_rank),
                else_=ranked.c.place_rank,
            )
            second_diversity_rank = case(
                (ranked.c.day_rank > ranked.c.place_rank, ranked.c.day_rank),
                else_=ranked.c.place_rank,
            )
            diversity_order = (
                case((ranked.c.kind == "photo", first_diversity_rank), else_=0),
                case((ranked.c.kind == "photo", second_diversity_rank), else_=0),
            )
        else:
            diversity_order = (literal(0), literal(0))
        # Round-robin category ranks avoid one dominant type hiding the others.
        ordered = select(
            ranked.c.node,
            ranked.c.kind,
            ranked.c.mc,
            ranked.c.pc,
            ranked.c.latest,
            func.row_number()
            .over(
                partition_by=ranked.c.kind,
                order_by=(
                    *diversity_order,
                    ranked.c.mc.desc(),
                    ranked.c.pc.desc(),
                    ranked.c.latest.desc().nullslast(),
                    ranked.c.node,
                ),
            )
            .label("position"),
        ).subquery()

        # Execute the neighbor CTE pipeline ONCE instead of twice when "photo" in types:
        # fetch bounded top positions up to max_needed_pos (and PHOTO_DIVERSITY_POOL for photos),
        # apply visual diversity rank permutation in Python, and slice page cleanly.
        max_needed_pos = (last[0] if last is not None else 0) + limit + 1
        fetch_cap = (
            max(PHOTO_DIVERSITY_POOL, max_needed_pos)
            if "photo" in effective_types
            else max_needed_pos
        )
        raw_rows = self.db.execute(
            select(ordered)
            .where(ordered.c.position <= fetch_cap)
            .order_by(ordered.c.position, ordered.c.node)
        ).all()

        diverse_rank: dict[str, int] = {}
        if "photo" in effective_types and raw_rows:
            photo_keys = [
                r.node
                for r in raw_rows
                if r.kind == "photo" and r.position <= PHOTO_DIVERSITY_POOL
            ]
            if photo_keys:
                photo_ids = [UUID(key.removeprefix("photo:")) for key in photo_keys]
                embeddings = {
                    uuid_key("photo", photo_id): embedding
                    for photo_id, embedding in self.db.execute(
                        select(ImageVector.photo_id, ImageVector.embedding)
                        .join(Photo, Photo.id == ImageVector.photo_id)
                        .where(self.photo_scope, ImageVector.photo_id.in_(photo_ids))
                    )
                }
                diverse_keys = diversify_photos(photo_keys, embeddings)
                diverse_rank = {key: index for index, key in enumerate(diverse_keys, 1)}

        from types import SimpleNamespace

        scored_rows = []
        for r in raw_rows:
            d_pos = diverse_rank.get(r.node, int(r.position))
            if last is not None and (d_pos < last[0] or (d_pos == last[0] and r.node <= last[1])):
                continue
            scored_rows.append(
                SimpleNamespace(
                    node=r.node,
                    kind=r.kind,
                    mc=int(r.mc or 0),
                    pc=int(r.pc or 0),
                    display_position=d_pos,
                )
            )
        scored_rows.sort(key=lambda item: (item.display_position, item.node))
        rows = scored_rows[: limit + 1]
        has_more, rows = len(rows) > limit, rows[:limit]
        nodes = self.hydrate([row.node for row in rows])
        counts = {row.node: row for row in rows}
        edges = []
        for node in nodes:
            row = counts[node["id"]]
            summary = []
            if row.mc:
                summary.append(f"{row.mc} 段相关记忆")
            if row.pc:
                pair_types = {center["type"], node["type"]}
                label = (
                    "共同照片"
                    if pair_types == {"person"}
                    else (
                        "在此地识别到人物的照片"
                        if pair_types == {"person", "place"}
                        else "直接关联照片"
                    )
                )
                summary.append(f"{row.pc} 张{label}")
            edges.append(
                {
                    "source": root,
                    "target": node["id"],
                    "memory_count": row.mc,
                    "photo_count": row.pc,
                    "relation_kinds": (["memory_association"] if row.mc else [])
                    + (["photo_evidence"] if row.pc else []),
                    "evidence_summary": " · ".join(summary),
                }
            )
        return {
            "center": center,
            "nodes": nodes,
            "edges": edges,
            "has_more": has_more,
            "next_cursor": (
                self._next([rows[-1].display_position, rows[-1].node], context)
                if has_more and rows
                else None
            ),
        }

    def evidence(self, left, right, kind="memory", limit=20, cursor=None):
        a, b = self.require(left), self.require(right)
        left, right = a["id"], b["id"]
        if left == right:
            raise HTTPException(400, "请选择两个不同对象")
        if kind not in ("memory", "photo") or not 1 <= limit <= 50:
            raise HTTPException(400, "无效的依据类型或数量")
        context = ["evidence", *sorted([left, right]), kind, limit]
        last = self._cursor(cursor, context)
        if last is not None:
            if len(last) != 2 or not all(isinstance(v, str) for v in last):
                raise HTTPException(400, "无效分页")
        model = Memory if kind == "memory" else Photo
        timestamp = Memory.start_time if kind == "memory" else Photo.photo_time
        # ISO timestamp + UUID give a portable, stable key including null times.
        time_key = func.coalesce(cast(timestamp, String), "")
        node_key = _uuid_expr(kind, model.id)
        if kind == "memory":
            raw_left = self._candidate_memory_ids(left)
            raw_right = self._candidate_memory_ids(right)
            if raw_left is None or raw_right is None:
                left_member_ids = select(self.mm.c.memory_id).where(self.mm.c.node == left)
                right_member_ids = select(self.mm.c.memory_id).where(self.mm.c.node == right)
            else:
                cand_common = list(set(raw_left) & set(raw_right))
                if not cand_common:
                    return {
                        "objects": [a, b],
                        "items": [],
                        "has_more": False,
                        "next_cursor": None,
                    }
                ev_mm = self._build_mm(
                    memory_filter=Memory.id.in_(cand_common),
                    cte_prefix="relation_evidence",
                    allowed_types={a["type"], b["type"]},
                )
                left_member_ids = select(ev_mm.c.memory_id).where(ev_mm.c.node == left)
                right_member_ids = select(ev_mm.c.memory_id).where(ev_mm.c.node == right)
        else:
            left_member_ids = self._node_photo_ids(left)
            right_member_ids = self._node_photo_ids(right)
        query = select(node_key.label("node"), time_key.label("time")).where(
            model.id.in_(left_member_ids),
            model.id.in_(right_member_ids),
            self.memory_scope if kind == "memory" else self.photo_scope,
        )
        if last is not None:
            query = query.where(
                or_(time_key < last[0], and_(time_key == last[0], node_key > last[1]))
            )
        rows = self.db.execute(
            query.order_by(time_key.desc(), node_key).limit(limit + 1)
        ).all()
        has_more, rows = len(rows) > limit, rows[:limit]
        return {
            "objects": [a, b],
            "items": self.hydrate([row.node for row in rows]),
            "has_more": has_more,
            "next_cursor": (
                self._next([rows[-1].time, rows[-1].node], context)
                if has_more and rows
                else None
            ),
        }

    def search(self, kind="person", q="", limit=20, cursor=None):
        if kind not in TYPES or not 1 <= limit <= 50:
            raise HTTPException(400, "无效的类型或数量")
        if kind == "person":
            query = select(
                _uuid_expr(kind, FaceIdentity.id).label("node"),
                func.coalesce(FaceIdentity.identity_name, "未命名人物").label("label"),
            ).where(self.person_scope)
        elif kind == "memory":
            query = select(
                _uuid_expr(kind, Memory.id).label("node"), Memory.title.label("label")
            ).where(self.memory_scope)
        elif kind == "photo":
            query = select(
                _uuid_expr(kind, Photo.id).label("node"), Photo.filename.label("label")
            ).where(self.photo_scope)
        else:
            c_col = func.coalesce(func.trim(PhotoMetadata.country), "")
            p_col = func.coalesce(func.trim(PhotoMetadata.province), "")
            ci_col = func.coalesce(func.trim(PhotoMetadata.city), "")
            d_col = func.coalesce(func.trim(PhotoMetadata.district), "")
            distinct_regions = (
                select(
                    c_col.label("country"),
                    p_col.label("province"),
                    ci_col.label("city"),
                    d_col.label("district"),
                    func.min(PhotoMetadata.province).label("raw_province"),
                    func.min(PhotoMetadata.city).label("raw_city"),
                    func.min(PhotoMetadata.district).label("raw_district"),
                )
                .select_from(Photo)
                .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .where(
                    self.photo_scope,
                    or_(p_col != "", ci_col != "", d_col != ""),
                )
                .group_by(c_col, p_col, ci_col, d_col)
                .cte("relation_distinct_regions")
            )
            parts = []
            for level in REGION_FIELDS[1:]:
                parts.append(
                    select(
                        _region_expr(level, distinct_regions.c).label("node"),
                        distinct_regions.c[f"raw_{level}"].label("label"),
                    ).where(distinct_regions.c[level] != "")
                )
            parts.append(
                select(_uuid_expr("place:scene", Scene.id), Scene.name)
                .select_from(Photo)
                .join(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
                .join(Scene, Scene.id == PhotoMetadata.scene_id)
                .where(self.photo_scope, self.scene_scope)
            )
            parts.append(
                select(_uuid_expr("place:scene", Scene.id), Scene.name).where(
                    Scene.owner_id == self.owner
                )
            )
            parts.append(
                select(self.places.c.node, MemoryPlace.name).join(
                    MemoryPlace, MemoryPlace.id == self.places.c.link_id
                )
            )
            sources = union(*parts).subquery()
            query = select(
                sources.c.node, func.min(sources.c.label).label("label")
            ).group_by(sources.c.node)
        source = query.subquery()
        query = select(source).where(
            source.c.label.contains(q.strip(), autoescape=True)
        )
        context = ["search", kind, q.strip(), limit]
        last = self._cursor(cursor, context)
        if last is not None:
            if len(last) != 1 or not isinstance(last[0], str):
                raise HTTPException(400, "无效分页")
            query = query.where(source.c.node > last[0])
        rows = self.db.execute(query.order_by(source.c.node).limit(limit + 1)).all()
        has_more, rows = len(rows) > limit, rows[:limit]
        return {
            "items": self.hydrate([row.node for row in rows]),
            "has_more": has_more,
            "next_cursor": (
                self._next([rows[-1].node], context) if has_more and rows else None
            ),
        }
