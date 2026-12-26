"""私密空间照片文件与缩略图的访问边界（2026-12-26）。

``app/api/privacy.py`` 的 ``private_thumbnail`` / ``private_file`` 都经过
``_vault_photo`` 过滤：只有空间所有者、且照片确实属于该空间
（``vault_id`` 或旧版 ``is_hidden`` 隐式隐藏）、且未被软删的照片才允许读取。
这些路径此前没有任何单测，一旦过滤条件被放宽就会直接暴露私密照片，
因此本轮用真实 SQLite 覆盖归属过滤、媒体类型映射与缓存头。
"""

from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import privacy
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault
from app.db.models.user import User


pytestmark = [pytest.mark.smoke]


def _user(db, name="vault-media-owner"):
    user = User(id=uuid4(), username=name, hashed_password="account-hash")
    db.add(user)
    db.commit()
    return user


def _vault(db, owner):
    vault = PrivacyVault(owner_id=owner.id, password_hash=None)
    db.add(vault)
    db.commit()
    return vault


def _photo(db, owner, vault, path, *, filename=None, hidden=False, deleted=False,
           file_type=FileType.image):
    photo = Photo(
        id=uuid4(),
        owner_id=owner.id,
        vault_id=vault.id if vault is not None else None,
        filename=filename,
        file_type=file_type,
        is_hidden=hidden,
        is_deleted=deleted,
    )
    photo.file_path = str(path)
    db.add(photo)
    db.commit()
    return photo


def test_vault_photo_lookup_is_scoped_to_owner_space_and_soft_delete(face_sqlite_session, tmp_path):
    """只有「所有者 + 属于该空间 + 未软删」的照片能被私密空间取到。"""
    db = face_sqlite_session
    owner = _user(db)
    stranger = _user(db, "vault-media-stranger")
    vault = _vault(db, owner)

    inside = _photo(db, owner, vault, tmp_path / "inside.jpg")
    assert privacy._vault_photo(db, inside.id, vault).id == inside.id

    # 别人的照片即便挂在同一个空间 id 上也不允许读取。
    foreign = _photo(db, stranger, vault, tmp_path / "foreign.jpg")
    with pytest.raises(HTTPException) as error:
        privacy._vault_photo(db, foreign.id, vault)
    assert error.value.status_code == 404

    # 旧版隐式隐藏（vault_id 为空但 is_hidden）同样属于私密空间。
    legacy = _photo(db, owner, None, tmp_path / "legacy.jpg", hidden=True)
    assert privacy._vault_photo(db, legacy.id, vault).id == legacy.id

    # 普通公开照片不在私密空间内。
    public = _photo(db, owner, None, tmp_path / "public.jpg")
    with pytest.raises(HTTPException) as error:
        privacy._vault_photo(db, public.id, vault)
    assert error.value.status_code == 404

    # 软删照片即使在空间内也不可访问。
    deleted = _photo(db, owner, vault, tmp_path / "deleted.jpg", deleted=True)
    with pytest.raises(HTTPException) as error:
        privacy._vault_photo(db, deleted.id, vault)
    assert error.value.status_code == 404


def test_private_file_maps_media_types_and_blocks_private_caching(face_sqlite_session, tmp_path):
    """原图响应给出正确媒体类型，并强制 no-store；文件缺失时 404。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)

    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"fake-video")
    photo = _photo(db, owner, vault, clip, filename="clip.mp4", file_type=FileType.video)

    response = privacy.private_file(photo.id, db=db, vault=vault)
    assert response.media_type == "video/mp4"
    assert response.headers.get("cache-control") == "private, no-store"
    assert "clip.mp4" in response.headers.get("content-disposition", "")

    moving = tmp_path / "moving.mov"
    moving.write_bytes(b"fake-mov")
    mov_photo = _photo(db, owner, vault, moving, filename="moving.mov", file_type=FileType.video)
    assert privacy.private_file(mov_photo.id, db=db, vault=vault).media_type == "video/quicktime"

    missing = _photo(db, owner, vault, tmp_path / "missing.mp4", filename="missing.mp4")
    with pytest.raises(HTTPException) as error:
        privacy.private_file(missing.id, db=db, vault=vault)
    assert error.value.status_code == 404
    assert error.value.detail == "文件不存在"


def test_private_thumbnail_prefers_webp_and_rejects_missing_files(face_sqlite_session, tmp_path, monkeypatch):
    """缩略图按扩展名给出媒体类型；缩略图缺失时返回 404。"""
    db = face_sqlite_session
    owner = _user(db)
    vault = _vault(db, owner)
    photo = _photo(db, owner, vault, tmp_path / "photo.jpg")

    webp = tmp_path / "thumb.webp"
    webp.write_bytes(b"fake-webp")
    monkeypatch.setattr("app.api.media._get_thumbnail_path", lambda *args, **kwargs: str(webp))
    response = privacy.private_thumbnail(photo.id, db=db, vault=vault)
    assert response.media_type == "image/webp"
    assert response.headers.get("cache-control") == "private, no-store"

    jpeg = tmp_path / "thumb.jpg"
    jpeg.write_bytes(b"fake-jpeg")
    monkeypatch.setattr("app.api.media._get_thumbnail_path", lambda *args, **kwargs: str(jpeg))
    assert privacy.private_thumbnail(photo.id, db=db, vault=vault).media_type == "image/jpeg"

    monkeypatch.setattr(
        "app.api.media._get_thumbnail_path",
        lambda *args, **kwargs: str(tmp_path / "missing.webp"),
    )
    with pytest.raises(HTTPException) as error:
        privacy.private_thumbnail(photo.id, db=db, vault=vault)
    assert error.value.status_code == 404
    assert error.value.detail == "缩略图不存在"
