"""Per-owner monotonic domain revision bus and automatic cache invalidation.

Bridges two write paths into a single source of truth for cache coherence:
1. FastAPI REST / ORM mutations via SQLAlchemy ``SessionLocal`` commit hooks
   (0ms immediate ``read_cache`` eviction + immediate ``domain.rev`` SSE push).
2. Background worker subprocess task completions via ``TaskManager._event_queue_reader``
   (3.0s coalesced ``read_cache`` expiry cap + 4.0s batched ``domain.rev`` SSE push
   during scan bursts).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Iterable

from app.core.read_cache import active_cached_owners, invalidate_user_cache, register_idle_cleanup

logger = logging.getLogger("app.core.domain_revision")

DOMAINS: tuple[str, ...] = (
    "photos",
    "albums",
    "faces",
    "locations",
    "memories",
    "tickets",
)

# Initialize from millisecond wall-clock epoch so server restarts always
# produce strictly larger revisions than any open browser tab's memory state.
_BOOT_BASE_REVISION: int = int(time.time() * 1000)
_LOCK = threading.Lock()
_USER_REVISIONS: dict[str, dict[str, int]] = {}
_MAX_TRACKED_USERS = 256

WORKER_COALESCE_WINDOW_SECONDS = 3.0

# Maps each logical domain to all read_cache namespaces whose results can change
# when data in that domain mutates.
DOMAIN_TO_CACHE_NAMESPACES: dict[str, frozenset[str]] = {
    "photos": frozenset({"photos", "default", "storage", "tags", "nav"}),
    "albums": frozenset({"albums", "photos", "default", "nav"}),
    "faces": frozenset({"faces", "albums", "photos", "default", "location", "memories"}),
    "locations": frozenset({"location", "albums", "photos", "default"}),
    "memories": frozenset({"memories", "nav"}),
    "tickets": frozenset({"tickets", "memories", "albums", "nav"}),
}

# Operational / ephemeral tables intentionally excluded from domain invalidation:
# tasks, system_state, notifications, llm_usage_daily, agent_sessions, agent_messages,
# agent_action_plans, agent_tokens, ai_artifacts, index_logs, storage_roots, users,
# vault_unlock_sessions, toolbox_plans, toolbox_plan_items, cleanup_*.
TABLE_TO_DOMAINS: dict[str, tuple[str, ...]] = {
    "photos": ("photos", "albums", "faces", "locations", "memories"),
    "photo_exif": ("photos", "albums", "locations"),
    "photo_metadata": ("photos", "albums", "locations"),
    "photo_tags": ("photos", "albums"),
    "photo_tag_relations": ("photos", "albums"),
    "clip_categories": ("photos", "albums"),
    "clip_rule_revisions": ("photos", "albums"),
    "photo_tag_decisions": ("photos", "albums"),
    "photo_colors": ("photos",),
    "image_descriptions": ("photos",),
    "image_scores": ("photos",),
    "image_vectors": ("photos",),
    "ocr_results": ("photos",),
    "image_clusters": ("photos",),
    "photo_clusters": ("photos",),
    "photo_declutter_records": ("photos",),
    "daily_frame_calendars": ("photos",),
    "daily_frames": ("photos",),
    "daily_frame_works": ("photos",),
    "moment_day_captions": ("photos", "memories"),
    "privacy_vaults": ("photos", "albums", "faces", "locations", "memories"),
    "albums": ("albums", "photos", "tickets"),
    "album_photos": ("albums", "photos", "tickets"),
    "album_shared_users": ("albums", "photos"),
    "face_identities": ("faces", "albums", "photos", "memories"),
    "faces": ("faces", "albums", "photos", "memories"),
    "face_clusters": ("faces",),
    "person_timeline_hides": ("faces",),
    "scenes": ("locations", "albums", "photos"),
    "memories": ("memories", "tickets"),
    "memory_photos": ("memories",),
    "memory_people": ("memories", "faces"),
    "memory_places": ("memories", "locations"),
    "memory_tickets": ("memories", "tickets"),
    "memory_evidence": ("memories",),
    "memory_relations": ("memories",),
    "life_chapters": ("memories",),
    "train_tickets": ("tickets", "memories", "albums"),
    "flight_tickets": ("tickets", "memories", "albums"),
    "album_tickets": ("tickets", "albums", "memories"),
    "ticket_dismissals": ("tickets", "memories"),
}

# Maps worker TaskType values to affected domains when a background worker
# subprocess commits changes in its own OS process.
TASK_TYPE_TO_DOMAINS: dict[str, tuple[str, ...]] = {
    "SCAN_FOLDER": ("photos", "albums", "locations", "faces", "memories"),
    "SCAN_ALBUM": ("photos", "albums", "locations", "faces", "memories"),
    "REMOVE_GALLERY": ("photos", "albums", "locations", "faces", "memories"),
    "PROCESS_BASIC": ("photos", "albums", "locations", "memories"),
    "GENERATE_THUMBNAIL": ("photos", "albums"),
    "ORGANIZE_PHOTOS": ("photos", "albums"),
    "BATCH_RENAME": ("photos",),
    "BATCH_TIME_FROM_FILENAME": ("photos", "albums", "locations", "memories"),
    "SCAN_PANORAMA": ("photos",),
    "EXTRACT_METADATA": ("photos", "albums", "locations"),
    "REBUILD_METADATA": ("photos", "albums", "locations"),
    "CLASSIFY_IMAGE": ("photos", "albums"),
    "CLASSIFY_IMAGE_CLIP": ("photos", "albums"),
    "EXTRACT_EMOTION": ("photos",),
    "OCR": ("photos",),
    "VISUAL_DESCRIPTION": ("photos",),
    "IMAGE_EMBEDDING": ("photos",),
    "IMAGE_SCORE": ("photos",),
    "SIMILAR_PHOTO_CLUSTERING": ("photos",),
    "FIND_DUPLICATE_PHOTOS": ("photos",),
    "RENDER_DAILY_FRAME": ("photos",),
    "RECOGNIZE_FACE": ("faces", "albums", "photos", "memories"),
    "CLUSTER_FACES": ("faces", "albums", "photos", "memories"),
    "RECOGNIZE_TICKET": ("tickets", "memories", "albums"),
    "ASSOCIATE_JOURNEYS": ("tickets", "memories", "albums"),
    "DISCOVER_CHAPTERS": ("memories",),
}


def _ensure_owner_locked(owner_str: str) -> dict[str, int]:
    revs = _USER_REVISIONS.get(owner_str)
    if revs is None:
        if len(_USER_REVISIONS) >= _MAX_TRACKED_USERS:
            # Drop oldest tracked user entry; next access re-seeds monotonically
            oldest_key = next(iter(_USER_REVISIONS))
            _USER_REVISIONS.pop(oldest_key, None)
        seed = max(_BOOT_BASE_REVISION, int(time.time() * 1000))
        revs = {d: seed for d in DOMAINS}
        _USER_REVISIONS[owner_str] = revs
    return revs


def get_user_revisions(owner_id: Any) -> dict[str, int]:
    """Return a snapshot copy of the current monotonic domain revisions for ``owner_id``."""
    if owner_id is None:
        seed = max(_BOOT_BASE_REVISION, int(time.time() * 1000))
        return {d: seed for d in DOMAINS}
    owner_str = str(owner_id)
    with _LOCK:
        return dict(_ensure_owner_locked(owner_str))


def domains_for_table(table_name: str | None) -> tuple[str, ...]:
    if not table_name:
        return ()
    return TABLE_TO_DOMAINS.get(table_name, ())


def extract_entity_owner_id(instance: Any) -> str | None:
    """Extract owner_id / user_id from an ORM instance without triggering lazy loads."""
    inst_dict = getattr(instance, "__dict__", None)
    if isinstance(inst_dict, dict):
        raw = inst_dict.get("owner_id") or inst_dict.get("user_id")
        if raw is not None:
            return str(raw)
        for rel_name in ("photo", "album", "memory", "identity", "calendar"):
            rel_obj = inst_dict.get(rel_name)
            if rel_obj is not None:
                rel_dict = getattr(rel_obj, "__dict__", None)
                if isinstance(rel_dict, dict):
                    rel_owner = rel_dict.get("owner_id") or rel_dict.get("user_id")
                    if rel_owner is not None:
                        return str(rel_owner)
    raw_attr = getattr(instance, "owner_id", None) if hasattr(instance, "__tablename__") else None
    if raw_attr is not None:
        return str(raw_attr)
    return None


def record_dirty_domains(
    session_info: dict[str, Any],
    owner_id: Any,
    domains: Iterable[str],
) -> None:
    domain_tuple = tuple(d for d in domains if d in DOMAIN_TO_CACHE_NAMESPACES)
    if not domain_tuple:
        return
    dirty_map: dict[str | None, set[str]] | None = session_info.get("_dirty_domain_owners")
    if dirty_map is None:
        dirty_map = {}
        session_info["_dirty_domain_owners"] = dirty_map
    owner_key = str(owner_id) if owner_id is not None else None
    bucket = dirty_map.get(owner_key)
    if bucket is None:
        bucket = set()
        dirty_map[owner_key] = bucket
    bucket.update(domain_tuple)


def _publish_domain_rev_event(
    owner_str: str,
    revs_snapshot: dict[str, int],
    bumped_domains: list[str],
    source: str,
) -> None:
    payload = {
        "owner_id": owner_str,
        "revisions": revs_snapshot,
        "domains": bumped_domains,
        "source": source,
    }
    try:
        from app.service.task_manager import TaskManager

        tm = TaskManager._instance
        if tm is not None:
            tm.publish_event("domain.rev", payload)
            return
    except Exception as exc:
        logger.debug("TaskManager domain.rev publish skipped: %s", exc)

    try:
        from app.service.notification_manager import NotificationManager

        nm = NotificationManager._instance
        if nm is not None:
            nm.publish_to_user(owner_str, "domain.rev", payload)
    except Exception as exc:
        logger.debug("NotificationManager domain.rev publish skipped: %s", exc)


def bump_user_domains(
    owner_id: Any,
    domains: Iterable[str],
    *,
    source: str = "rest",
    publish: bool = True,
) -> dict[str, dict[str, int]]:
    """Increment domain revisions, invalidate server ``read_cache``, and emit ``domain.rev``.

    If ``owner_id is None`` (e.g. a PK-only bulk SQL UPDATE/DELETE), all currently
    active owners in ``_USER_REVISIONS`` and ``read_cache`` are bumped safely.
    """
    valid_domains = sorted({d for d in domains if d in DOMAIN_TO_CACHE_NAMESPACES})
    if not valid_domains:
        return {}

    namespaces: set[str] = set()
    for d in valid_domains:
        namespaces.update(DOMAIN_TO_CACHE_NAMESPACES[d])

    coalesce = WORKER_COALESCE_WINDOW_SECONDS if source == "worker" else 0.0

    with _LOCK:
        if owner_id is not None:
            target_owners = [str(owner_id)]
        else:
            target_owners = sorted(set(_USER_REVISIONS.keys()) | active_cached_owners())

        snapshots: dict[str, dict[str, int]] = {}
        now_seed = int(time.time() * 1000)
        for owner_str in target_owners:
            revs = _ensure_owner_locked(owner_str)
            for d in valid_domains:
                # Monotonic increment that also stays >= wall-clock ms
                revs[d] = max(revs[d] + 1, now_seed)
            snapshots[owner_str] = dict(revs)

    for owner_str, snap in snapshots.items():
        invalidate_user_cache(owner_str, namespaces, coalesce_window=coalesce)
        if publish:
            _publish_domain_rev_event(owner_str, snap, valid_domains, source)

    return snapshots


def flush_committed_domain_owners(
    dirty_map: dict[str | None, set[str]] | None,
    *,
    source: str = "rest",
) -> None:
    if not dirty_map:
        return
    # If wildcard None is present, merge its domains into every specific owner and active owners.
    wildcard_domains = dirty_map.get(None)
    if wildcard_domains:
        bump_user_domains(None, wildcard_domains, source=source)
    for owner_key, doms in dirty_map.items():
        if owner_key is None or not doms:
            continue
        other_doms = doms - wildcard_domains if wildcard_domains else doms
        if other_doms:
            bump_user_domains(owner_key, other_doms, source=source)


def handle_worker_task_event(event: str, data: dict[str, Any] | None) -> None:
    """Bridge worker subprocess task events to parent-process cache invalidation."""
    if not isinstance(data, dict):
        return
    task_type = str(data.get("type") or "")
    domains = TASK_TYPE_TO_DOMAINS.get(task_type)
    if not domains:
        return
    status = str(data.get("status") or "")
    # Evict/bump when a worker task finishes, OR during incremental folder scan progress
    # when new/deleted items have been committed in batches.
    should_bump = status == "completed" or (
        event == "task.updated"
        and task_type in ("SCAN_FOLDER", "SCAN_ALBUM", "REMOVE_GALLERY")
        and int(data.get("processed_items") or 0) > 0
    )
    if not should_bump:
        return
    owner_id = data.get("owner_id")
    bump_user_domains(owner_id, domains, source="worker", publish=True)


def clear_domain_revisions() -> None:
    global _BOOT_BASE_REVISION
    with _LOCK:
        _USER_REVISIONS.clear()
        _BOOT_BASE_REVISION = int(time.time() * 1000)


register_idle_cleanup(clear_domain_revisions)
