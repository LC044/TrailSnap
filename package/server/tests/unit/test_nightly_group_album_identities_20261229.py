"""Unit tests for ``crud.face.group_album_identities`` (年度相册报告人物成员口径).

回归背景：#651 把「合影组合相册」与「年度报告人物章节」共用的人物成员集合
抽成 ``group_album_identities``。它是两条业务线共用的口径源头，一旦阈值、
隐藏/软删过滤或 owner 范围失准，页面会静默少人或串人，因此用真实 SQLite
会话锁定以下行为：

* 只有达到 ``min_photos`` 阈值的可展示人物才进入成员集合，并按 id 映射名字；
* 隐藏人物、软删人物被排除；
* 软删人脸、软删/隐藏/保险库照片不计入活跃照片数（阈值随之收紧）；
* 传入 ``owner_id`` 时只返回该 owner 的人物。
"""

from uuid import uuid4

import pytest

from app.crud import face as crud_face
from app.db.models.face import Face, FaceIdentity
from app.db.models.photo import FileType, Photo
from app.db.models.user import User

pytestmark = [pytest.mark.smoke, pytest.mark.module_face]


def _make_user(session, name):
    user = User(username=name, email=f"{name}@example.com", hashed_password="unused")
    session.add(user)
    session.flush()
    return user


def _add_photo(session, user, name, *, deleted=False, hidden=False, vaulted=False):
    photo = Photo(
        filename=f"{name}.jpg",
        file_path=f"/{name}.jpg",
        file_type=FileType.image,
        size=1024,
        owner_id=user.id,
        is_deleted=deleted,
        is_hidden=hidden,
        vault_id=uuid4() if vaulted else None,
    )
    session.add(photo)
    session.flush()
    return photo


def _add_identity(session, user, name, *, hidden=False, deleted=False):
    identity = FaceIdentity(
        identity_name=name,
        owner_id=user.id,
        is_hidden=hidden,
        is_deleted=deleted,
    )
    session.add(identity)
    session.flush()
    return identity


def _link_face(session, photo, identity, *, deleted=False):
    face = Face(
        photo_id=photo.id,
        face_identity_id=identity.id,
        is_deleted=deleted,
        face_rect=[0.1, 0.1, 0.2, 0.2],
    )
    session.add(face)
    session.flush()
    return face


def test_only_identities_reaching_min_photos_are_returned(face_sqlite_session):
    """阈值以下的人物不进入成员集合；返回值是 {身份 id: 名字} 映射。"""
    session = face_sqlite_session
    owner = _make_user(session, "gai-owner")
    alice = _add_identity(session, owner, "Alice")
    bob = _add_identity(session, owner, "Bob")

    for i in range(2):
        _link_face(session, _add_photo(session, owner, f"alice-{i}"), alice)
    for i in range(3):
        _link_face(session, _add_photo(session, owner, f"bob-{i}"), bob)
    session.commit()

    members = crud_face.group_album_identities(session, 2, owner.id)
    assert set(members) == {alice.id, bob.id}
    assert members[alice.id] == "Alice"
    assert members[bob.id] == "Bob"

    # 阈值提高到 3 张时，只有 Bob 仍可展示。
    members = crud_face.group_album_identities(session, 3, owner.id)
    assert set(members) == {bob.id}

    # 传入 owner_id 时只返回该 owner 的人物；不传则不按 owner 收窄。
    stranger = _make_user(session, "gai-owner-stranger")
    theirs = _add_identity(session, stranger, "Theirs")
    for i in range(3):
        _link_face(session, _add_photo(session, stranger, f"theirs-{i}"), theirs)
    session.commit()

    scoped = crud_face.group_album_identities(session, 1, owner.id)
    assert set(scoped) == {alice.id, bob.id}

    unscoped = crud_face.group_album_identities(session, 1, None)
    assert {alice.id, bob.id, theirs.id} <= set(unscoped)


def test_hidden_and_soft_deleted_identities_are_excluded(face_sqlite_session):
    """隐藏人物与软删人物即使照片数达标也不进入成员集合。"""
    session = face_sqlite_session
    owner = _make_user(session, "gai-hidden")
    visible = _add_identity(session, owner, "Visible")
    hidden = _add_identity(session, owner, "Hidden", hidden=True)
    deleted = _add_identity(session, owner, "Deleted", deleted=True)

    for identity in (visible, hidden, deleted):
        for i in range(3):
            _link_face(session, _add_photo(session, owner, f"{identity.identity_name}-{i}"), identity)
    session.commit()

    members = crud_face.group_album_identities(session, 1, owner.id)
    assert set(members) == {visible.id}


def test_only_active_faces_and_visible_photos_count_towards_threshold(face_sqlite_session):
    """软删人脸、软删/隐藏/保险库照片不计入活跃照片数，阈值随之收紧。"""
    session = face_sqlite_session
    owner = _make_user(session, "gai-active")
    identity = _add_identity(session, owner, "Active")

    kept = _add_photo(session, owner, "kept")
    _link_face(session, kept, identity)

    trashed = _add_photo(session, owner, "trashed", deleted=True)
    _link_face(session, trashed, identity)

    hidden_photo = _add_photo(session, owner, "hidden-photo", hidden=True)
    _link_face(session, hidden_photo, identity)

    vaulted = _add_photo(session, owner, "vaulted", vaulted=True)
    _link_face(session, vaulted, identity)

    soft_deleted_face_photo = _add_photo(session, owner, "soft-face")
    _link_face(session, soft_deleted_face_photo, identity, deleted=True)
    session.commit()

    # 只有 1 张活跃可见照片，阈值 2 时人物被淘汰。
    assert crud_face.group_album_identities(session, 2, owner.id) == {}
    assert set(crud_face.group_album_identities(session, 1, owner.id)) == {identity.id}
