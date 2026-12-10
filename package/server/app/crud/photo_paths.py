"""SQL predicates for legacy absolute/relative photo paths and indexed storage roots."""

import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import and_, case, func, literal, or_
from sqlalchemy.orm import Session

from app.db.models.photo import Photo
from app.db.sql import is_sqlite_session


def normalized_file_path():
    return func.replace(Photo.file_path, "\\", "/")


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def stored_prefixes(directory: str) -> list[str]:
    """Include historical relative uploads as well as absolute scan paths."""
    directory = (directory or "").replace("\\", "/").rstrip("/")
    if not directory:
        return []
    prefixes = {directory}
    try:
        relative = os.path.relpath(directory).replace("\\", "/").rstrip("/")
        if relative and relative != directory:
            prefixes.update((relative, "./" + relative))
    except ValueError:
        pass
    return [prefix + "/" for prefix in sorted(prefixes)]


def under_directory(directory: str):
    patterns = [normalized_file_path().like(escape_like(prefix) + "%", escape="\\")
                for prefix in stored_prefixes(directory)]
    return or_(*patterns) if patterns else False


def under_browse_folder(folder: str):
    folder = folder.strip().replace("\\", "/").strip("/")
    prefix = escape_like(folder) + "/%"
    path = normalized_file_path()
    return or_(path.like(prefix, escape="\\"), path.like("%/" + prefix, escape="\\"))


def _norm_abs(path_value: str) -> str:
    return os.path.normcase(os.path.abspath(path_value)).replace("\\", "/").rstrip("/")


def _storage_root_abs_path(root) -> Optional[str]:
    from app.service import storage_paths

    try:
        resolved = storage_paths.root_path(
            {
                "id": str(root.id),
                "owner_id": str(root.owner_id),
                "kind": root.kind,
                "location": root.location,
            }
        )
        return _norm_abs(str(resolved))
    except Exception:
        return None


def find_matching_storage_root(db: Session, user_id: UUID, abs_root_dir: str):
    """Return ``(StorageRoot, rel_prefix_under_root)`` if ``abs_root_dir`` maps to an owned StorageRoot."""
    if not isinstance(db, Session) or not user_id or not abs_root_dir:
        return None
    from app.db.models.storage_root import StorageRoot

    target = _norm_abs(abs_root_dir)
    roots = db.query(StorageRoot).filter(StorageRoot.owner_id == user_id).all()
    best = None
    best_len = -1
    for root in roots:
        root_abs = _storage_root_abs_path(root)
        if not root_abs:
            continue
        if target == root_abs and len(root_abs) > best_len:
            best = (root, "")
            best_len = len(root_abs)
        elif target.startswith(root_abs + "/") and len(root_abs) > best_len:
            # Preserve original case for relative prefix under the matched root.
            orig_target = os.path.abspath(abs_root_dir).replace("\\", "/").rstrip("/")
            rel_sub = orig_target[len(root_abs) + 1 :]
            best = (root, rel_sub)
            best_len = len(root_abs)
    return best


def user_has_legacy_null_root_photos(db: Session, user_id: UUID) -> bool:
    if not isinstance(db, Session) or not user_id:
        return True
    return (
        db.query(Photo.id)
        .filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False,
            Photo.storage_root_id.is_(None),
        )
        .first()
        is not None
    )


def relative_prefix_clause(db: Session, rel_dir: str, *, direct: bool = False):
    """Build an index-friendly prefix predicate on ``Photo.storage_relative_path``.

    On SQLite's default ``BINARY`` collation, ``ord('/') + 1 == ord('0')`` so
    ``>= '{rel_dir}/' AND < '{rel_dir}0'`` matches the exact directory prefix
    via a B-tree range seek on ``ix_photos_storage_reference``.
    """
    clean = (rel_dir or "").replace("\\", "/").strip("/")
    sqlite = is_sqlite_session(db)
    clauses = []
    if clean:
        if sqlite:
            clauses.append(Photo.storage_relative_path >= f"{clean}/")
            clauses.append(Photo.storage_relative_path < f"{clean}0")
        else:
            clauses.append(Photo.storage_relative_path.like(escape_like(clean) + "/%", escape="\\"))
        if direct:
            if sqlite:
                clauses.append(func.instr(func.substr(Photo.storage_relative_path, len(clean) + 2), "/") == 0)
            else:
                clauses.append(~Photo.storage_relative_path.like(escape_like(clean) + "/%/%", escape="\\"))
    elif direct:
        if sqlite:
            clauses.append(func.instr(Photo.storage_relative_path, "/") == 0)
        else:
            clauses.append(~Photo.storage_relative_path.like("%/%"))
    return and_(*clauses) if clauses else None


def count_root_photos_indexed(db: Session, user_id: UUID, abs_root_dir: str) -> Optional[int]:
    """Count photos under ``abs_root_dir`` using ``ix_photos_storage_reference`` when available."""
    match = find_matching_storage_root(db, user_id, abs_root_dir)
    if match is None:
        return None
    root, rel_sub = match
    q = db.query(func.count(Photo.id)).filter(
        Photo.owner_id == user_id,
        Photo.storage_root_id == root.id,
        Photo.is_deleted == False,
    )
    prefix_cond = relative_prefix_clause(db, rel_sub, direct=False)
    if prefix_cond is not None:
        q = q.filter(prefix_cond)
    total = int(q.scalar() or 0)
    if user_has_legacy_null_root_photos(db, user_id):
        legacy_count = int(
            db.query(func.count(Photo.id))
            .filter(
                Photo.owner_id == user_id,
                Photo.is_deleted == False,
                Photo.storage_root_id.is_(None),
                under_directory(abs_root_dir),
            )
            .scalar()
            or 0
        )
        total += legacy_count
    return total


