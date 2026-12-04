"""值守补测：图库移除队列的重叠保护与失败任务复位。

覆盖 app/service/gallery_sync.py 中长期未触达的分支：
- queue_gallery_removal 遇到"有重叠的文件夹正在移除"时拒绝新任务；
- 已完成且目录已摘除的任务被复用，不再新建任务；
- 失败任务被重新武装（清空 error / 重试计数 / 下次重试时间）。
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.core.config_manager import config_manager
from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.user import User
from app.service import gallery_sync

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture
def galleries(face_sqlite_session, tmp_path, monkeypatch):
    """一个用户挂了两个互不重叠的图库目录：libs/a 与 other。"""
    db = face_sqlite_session
    db.connection().exec_driver_sql('PRAGMA foreign_keys=ON')
    libs = tmp_path / 'libs'
    first = libs / 'a'
    first.mkdir(parents=True)
    other = tmp_path / 'other'
    other.mkdir()
    user = User(id=uuid4(), username=str(uuid4()), settings={
        'storage': {'external_directories': [str(first), str(other)],
                    'photo_storage_path': str(tmp_path / 'managed')},
        'filter': {'enable': False},
    })
    db.add(user)
    db.commit()
    monkeypatch.setattr('app.service.user_storage.write_user_config', lambda *args: None)
    config_manager._user_cache.clear()
    yield db, user, libs, first, other
    config_manager._user_cache.clear()


def _removal_tasks(db, owner_id):
    return db.query(Task).filter(Task.type == TaskType.REMOVE_GALLERY,
                                 Task.owner_id == owner_id).all()


def _stored_roots(db, user_id):
    stored = db.query(User).filter(User.id == user_id).populate_existing().one()
    return gallery_sync.external_roots(stored)


@pytest.mark.parametrize('target', ['child', 'parent'])
def test_overlapping_active_removal_is_refused(galleries, target):
    """目录正在移除时，重叠的子目录/父目录都不能再排队移除。"""
    db, user, libs, first, other = galleries
    # 先把 libs/a 排队移除：目录立刻从配置里摘除，但任务仍在进行中。
    _, running = gallery_sync.queue_gallery_removal(db, user.id, str(first))
    running_id = running.id
    assert running.status == TaskStatus.PENDING
    assert _stored_roots(db, user.id) == [str(other)]

    target_path = str(first / '2026') if target == 'child' else str(libs)
    with pytest.raises(ValueError, match='有重叠的文件夹正在移除'):
        gallery_sync.queue_gallery_removal(db, user.id, target_path)
    db.rollback()

    assert _stored_roots(db, user.id) == [str(other)]
    assert [task.id for task in _removal_tasks(db, user.id)] == [running_id]


def test_completed_removal_is_reused_once_the_directory_is_detached(galleries):
    """目录已从配置摘除且旧任务已完成时，重复移除沿用同一个任务。"""
    db, user, _, first, other = galleries
    # 目录早已从配置里摘除（上一轮移除已收尾）。
    settings = dict(user.settings or {})
    settings['storage'] = dict(settings.get('storage') or {})
    settings['storage']['external_directories'] = [str(other)]
    user.settings = settings
    db.commit()
    done = Task(type=TaskType.REMOVE_GALLERY, owner_id=user.id, status=TaskStatus.COMPLETED,
                payload={'path': gallery_sync.path_key(str(first))})
    db.add(done)
    db.commit()
    done_id = done.id

    remaining, task = gallery_sync.queue_gallery_removal(db, user.id, str(first))

    assert task.id == done_id
    assert task.status == TaskStatus.COMPLETED
    assert remaining == [str(other)]
    assert _stored_roots(db, user.id) == [str(other)]
    assert len(_removal_tasks(db, user.id)) == 1


def test_failed_removal_is_rearmed_instead_of_duplicated(galleries):
    """失败任务被重新置为待处理并清空重试状态，不新建第二个任务。"""
    db, user, _, first, other = galleries
    failed = Task(type=TaskType.REMOVE_GALLERY, owner_id=user.id, status=TaskStatus.FAILED,
                  error='cleanup failed', attempt_count=3,
                  next_retry_at=datetime.now(timezone.utc) + timedelta(hours=1),
                  payload={'path': gallery_sync.path_key(str(first))})
    db.add(failed)
    db.commit()
    failed_id = failed.id

    remaining, task = gallery_sync.queue_gallery_removal(db, user.id, str(first))

    assert task.id == failed_id
    assert task.status == TaskStatus.PENDING
    assert task.error is None
    assert task.attempt_count == 0
    assert task.next_retry_at is None
    assert remaining == [str(other)]
    assert _stored_roots(db, user.id) == [str(other)]
    assert len(_removal_tasks(db, user.id)) == 1
