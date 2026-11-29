"""Nightly watch 2026-11-30 · app/service/cleanup_scan.py 的「目录范围」盲区。

清理扫描在目录范围（``source="folders"``）下有一个此前没有被独立断言过的分支：

- 受理时先校验目录归属，越权目录当场拒绝；
- 快照阶段按目录过滤照片：``include_children=True`` 递归子目录，
  ``include_children=False`` 只认目录本身（``canonical(dirname(path)) == root``）；
- 可续扫模式（duplicate / similar）在受理摘要里写入 ``cleanup_request_key``，
  quality 模式不写（quality 不能断点续扫）。

本文件补齐这几条断言，只读断言，不改业务代码。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401  注册全部 ORM 模型
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.toolbox import CleanupScope, ToolboxPlan
from app.db.models.user import User
from app.schemas.toolbox import MediaScope, PlanRequest, ToolConfig
from app.service import cleanup_scan

pytestmark = [pytest.mark.smoke, pytest.mark.module_toolbox]


@pytest.fixture
def scan_db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'cleanup-folder-scope.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
    engine.dispose()


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / 'library'
    (folder / 'sub').mkdir(parents=True)
    outside = tmp_path / 'outside'
    outside.mkdir()
    return folder, outside


@pytest.fixture
def owner(scan_db, root):
    folder, _ = root
    user = User(id=uuid4(), username="cleanup-folder-nightly", hashed_password="unused",
                settings={"storage": {"external_directories": [str(folder)]}})
    scan_db.add(user)
    scan_db.commit()
    return user


def add_photo(db, owner, path):
    photo = Photo(id=uuid4(), owner_id=owner.id, filename=path.name, file_path=str(path),
                  file_type=FileType.image, size=3, photo_time=datetime(2024, 1, 1))
    db.add(photo)
    db.commit()
    return photo


def folder_request(folder, *, include_children=True, cleanup_mode="duplicate", compare_all=False):
    scope = MediaScope(source="folders", folders=[str(folder)], include_children=include_children,
                       media_type="image")
    config = ToolConfig(kind="cleanup", cleanup_mode=cleanup_mode, compare_all=compare_all)
    return PlanRequest(scope=scope, config=config)


def make_plan(db, owner, request):
    plan = ToolboxPlan(id=uuid4(), owner_id=owner.id, kind="cleanup", status="scan_queued", version=1,
                       request={}, summary={"total": 0, "processed": 0, "phase": "snapshot"},
                       expires_at=datetime.utcnow() + timedelta(days=1))
    db.add(plan)
    db.commit()
    return plan


def test_enqueue_scan_rejects_a_folder_outside_the_owned_roots(scan_db, owner, root):
    _, outside = root

    with pytest.raises(ValueError) as error:
        cleanup_scan.enqueue_scan(scan_db, owner, folder_request(outside))

    assert "不属于当前用户" in str(error.value)
    assert scan_db.query(ToolboxPlan).count() == 0


def test_snapshot_keeps_only_the_photos_inside_the_selected_folder(scan_db, owner, root):
    folder, outside = root
    inside = add_photo(scan_db, owner, folder / 'a.jpg')
    nested = add_photo(scan_db, owner, folder / 'sub' / 'b.jpg')
    stray = add_photo(scan_db, owner, outside / 'c.jpg')
    plan = make_plan(scan_db, owner, folder_request(folder, include_children=False))

    cleanup_scan.snapshot(scan_db, plan, owner, folder_request(folder, include_children=False))

    rows = {row.photo_id: row.in_scope for row in
            scan_db.query(CleanupScope).filter_by(plan_id=plan.id).all()}
    assert rows == {inside.id: True}
    assert nested.id not in rows
    assert stray.id not in rows
    assert plan.summary["total"] == 1


def test_snapshot_includes_child_folders_when_children_are_requested(scan_db, owner, root):
    folder, outside = root
    inside = add_photo(scan_db, owner, folder / 'a.jpg')
    nested = add_photo(scan_db, owner, folder / 'sub' / 'b.jpg')
    stray = add_photo(scan_db, owner, outside / 'c.jpg')
    plan = make_plan(scan_db, owner, folder_request(folder, include_children=True))

    cleanup_scan.snapshot(scan_db, plan, owner, folder_request(folder, include_children=True))

    rows = {row.photo_id: row.in_scope for row in
            scan_db.query(CleanupScope).filter_by(plan_id=plan.id).all()}
    assert rows == {inside.id: True, nested.id: True}
    assert stray.id not in rows
    assert plan.summary["total"] == 2


@pytest.mark.parametrize("cleanup_mode", ["duplicate", "similar"])
def test_enqueue_scan_records_a_resume_key_for_resumable_modes(scan_db, owner, root, cleanup_mode):
    folder, _ = root
    add_photo(scan_db, owner, folder / 'a.jpg')

    plan = cleanup_scan.enqueue_scan(scan_db, owner, folder_request(folder, cleanup_mode=cleanup_mode))

    assert plan.summary["cleanup_request_key"]
    assert plan.summary["phase"] == "snapshot"


def test_enqueue_scan_omits_the_resume_key_for_the_quality_mode(scan_db, owner, root):
    folder, _ = root
    add_photo(scan_db, owner, folder / 'a.jpg')

    plan = cleanup_scan.enqueue_scan(scan_db, owner, folder_request(folder, cleanup_mode="quality"))

    assert "cleanup_request_key" not in plan.summary
