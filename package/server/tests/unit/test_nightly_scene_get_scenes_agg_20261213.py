"""Nightly watch 2026-12-13 · app/crud/scene.py「场景列表」预聚合改写后的盲区。

REQ-309 (#597) 把 ``get_scenes`` 从「Scene LEFT JOIN PhotoMetadata LEFT JOIN Photo
分组统计」改写成「先按 scene_id 预聚合计数，再 join/outer join 回 Scene」，
并把封面查询收窄到「计数 > 0 的场景」。这次改写引入了几条此前没有断言的分支：

- 没有照片的场景：无日期过滤时走 outer join，仍然出现在列表里，photo_count=0
  且 cover 为 None（封面查询不会命中空场景）；
- 带日期区间过滤时改走 inner join，区间内没有照片的场景会被整体排除；
- ``owner_id=None``（公共场景视角）时计数与封面都不再按 owner 过滤，
  统计的是挂在该场景上的全部用户的照片。

使用独立 SQLite，不触碰用户数据。
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401  注册全部 ORM 模型
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene
from app.db.models.user import User
from app.crud import scene as scene_crud

pytestmark = [pytest.mark.smoke]


@pytest.fixture
def scene_db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'scene-agg.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
    engine.dispose()


@pytest.fixture
def users(scene_db):
    owner = User(id=uuid4(), username="scene-agg-owner", hashed_password="unused", settings={})
    other = User(id=uuid4(), username="scene-agg-other", hashed_password="unused", settings={})
    scene_db.add_all([owner, other])
    scene_db.commit()
    return owner, other


def add_scene(db, name, owner_id=None):
    scene = Scene(id=uuid4(), name=name, owner_id=owner_id)
    db.add(scene)
    db.flush()
    return scene


def add_photo(db, owner_id, scene, *, when, name="p.jpg"):
    photo = Photo(id=uuid4(), owner_id=owner_id, filename=name, file_path=f"/tmp/{name}",
                  file_type=FileType.image, size=1, is_deleted=False, photo_time=when)
    db.add(photo)
    db.flush()
    db.add(PhotoMetadata(photo_id=photo.id, scene_id=scene.id))
    db.commit()
    return photo


def test_get_scenes_keeps_scenes_without_photos_and_reports_zero_count(scene_db, users):
    owner, _ = users
    add_scene(scene_db, "空场景", owner.id)
    with_photo = add_scene(scene_db, "有照片", owner.id)
    add_photo(scene_db, owner.id, with_photo, when=datetime(2024, 5, 1, 9, 0))

    scenes = scene_crud.get_scenes(scene_db, owner_id=owner.id)

    by_name = {scene.name: scene for scene in scenes}
    assert set(by_name) == {"空场景", "有照片"}
    assert by_name["空场景"].photo_count == 0
    assert by_name["空场景"].cover is None
    assert by_name["有照片"].photo_count == 1
    assert by_name["有照片"].cover is not None


def test_get_scenes_drops_scenes_without_photos_inside_the_date_range(scene_db, users):
    owner, _ = users
    outside = add_scene(scene_db, "区间外", owner.id)
    inside = add_scene(scene_db, "区间内", owner.id)
    add_photo(scene_db, owner.id, outside, when=datetime(2023, 12, 20, 9, 0), name="outside.jpg")
    add_photo(scene_db, owner.id, inside, when=datetime(2024, 1, 10, 9, 0), name="inside.jpg")

    scenes = scene_crud.get_scenes(scene_db, owner_id=owner.id,
                                   start_date="2024-01-01", end_date="2024-01-31")

    assert [scene.name for scene in scenes] == ["区间内"]
    assert scenes[0].photo_count == 1
    assert scenes[0].cover.filename == "inside.jpg"


def test_get_scenes_without_owner_counts_every_owners_photo_of_a_public_scene(scene_db, users):
    owner, other = users
    public = add_scene(scene_db, "公共场景", None)
    add_photo(scene_db, owner.id, public, when=datetime(2024, 3, 1, 9, 0), name="older.jpg")
    newest = add_photo(scene_db, other.id, public, when=datetime(2024, 7, 1, 9, 0), name="newest.jpg")

    scenes = scene_crud.get_scenes(scene_db)

    assert len(scenes) == 1
    assert scenes[0].name == "公共场景"
    assert scenes[0].photo_count == 2
    assert scenes[0].cover.id == newest.id
