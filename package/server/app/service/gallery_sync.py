"""Database boundaries shared by gallery removal, scanning and import completion."""
from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import and_, or_
from sqlalchemy.orm import Query, Session, attributes

from app.db.models.photo import Photo
from app.db.models.task import INTERACTIVE_TASK_PRIORITY, Task, TaskStatus, TaskType
from app.db.models.user import User
from app.service.user_storage import configured_storage_base, get_user_root, legacy_storage_base


def path_key(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.expanduser(path)))


def contains(root: str, path: str) -> bool:
    if not root or not path:
        return False
    root, path = path_key(root), path_key(path)
    return contains_key(root, path)


def contains_key(root: str, path: str) -> bool:
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False


def lock_user(db: Session, owner_id: UUID | str) -> User:
    """Serialize config changes and import commits, including across processes.

    An UPDATE also takes a writer lock on SQLite, where SELECT FOR UPDATE is
    ignored. Callers retain it until their transaction commits or rolls back.
    Read settings directly from the DB, bypassing the process-local config cache.
    """
    owner_id = UUID(str(owner_id))
    db.query(User).filter(User.id == owner_id).update({User.id: User.id}, synchronize_session=False)
    user = db.query(User).populate_existing().filter(User.id == owner_id).one()
    return user


def external_roots(user: User) -> list[str]:
    return list(((user.settings or {}).get('storage') or {}).get('external_directories') or [])


def managed_roots(user: User) -> list[str]:
    settings = user.settings or {}
    return [get_user_root(user.id, configured_storage_base(settings)),
            os.path.join(legacy_storage_base(settings), 'uploads')]


def import_allowed(user: User, path: str) -> bool:
    return any(contains(root, path) for root in external_roots(user) + managed_roots(user))


_DEFAULT_IMPORT_ALLOWED = import_allowed
CANCELLED_SOURCE_ERROR = '照片来源已移除或文件已失效'


def owned_path_tasks(db: Session, owner_id: UUID) -> Query:
    """Include legacy tasks whose owner lives only in their JSON payload."""
    return db.query(Task).filter(
        or_(Task.owner_id == owner_id, and_(
            Task.owner_id.is_(None), Task.payload['user_id'].as_string() == str(owner_id))),
        Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING, TaskStatus.FAILED]),
    )


def cancel_path_tasks(db: Session, owner_id: UUID, predicate: Callable[[str], bool]) -> int:
    file_path_col = Task.payload['file_path'].as_string()
    rows = (
        owned_path_tasks(db, owner_id)
        .filter(file_path_col.isnot(None))
        .with_entities(Task.id, file_path_col)
        .all()
    )
    matched_ids = [task_id for task_id, path in rows if path and predicate(path)]
    if not matched_ids:
        return 0
    for offset in range(0, len(matched_ids), 500):
        chunk = matched_ids[offset:offset + 500]
        db.query(Task).filter(Task.id.in_(chunk)).update(
            {Task.status: TaskStatus.CANCELLED, Task.error: CANCELLED_SOURCE_ERROR},
            synchronize_session=False,
        )
    identity_map = getattr(db, 'identity_map', None)
    if identity_map:
        matched_set = set(matched_ids)
        for instance in list(identity_map.values()):
            if isinstance(instance, Task) and instance.id in matched_set:
                attributes.set_committed_value(instance, 'status', TaskStatus.CANCELLED)
                attributes.set_committed_value(instance, 'error', CANCELLED_SOURCE_ERROR)
    db.flush()
    return len(matched_ids)


def delete_index(db: Session, owner_id: UUID, photos: Iterable[Photo]) -> int:
    """Reuse cascade/album/thumbnail cleanup, never remove original media."""
    from app.crud.photo import batch_delete_photos_db
    from app.db.models.index_log import IndexLog
    photos = list(photos)
    if not photos:
        return 0
    for photo in photos:
        db.add(IndexLog(action='deleted', file_path=photo.file_path, photo_id=photo.id, owner_id=owner_id))
    return batch_delete_photos_db(db, [photo.id for photo in photos], is_delete_file=False, user_id=owner_id)


def removal_tasks(db: Session, owner_id: UUID) -> Query:
    return db.query(Task).filter(Task.type == TaskType.REMOVE_GALLERY, Task.owner_id == owner_id)


def active_removal_roots(db: Session, owner_id: UUID) -> list[str]:
    return [
        task.payload['path'] for task in removal_tasks(db, owner_id)
        .filter(Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING]))
    ]


def ensure_removable(path: str, protected_roots: Iterable[str]) -> None:
    for root in map(path_key, protected_roots):
        if contains_key(path, root) or contains_key(root, path):
            raise ValueError('该路径与主存储或其他已添加文件夹重叠，请移除准确的图库目录')


def queue_gallery_removal(db: Session, owner_id: UUID, raw_path: str) -> tuple[list[str], Task]:
    if not isinstance(raw_path, str) or not raw_path.strip() or '\x00' in raw_path:
        raise ValueError('请提供有效的文件夹绝对路径')
    raw_path = os.path.expanduser(raw_path.strip())
    if not os.path.isabs(raw_path):
        raise ValueError('请提供文件夹绝对路径')
    path = path_key(raw_path)
    if Path(path).parent == Path(path):
        raise ValueError('不能移除磁盘根目录')
    user = lock_user(db, owner_id)
    roots = external_roots(user)
    remaining = [root for root in roots if path_key(root) != path]
    ensure_removable(path, managed_roots(user) + remaining)
    task = (removal_tasks(db, owner_id)
            .filter(Task.payload['path'].as_string() == path)
            .order_by(Task.created_at.desc()).first())
    if task and task.status in (TaskStatus.PENDING, TaskStatus.PROCESSING):
        db.commit()
        return remaining, task
    if task and task.status == TaskStatus.COMPLETED and len(remaining) == len(roots):
        db.commit()
        return remaining, task
    if any(contains_key(path, root) or contains_key(root, path)
           for root in active_removal_roots(db, owner_id)):
        raise ValueError('有重叠的文件夹正在移除，请等待清理完成')

    if not task or task.status == TaskStatus.COMPLETED:
        task = Task(type=TaskType.REMOVE_GALLERY, status=TaskStatus.PENDING,
                    owner_id=owner_id, payload={'path': path}, priority=INTERACTIVE_TASK_PRIORITY,
                    created_at=datetime.now(timezone.utc))
        db.add(task)
    else:
        task.status = TaskStatus.PENDING
        task.error = None
        task.next_retry_at = None
        task.attempt_count = 0

    # Commit the job and detach its directory together.
    from app.core.config_manager import config_manager
    settings = dict(user.settings or {})
    settings['storage'] = dict(settings.get('storage') or {}, external_directories=remaining)
    config_manager.update_user_config(user.id, settings, db)
    return remaining, task
