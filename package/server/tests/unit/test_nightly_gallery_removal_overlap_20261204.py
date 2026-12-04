"""值守补测：图库移除队列的重叠保护、已完成任务复用与失败任务复位。

覆盖 app/service/gallery_sync.py 中长期未触达的分支：
- queue_gallery_removal 遇到"有重叠的文件夹正在移除"时拒绝新任务且不改配置；
- 目录已从配置摘除且旧任务已完成时，重复移除沿用同一个任务；
- 失败任务被重新武装（清空 error / 重试计数 / 下次重试时间），不新建第二个任务。

注意：config_manager 是全局单例，测试套件里存在直接改写其方法的遗留用例
（未走 monkeypatch，会污染同进程内的后续用例）。这里显式恢复真实实现，
保证本文件测到的是 gallery_sync 的真实落库行为。
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.core.config_manager import ConfigManager, config_manager
from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.user import User
from app.service import gallery_sync

pytestmark = [pytest.mark.smoke, pytest.mark.module_photo]


@pytest.fixture
def galleries(face_sqlite_session, tmp_path, monkeypatch):
    """用户挂载 first / other 两个图库目录，detached 是未挂载的独立目录。"""
    db = face_sqlite_session
    db.connection().exec_driver_sql('PRAGMA foreign_keys=ON')
    first = tmp_path / 'first'
    first.mkdir()
    other = tmp_path / 'other'
    other.mkdir()
    detached = tmp_path / 'detached'
    detached.mkdir()
    user = User(id=uuid4(), username=str(uuid4()), settings={
        'storage': {'external_directories': [str(first), str(other)],
                    'photo_storage_path': str(tmp_path / 'managed')},
        'filter': {'enable': False},
    })
    db.add(user)
    db.commit()
    monkeypatch.setattr('app.service.user_storage.write_user_config', lambda *args: None)
    # 恢复真实实现：单例方法可能被同进程的其他用例直接改写过。
    monkeypatch.setattr(config_manager, 'update_user_config',
                        ConfigManager.update_user_config.__get__(config_manager))
    config_manager._user_cache.clear()
    yield db, user, first, other, detached
    config_manager._user_cache.clear()


@pytest.fixture
def config_writes(monkeypatch):
    """记录每次 config_manager.update_user_config 的入参（不改变其行为）。"""
    calls = []
    original = config_manager.update_user_config

    def spy(user_id, settings, db):
        calls.append(settings)
        return original(user_id, settings, db)

    monkeypatch.setattr(config_manager, 'update_user_config', spy)
    return calls


def _removal_tasks(db):
    return db.query(Task).filter(Task.type == TaskType.REMOVE_GALLERY).all()


def _stored_roots(db, user_id):
    stored = db.query(User).filter(User.id == user_id).populate_existing().one()
    return gallery_sync.external_roots(stored)


def test_overlapping_active_removal_is_refused(galleries, config_writes):
    """目录正在移除时，重叠的子目录不能再排队移除，也不该改动配置。"""
    db, user, first, other, detached = galleries
    running = Task(type=TaskType.REMOVE_GALLERY, owner_id=user.id, status=TaskStatus.PENDING,
                   payload={'path': gallery_sync.path_key(str(detached))})
    db.add(running)
    db.commit()

    with pytest.raises(ValueError, match='有重叠的文件夹正在移除'):
        gallery_sync.queue_gallery_removal(db, user.id, str(detached / '2026'))
    db.rollback()

    assert config_writes == []
    assert _stored_roots(db, user.id) == [str(first), str(other)]
    assert len(_removal_tasks(db)) == 1


def test_completed_removal_is_reused_once_the_directory_is_detached(galleries, config_writes):
    """目录已从配置摘除且旧任务已完成时，重复移除沿用同一个任务。"""
    db, user, first, other, detached = galleries
    settings = dict(user.settings or {})
    settings['storage'] = dict(settings.get('storage') or {}, external_directories=[str(other)])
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
    assert config_writes == []
    assert _stored_roots(db, user.id) == [str(other)]
    assert len(_removal_tasks(db)) == 1


def test_failed_removal_is_rearmed_instead_of_duplicated(galleries, config_writes):
    """失败任务被重新置为待处理并清空重试状态，不新建第二个任务。"""
    db, user, first, other, detached = galleries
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
    assert len(config_writes) == 1
    assert config_writes[0]['storage']['external_directories'] == [str(other)]
    assert _stored_roots(db, user.id) == [str(other)]
    assert len(_removal_tasks(db)) == 1