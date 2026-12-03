"""Nightly watch 2026-12-03 (slot 2) - app/crud/scene.py 多边形重算与归属过滤盲区。

覆盖 point_in_polygon 的边界判定、update_scene_photos 按多边形重算且只改写本人照片、
update_scene 修改多边形后重新归属、以及 delete_scene 的系统场景与越权保护。
"""
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.db.models  # noqa: F401  (在 Base.metadata 上注册所有表)
from app.db.base import Base
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene
from app.db.models.user import User
from app.crud import scene as scene_crud
from app.schemas.scene import SceneCreate, SceneUpdate


@pytest.fixture()
def scene_session(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'scene.sqlite').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _user(session, name):
    user = User(username=name, email=f"{name}@example.com", hashed_password="x")
    session.add(user)
    session.commit()
    return user


def _photo(session, user, filename, lat, lng):
    photo = Photo(owner_id=user.id, filename=filename, file_type=FileType.image,
                  upload_time=datetime.utcnow(), size=10, md5=filename)
    photo.file_path = f"/library/{filename}"
    session.add(photo)
    session.commit()
    metadata = PhotoMetadata(photo_id=photo.id, latitude=lat, longitude=lng)
    session.add(metadata)
    session.commit()
    return photo, metadata


def _metadata(session, photo_id):
    return session.query(PhotoMetadata).filter(PhotoMetadata.photo_id == photo_id).first()


# polygon 以 [[lat, lng], ...] 存储，内部换算为 [lng, lat]
SQUARE = [[0.0, 0.0], [0.0, 10.0], [10.0, 10.0], [10.0, 0.0]]


def test_point_in_polygon_detects_inside_and_outside_points():
    poly = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]
    # 多边形内部的点
    assert scene_crud.point_in_polygon(5.0, 5.0, poly) is True
    assert scene_crud.point_in_polygon(1.0, 9.0, poly) is True
    # 明确在多边形外的点
    assert scene_crud.point_in_polygon(11.0, 5.0, poly) is False
    assert scene_crud.point_in_polygon(5.0, 11.0, poly) is False
    assert scene_crud.point_in_polygon(-1.0, 5.0, poly) is False
    assert scene_crud.point_in_polygon(5.0, -1.0, poly) is False


def test_update_scene_photos_only_assigns_the_owners_photos_inside_the_polygon(scene_session):
    owner = _user(scene_session, "scene-owner")
    other = _user(scene_session, "scene-other")
    inside, inside_meta = _photo(scene_session, owner, "inside.jpg", 5.0, 5.0)
    outside, outside_meta = _photo(scene_session, owner, "outside.jpg", 5.0, 20.0)
    foreign, foreign_meta = _photo(scene_session, other, "foreign.jpg", 5.0, 5.0)

    scene = scene_crud.create_scene(
        scene_session,
        SceneCreate(name="夜游", polygon=SQUARE),
        owner_id=owner.id,
    )

    assert scene.id is not None
    assert _metadata(scene_session, inside.id).scene_id == scene.id
    # 多边形外的照片与他人照片都不应被归属
    assert _metadata(scene_session, outside.id).scene_id is None
    assert _metadata(scene_session, foreign.id).scene_id is None
    assert foreign_meta.scene_id is None
    assert inside_meta.scene_id == scene.id
    assert outside_meta.scene_id is None


def test_update_scene_rejects_foreign_owner_and_reassigns_after_polygon_change(scene_session):
    owner = _user(scene_session, "scene-owner")
    other = _user(scene_session, "scene-other")
    first, _ = _photo(scene_session, owner, "first.jpg", 5.0, 5.0)
    second, _ = _photo(scene_session, owner, "second.jpg", 15.0, 15.0)

    scene = scene_crud.create_scene(
        scene_session,
        SceneCreate(name="夜游", polygon=SQUARE),
        owner_id=owner.id,
    )
    assert _metadata(scene_session, first.id).scene_id == scene.id
    assert _metadata(scene_session, second.id).scene_id is None

    # 他人无法修改本人的私有场景
    with pytest.raises(ValueError):
        scene_crud.update_scene(
            scene_session,
            scene.id,
            SceneUpdate(name="夜游", polygon=SQUARE),
            owner_id=other.id,
        )

    # 多边形扩大后重新归属，原有照片仍留在场景内
    widened = [[0.0, 0.0], [0.0, 20.0], [20.0, 20.0], [20.0, 0.0]]
    updated = scene_crud.update_scene(
        scene_session,
        scene.id,
        SceneUpdate(name="夜游", polygon=widened),
        owner_id=owner.id,
    )
    assert updated is not None
    assert _metadata(scene_session, second.id).scene_id == scene.id
    assert _metadata(scene_session, first.id).scene_id == scene.id


def test_delete_scene_clears_photo_links_but_refuses_system_scenes(scene_session):
    owner = _user(scene_session, "scene-owner")
    other = _user(scene_session, "scene-other")
    photo, _ = _photo(scene_session, owner, "linked.jpg", 5.0, 5.0)

    scene = scene_crud.create_scene(
        scene_session,
        SceneCreate(name="夜游", polygon=SQUARE),
        owner_id=owner.id,
    )
    assert _metadata(scene_session, photo.id).scene_id == scene.id

    # 系统默认场景不允许删除
    system_scene = Scene(name="系统场景", is_custom=False, owner_id=owner.id)
    scene_session.add(system_scene)
    scene_session.commit()
    with pytest.raises(ValueError):
        scene_crud.delete_scene(scene_session, system_scene.id, owner_id=owner.id)

    # 他人不能删除本人场景
    with pytest.raises(ValueError):
        scene_crud.delete_scene(scene_session, scene.id, owner_id=other.id)

    # 本人删除后照片的场景归属被清空
    scene_crud.delete_scene(scene_session, scene.id, owner_id=owner.id)
    assert _metadata(scene_session, photo.id).scene_id is None