def bucket_folder_children_indexed(
    db: Session,
    user_id: UUID,
    abs_root_dir: str,
    rel_dir: str,
) -> Optional[Tuple[int, Dict[str, int]]]:
    """Aggregate ``(own_count, child_counts)`` directly inside ``ix_photos_storage_reference``."""
    match = find_matching_storage_root(db, user_id, abs_root_dir)
    if match is None:
        return None
    root, base_rel = match
    parts = [p for p in (base_rel.strip("/"), (rel_dir or "").replace("\\", "/").strip("/")) if p]
    full_rel = "/".join(parts)

    sqlite = is_sqlite_session(db)
    if full_rel:
        tail = func.substr(Photo.storage_relative_path, len(full_rel) + 2)
    else:
        tail = Photo.storage_relative_path

    slash_pos = func.instr(tail, "/") if sqlite else func.strpos(tail, "/")
    bucket_expr = case(
        (slash_pos == 0, literal("")),
        else_=func.substr(tail, 1, slash_pos - 1),
    ).label("bucket")

    q = db.query(bucket_expr, func.count(Photo.id)).filter(
        Photo.owner_id == user_id,
        Photo.storage_root_id == root.id,
        Photo.is_deleted == False,
    )
    prefix_cond = relative_prefix_clause(db, full_rel, direct=False)
    if prefix_cond is not None:
        q = q.filter(prefix_cond)

    own_count = 0
    child_counts: Dict[str, int] = {}
    for bucket, cnt in q.group_by(bucket_expr).all():
        cnt_int = int(cnt or 0)
        if not bucket:
            own_count += cnt_int
        else:
            child_counts[bucket] = child_counts.get(bucket, 0) + cnt_int

    if user_has_legacy_null_root_photos(db, user_id):
        from app.utils.path import _normalize

        abs_dir = _normalize(os.path.join(abs_root_dir, rel_dir)) if rel_dir else _normalize(abs_root_dir)
        legacy_rows = (
            db.query(Photo._file_path)
            .filter(
                Photo.owner_id == user_id,
                Photo.is_deleted == False,
                Photo.storage_root_id.is_(None),
                under_directory(abs_dir),
            )
            .all()
        )
        for (fp,) in legacy_rows:
            if not fp:
                continue
            norm_fp = _normalize(fp)
            if norm_fp == abs_dir:
                own_count += 1
                continue
            if not norm_fp.startswith(abs_dir + "/"):
                continue
            rem = norm_fp[len(abs_dir) + 1 :]
            sep = rem.find("/")
            if sep == -1:
                own_count += 1
            else:
                name = rem[:sep]
                child_counts[name] = child_counts.get(name, 0) + 1

    return own_count, child_counts


def build_indexed_folder_filter(
    db: Session,
    user_id: Optional[UUID],
    folder: str,
    *,
    folder_direct: bool = False,
):
    """Build an indexed ``StorageRoot`` predicate for browse/absolute ``folder`` filters.

    Returns ``None`` when no matching ``StorageRoot`` exists (callers fall back
    to the legacy ``normalized_file_path().like(...)`` predicate).
    """
    if not isinstance(db, Session) or not user_id or not folder or not folder.strip():
        return None
    from app.utils.path import get_user_roots, _normalize

    clean = folder.strip().replace("\\", "/").rstrip("/")
    matched_root = None
    rel_sub = ""
    if clean.startswith("/"):
        match = find_matching_storage_root(db, user_id, clean)
        if match is not None:
            matched_root, rel_sub = match
    else:
        parts = clean.strip("/").split("/")
        root_label = parts[0]
        remainder = "/".join(parts[1:])
        for r in get_user_roots(user_id, db):
            norm_r = _normalize(r)
            if (os.path.basename(norm_r) or norm_r) == root_label:
                match = find_matching_storage_root(db, user_id, norm_r)
                if match is not None:
                    matched_root, base_rel = match
                    sub_parts = [p for p in (base_rel.strip("/"), remainder.strip("/")) if p]
                    rel_sub = "/".join(sub_parts)
                break

    if matched_root is None:
        return None

    indexed_parts = [Photo.storage_root_id == matched_root.id]
    prefix_cond = relative_prefix_clause(db, rel_sub, direct=folder_direct)
    if prefix_cond is not None:
        indexed_parts.append(prefix_cond)
    indexed_clause = and_(*indexed_parts)

    if not user_has_legacy_null_root_photos(db, user_id):
        return indexed_clause

    esc = escape_like(clean)
    norm_legacy = func.replace(Photo._file_path, "\\", "/")
    if clean.startswith("/"):
        legacy = norm_legacy.like(esc + "/%", escape="\\")
        if folder_direct:
            legacy = and_(legacy, ~norm_legacy.like(esc + "/%/%", escape="\\"))
    else:
        legacy = norm_legacy.like("%/" + esc + "/%", escape="\\")
        if folder_direct:
            legacy = and_(legacy, ~norm_legacy.like("%/" + esc + "/%/%", escape="\\"))
    return or_(indexed_clause, and_(Photo.storage_root_id.is_(None), legacy))
