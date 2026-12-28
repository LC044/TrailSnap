"""私密空间的元数据与实况视频读取（2026-12-28）。

``app/api/privacy.py`` 的 ``private_metadata`` 与 ``private_live_video`` 都先过
``_vault_photo`` 过滤，随后分别读取 ``photo_metadata`` 行与实况视频伴随文件。
这两条路径此前没有任何单测：元数据一旦跨用户泄露或实况视频被错误放行，
就会直接暴露私密空间内容，因此本轮覆盖默认元数据、已有元数据行、
非实况照片拒绝、伴随视频优先与缩略图兜底分支。
"""

from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import privacy
from app.db.models import PhotoMetadata as PhotoMetadataRow
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User


pytestmark = [pytest.mark.smoke]


def _user(db, name="privacy-metadata-owner"):
    user = User(id=uuid4(), username=name, hashed_password="account-hash")
    db.add(user)
    db.commit()
    return user


def _vault(db, owner):
    vault = PrivacyVault(owner_id=owner.id, password_hash=None)
    db.add(vault)
    db.commit()
    return vault


def _photo(db, owner, vault, path, *, filename=None, file_type=FileType.image, photo_time=None):
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        vault_id=vault.id if vault is not None else None,
        filename=filename,
        file_type=file_type,
        photo_time=photo_time,
    )
    photo.file_path = str(path)
    db.add(photo)
    db.commit()
    return photo


def test_private_metadata_falls_back_to_empty_metadata_with_photo_fields(face_sqlite_session, tmp_path):
    """没有元数据行时返回默认对象，并补上照片自身的拍摄时间与路径。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)
    taken = datetime(2026, 12, 28, 10, 30, 0)
    photo = _photo(db, owner, vault, tmp_path / "plain.jpg", filename="plain.jpg", photo_time=taken)

    response = privacy.private_metadata(photo.id, db=db, vault=vault)
    assert response.code == 0
    metadata = response.data
    assert metadata.photo_id == photo.id
    assert metadata.make is None
    assert metadata.city is None
    assert metadata.photo_time == taken
    assert metadata.file_path.endswith("plain.jpg")


def test_private_metadata_reads_existing_row_but_photo_fields_win(face_sqlite_session, tmp_path):
    """已有元数据行时读出相机/地点字段，但拍摄时间与路径仍以照片为准。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)
    taken = datetime(2026, 12, 27, 8, 0, 0)
    photo = _photo(db, owner, vault, tmp_path / "shot.jpg", filename="shot.jpg", photo_time=taken)

    db.add(
        PhotoMetadataRow(
            photo_id=photo.id,
            make="Canon",
            model="EOS R5",
            city="Hangzhou",
            province="Zhejiang",
            country="China",
        )
    )
    db.commit()

    metadata = privacy.private_metadata(photo.id, db=db, vault=vault).data
    assert metadata.make == "Canon"
    assert metadata.model == "EOS R5"
    assert metadata.city == "Hangzhou"
    assert metadata.province == "Zhejiang"
    # 拍摄时间与文件路径不属于元数据行，必须来自照片本身。
    assert metadata.photo_time == taken
    assert metadata.file_path.endswith("shot.jpg")


def test_private_live_video_rejects_non_live_photo(face_sqlite_session, tmp_path):
    """普通照片即使位于私密空间也没有实况视频。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)
    photo = _photo(db, owner, vault, tmp_path / "plain.jpg", filename="plain.jpg")

    with pytest.raises(HTTPException) as error:
        privacy.private_live_video(photo.id, db=db, vault=vault)
    assert error.value.status_code == 404
    assert error.value.detail == "实况视频不存在"


def test_private_live_video_prefers_companion_file_and_maps_media_type(face_sqlite_session, tmp_path):
    """优先返回同目录伴随视频，并按扩展名给出媒体类型与私有缓存头。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)

    mp4 = tmp_path / "live.mp4"
    mp4.write_bytes(b"fake-mp4")
    photo = _photo(
        db, owner, vault, tmp_path / "live.jpg", filename="live.jpg", file_type=FileType.live_photo
    )
    response = privacy.private_live_video(photo.id, db=db, vault=vault)
    assert response.media_type == "video/mp4"
    assert response.headers.get("cache-control") == "private, no-store"

    mov = tmp_path / "moving.mov"
    mov.write_bytes(b"fake-mov")
    moving = _photo(
        db, owner, vault, tmp_path / "moving.jpg", filename="moving.jpg", file_type=FileType.live_photo
    )
    assert privacy.private_live_video(moving.id, db=db, vault=vault).media_type == "video/quicktime"


def test_private_live_video_falls_back_to_thumbnail_sibling(face_sqlite_session, tmp_path, monkeypatch):
    """没有伴随视频时回退到缩略图同名的 .mp4；文件缺失返回 404。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)
    photo = _photo(
        db, owner, vault, tmp_path / "solo.jpg", filename="solo.jpg", file_type=FileType.live_photo
    )

    thumbnail = tmp_path / "solo_medium.webp"
    thumbnail.write_bytes(b"fake-webp")
    fallback = tmp_path / "solo_medium.mp4"
    fallback.write_bytes(b"fake-fallback")
    monkeypatch.setattr("app.api.media._get_thumbnail_path", lambda *args, **kwargs: str(thumbnail))
    response = privacy.private_live_video(photo.id, db=db, vault=vault)
    assert response.media_type == "video/mp4"
    assert response.headers.get("cache-control") == "private, no-store"

    monkeypatch.setattr(
        "app.api.media._get_thumbnail_path",
        lambda *args, **kwargs: str(tmp_path / "absent_medium.webp"),
    )
    with pytest.raises(HTTPException) as error:
        privacy.private_live_video(photo.id, db=db, vault=vault)
    assert error.value.status_code == 404
    assert error.value.detail == "实况视频不存在"
