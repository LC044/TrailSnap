"""2026-12-27 nightly coverage for the superuser gallery-removal queue view.

``app/api/settings.py:get_gallery_removals`` renders the external-gallery
removal queue.  The existing coverage only walked the happy path of a freshly
queued removal (one pending task owned by the caller).  The branches left
unverified are the authorisation guard, the ``user_id`` scoping used by a
superuser to inspect another account, the "only the most recent completed job
is reported" rule, and the task-type filter that keeps unrelated background
jobs out of the removal queue.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.user import User


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


@pytest.fixture
def owners(face_sqlite_session):
    """Two accounts on a real SQLite session: a superuser and a stranger."""
    db = face_sqlite_session
    admin = User(id=uuid4(), username=str(uuid4()), settings={})
    stranger = User(id=uuid4(), username=str(uuid4()), settings={})
    db.add_all([admin, stranger])
    db.commit()
    return db, admin, stranger


def _client(db, current_user):
    from app.api import settings

    app = FastAPI()
    app.include_router(settings.router)
    app.dependency_overrides[settings.get_db] = lambda: db
    app.dependency_overrides[settings.get_current_user] = lambda: current_user
    return TestClient(app)


def _removal_task(db, owner_id, status, path, *, updated_at, processed=1, total=2):
    task = Task(
        type=TaskType.REMOVE_GALLERY.value,
        owner_id=owner_id,
        status=TaskStatus(status).value,
        payload={'path': path},
        processed_items=processed,
        total_items=total,
        updated_at=updated_at,
    )
    db.add(task)
    db.commit()
    return task


def test_removal_queue_requires_a_superuser(owners):
    db, admin, _ = owners
    admin.is_superuser = False
    db.commit()

    with _client(db, admin) as client:
        response = client.get('/directories/removals')

    assert response.status_code == 403
    assert response.json()['detail'] == 'Not authorized'


def test_removal_queue_lists_active_jobs_and_only_the_latest_completed_one(owners):
    db, admin, _ = owners
    admin.is_superuser = True
    db.commit()
    base = datetime(2026, 12, 27, 9, 0, 0)
    older = base - timedelta(days=1)
    pending = _removal_task(db, admin.id, 'pending', 'D:/photos/a', updated_at=older)
    processing = _removal_task(db, admin.id, 'processing', 'D:/photos/b', updated_at=base)
    completed_old = _removal_task(db, admin.id, 'completed', 'D:/photos/c', updated_at=older)
    completed_new = _removal_task(db, admin.id, 'completed', 'D:/photos/d', updated_at=base)

    with _client(db, admin) as client:
        jobs = client.get('/directories/removals').json()['data']

    assert [job['id'] for job in jobs] == [
        str(processing.id),
        str(pending.id),
        str(completed_new.id),
    ]
    assert completed_old.id not in [job['id'] for job in jobs]
    assert jobs[0]['status'] == 'processing'
    assert jobs[0]['path'] == 'D:/photos/b'
    assert jobs[0]['processed_items'] == 1
    assert jobs[0]['total_items'] == 2


def test_removal_queue_can_be_scoped_to_another_account(owners):
    db, admin, stranger = owners
    admin.is_superuser = True
    db.commit()
    mine = _removal_task(db, admin.id, 'pending', 'D:/photos/mine', updated_at=datetime(2026, 12, 27, 9, 0, 0))
    theirs = _removal_task(db, stranger.id, 'pending', 'D:/photos/theirs', updated_at=datetime(2026, 12, 27, 9, 0, 0))

    with _client(db, admin) as client:
        scoped = client.get(f'/directories/removals?user_id={stranger.id}').json()['data']
        unscoped = client.get('/directories/removals').json()['data']

    assert [job['id'] for job in scoped] == [str(theirs.id)]
    assert [job['id'] for job in unscoped] == [str(mine.id)]


def test_removal_queue_ignores_unrelated_background_tasks(owners):
    db, admin, _ = owners
    admin.is_superuser = True
    db.commit()
    scan = Task(
        type=TaskType.SCAN_FOLDER.value,
        owner_id=admin.id,
        status=TaskStatus.PENDING.value,
        payload={'path': 'D:/photos/scan'},
        updated_at=datetime(2026, 12, 27, 9, 0, 0),
    )
    db.add(scan)
    db.commit()

    with _client(db, admin) as client:
        jobs = client.get('/directories/removals').json()['data']

    assert jobs == []
