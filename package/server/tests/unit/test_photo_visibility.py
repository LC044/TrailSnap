from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.models.face import Face, FaceIdentity
from app.db.models.photo import FileType, Photo
from app.crud.photo_visibility import visible_photo


@pytest.mark.smoke
@pytest.mark.module_photo
def test_hidden_identity_only_changes_people_filter(face_sqlite_session):
    from app.crud.face import get_identities_with_details

    db = face_sqlite_session
    owner = uuid4()
    person = FaceIdentity(owner_id=owner, identity_name="未命名", is_hidden=True)
    photo = Photo(owner_id=owner, file_path="sample.jpg", file_type=FileType.image)
    db.add_all([person, photo])
    db.flush()
    db.add(Face(photo_id=photo.id, face_identity_id=person.id))
    db.commit()

    assert db.scalar(select(Photo.id).where(Photo.id == photo.id, visible_photo())) == photo.id
    assert not get_identities_with_details(db, owner_id=owner, visibility_types=["named", "unnamed"])
    hidden = get_identities_with_details(db, owner_id=owner, visibility_types=["hidden"], min_photos=10)
    assert [(item.id, item.face_count) for item in hidden] == [(person.id, 1)]


@pytest.mark.smoke
@pytest.mark.module_photo
def test_unified_private_vault_owns_legacy_photos_and_moves_entire_people_album(face_sqlite_session):
    from fastapi import HTTPException

    from app.api import privacy
    from app.db.models.user import User

    db = face_sqlite_session
    owner = User(username="vault-owner", hashed_password="unused")
    stranger = User(username="vault-stranger", hashed_password="unused")
    db.add_all([owner, stranger])
    db.flush()
    login, other_login = (owner.id, "a"), (stranger.id, "b")
    person = FaceIdentity(owner_id=owner.id, identity_name="Person", is_hidden=True)
    legacy = Photo(owner_id=owner.id, file_path="legacy.jpg", file_type=FileType.image, is_hidden=True)
    other = Photo(owner_id=stranger.id, file_path="other.jpg", file_type=FileType.image)
    deleted = Photo(owner_id=owner.id, file_path="deleted.jpg", file_type=FileType.image, is_deleted=True)
    related = [Photo(owner_id=owner.id, file_path=f"photo-{i}.jpg", file_type=FileType.image) for i in range(501)]
    db.add_all([person, legacy, other, deleted, *related])
    db.flush()
    db.add_all(Face(photo_id=photo.id, face_identity_id=person.id) for photo in [other, deleted, *related, related[0]])
    db.commit()

    payload = privacy.PhotoSelection(photo_ids=[legacy.id, other.id])
    assert privacy.move_photos(payload, db, login).code == 404
    assert not privacy.vault_status(db, login).data.exists
    assert privacy.move_person_photos(person.id, db, other_login).code == 404
    result = privacy.move_person_photos(person.id, db, login)
    assert result.data == 501
    assert privacy.move_person_photos(person.id, db, login).data == 0
    assert not privacy.vault_status(db, login).data.password_required
    vault = privacy._unlocked(db, login, "")
    assert db.query(Photo).filter(Photo.vault_id == vault.id).count() == 501
    assert db.scalar(select(Photo.id).where(Photo.id == other.id, visible_photo())) == other.id
    assert db.get(Photo, deleted.id).vault_id is None
    assert db.get(FaceIdentity, person.id).is_hidden
    assert privacy._vault_photo(db, legacy.id, vault).id == legacy.id
    assert len(privacy.list_photos(None, 500, 50, db, vault).data) == 2
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, other_login, "")

    password = privacy.Password(password="vault-secret")
    assert privacy.change_password(privacy.PasswordChange(new_password=password), db, login).data
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, login, "")
    grant = privacy.unlock_vault(password, db, login).data
    assert privacy._vault_photo(db, legacy.id, privacy._unlocked(db, login, grant)).id == legacy.id
    wrong = privacy.PasswordChange(password="wrong-secret", new_password=None)
    assert privacy.change_password(wrong, db, login).code == 403
    assert privacy.change_password(privacy.PasswordChange(password=password.password, new_password=None), db, login).data
    vault = privacy._unlocked(db, login, "")
    assert privacy.restore_photos(privacy.PhotoSelection(photo_ids=[legacy.id]), db, vault).data == 1
    assert db.scalar(select(Photo.id).where(Photo.id == legacy.id, visible_photo())) == legacy.id


@pytest.mark.smoke
@pytest.mark.module_photo
def test_private_vault_unlock_version_and_album_lifecycle(face_sqlite_session):
    from datetime import timedelta

    from fastapi import HTTPException

    from app.api import privacy
    from app.crud.album import get_album
    from app.db.models.album import Album, AlbumPhoto
    from app.db.models.privacy_vault import VaultUnlock
    from app.db.models.user import User

    db = face_sqlite_session
    owner = User(username="private-owner", hashed_password="unused")
    other = User(username="private-other", hashed_password="unused")
    db.add_all([owner, other])
    db.flush()
    photo = Photo(owner_id=owner.id, file_type=FileType.image, file_path="private.jpg", size=1)
    other_photo = Photo(owner_id=other.id, file_type=FileType.image, file_path="other.jpg", size=1)
    public = Album(name="Public", owner_id=owner.id)
    db.add_all([photo, other_photo, public])
    db.flush()
    db.add(AlbumPhoto(album_id=public.id, photo_id=photo.id))
    db.commit()
    password = privacy.Password(password="hidden-photos")
    owner_session = owner.id, "session-a"
    other_session = owner.id, "session-b"
    assert privacy.setup_vault(password, db, owner_session).code == 0
    grant = privacy.unlock_vault(password, db, owner_session).data
    assert grant
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, other_session, grant)

    vault = privacy._unlocked(db, owner_session, grant)
    album_id = privacy.create_album(privacy.PrivateAlbumCreate(name="Trip"), db, vault).data
    assert get_album(db, album_id, owner.id) is None

    selection = privacy.PhotoSelection(photo_ids=[photo.id, other_photo.id])
    assert privacy.move_into_album(album_id, selection, db, vault).code == 404
    assert db.scalar(select(Photo.id).where(Photo.id == photo.id, visible_photo())) == photo.id

    selection = privacy.PhotoSelection(photo_ids=[photo.id])
    assert privacy.move_into_album(album_id, selection, db, vault).data == 1
    assert privacy.move_into_album(album_id, selection, db, vault).data == 1
    assert db.scalar(select(Photo.id).where(Photo.id == photo.id, visible_photo())) is None
    assert [item.id for item in privacy.list_photos(album_id, 0, 50, db, vault).data] == [photo.id]
    assert privacy.remove_from_album(album_id, selection, db, vault).data == 1
    assert not privacy.list_photos(album_id, 0, 50, db, vault).data
    assert db.scalar(select(Photo.id).where(Photo.id == photo.id, visible_photo())) is None
    assert privacy.move_into_album(album_id, selection, db, vault).data == 1
    assert privacy.delete_album(album_id, db, vault).data
    assert db.scalar(select(Photo.id).where(Photo.id == photo.id, visible_photo())) is None
    assert privacy.restore_photos(selection, db, vault).data == 1
    assert db.scalar(select(Photo.id).where(Photo.id == photo.id, visible_photo())) == photo.id
    assert db.query(AlbumPhoto).filter_by(album_id=public.id, photo_id=photo.id).count() == 1

    assert privacy.lock_vault(db, owner_session).data
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, owner_session, grant)
    grant = privacy.unlock_vault(password, db, owner_session).data
    db.get(VaultUnlock, privacy._digest(grant)).expires_at = privacy._now() - timedelta(seconds=1)
    db.commit()
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, owner_session, grant)

    grant = privacy.unlock_vault(password, db, owner_session).data
    second = privacy.unlock_vault(password, db, other_session).data
    update = privacy.PasswordChange(password=password.password, new_password=privacy.Password(password="updated-secret"))
    assert privacy.change_password(update, db, owner_session).data
    for credentials, token in [(owner_session, grant), (other_session, second)]:
        with pytest.raises(HTTPException, match="423"):
            privacy._unlocked(db, credentials, token)

@pytest.mark.smoke
def test_vault_media_rejects_old_routes_and_accepts_unlocked_range(face_sqlite_session, monkeypatch, tmp_path):
    from fastapi import FastAPI, Header
    from fastapi.testclient import TestClient
    from PIL import Image
    from sqlalchemy.orm import sessionmaker

    from app.api import media, privacy
    from app.api.deps import get_current_user
    from app.db.models.user import User
    from app.dependencies import get_db

    db = face_sqlite_session
    owner = User(username="media-owner", hashed_password="unused")
    db.add(owner)
    db.flush()
    path = tmp_path / "movie.mp4"
    path.write_bytes(b"0123456789")
    thumbnail = tmp_path / "preview.webp"
    with Image.new("RGB", (4, 4)) as image:
        image.save(thumbnail)
    photo = Photo(owner_id=owner.id, file_type=FileType.video, file_path=str(path), filename=path.name, size=10)
    live_path = tmp_path / "live.jpg"
    live_video_path = live_path.with_suffix(".mov")
    live_video_path.write_bytes(b"live-video")
    live = Photo(owner_id=owner.id, file_type=FileType.live_photo, file_path=str(live_path), filename=live_path.name)
    db.add_all([photo, live])
    db.commit()
    owner_id, photo_id, live_id = owner.id, photo.id, live.id

    def database():
        with sessionmaker(bind=db.get_bind())() as session:
            yield session

    def user(authorization: str = Header()):
        assert authorization in {"Bearer test-a", "Bearer test-b"}
        return owner

    app = FastAPI()
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = user
    app.include_router(privacy.router, prefix="/privacy")
    app.include_router(media.router, prefix="/medias")
    monkeypatch.setattr(media, "engine", db.get_bind())
    monkeypatch.setattr(media, "_get_thumbnail_path", lambda *args: str(thumbnail))
    monkeypatch.setattr("starlette.responses.guess_type", lambda path: (None, None))

    with TestClient(app) as client:
        login = {"Authorization": "Bearer test-a"}
        password = {"password": "test-password"}
        assert client.post("/privacy/setup", json=password, headers=login).json()["code"] == 0
        grant = client.post("/privacy/unlock", json=password, headers=login).json()["data"]
        unlocked = {**login, "X-TrailSnap-Vault": grant}
        album = client.post("/privacy/albums", json={"name": "Private"}, headers=unlocked).json()["data"]
        moved = client.put(f"/privacy/albums/{album}/photos", json={"photo_ids": [str(photo_id), str(live_id)]}, headers=unlocked)
        assert moved.json()["code"] == 0

        for suffix in ("file", "video", "thumbnail"):
            assert client.get(f"/medias/{photo_id}/{suffix}").status_code == 404
        assert client.get(f"/medias/{owner_id}/{photo_id}/thumbnail").status_code == 404
        preview_url = f"/privacy/photos/{photo_id}/thumbnail"
        assert client.get(preview_url, headers=login).status_code == 423
        preview = client.get(preview_url, headers=unlocked)
        assert preview.status_code == 200
        assert preview.headers["content-type"] == "image/webp"
        assert preview.headers["cache-control"] == "private, no-store"
        assert preview.content == thumbnail.read_bytes()
        resource = f"/privacy/photos/{photo_id}/file"
        assert client.get(resource, headers=login).status_code == 423
        assert client.get(resource, headers={**unlocked, "Authorization": "Bearer test-b"}).status_code == 423
        partial = client.get(resource, headers={**unlocked, "Range": "bytes=1-4"})
        assert partial.status_code == 206
        assert partial.content == b"1234"
        assert partial.headers["Cache-Control"] == "private, no-store"
        live_resource = f"/privacy/photos/{live_id}/live-video"
        metadata_resource = f"/privacy/photos/{live_id}/metadata"
        assert client.get(live_resource, headers=login).status_code == 423
        assert client.get(metadata_resource, headers=login).status_code == 423
        live_partial = client.get(live_resource, headers={**unlocked, "Range": "bytes=0-3"})
        assert live_partial.status_code == 206
        assert live_partial.content == b"live"
        assert live_partial.headers["Cache-Control"] == "private, no-store"
        assert client.get(metadata_resource, headers=unlocked).json()["data"]["photo_id"] == str(live_id)
        assert client.post("/privacy/lock", headers=login).json()["code"] == 0
        assert client.get(resource, headers=unlocked).status_code == 423

@pytest.mark.smoke
def test_restricted_photo_invalidates_memory_and_generated_caption(face_sqlite_session):
    from datetime import date, datetime

    from fastapi import HTTPException

    from app.crud import moment
    from app.db.models.memory import Memory, MemoryOrigin, MemoryPhoto, MemoryStatus
    from app.db.models.user import User
    from app.service import memory

    db = face_sqlite_session
    owner = User(username="derived-owner", hashed_password="unused")
    db.add(owner)
    db.flush()
    photo = Photo(owner_id=owner.id, file_type=FileType.image, file_path="caption.jpg", photo_time=datetime(2026, 6, 1, 12))
    stored = Memory(owner_id=owner.id, status=MemoryStatus.CANDIDATE, origin=MemoryOrigin.MANUAL, title="Derived story")
    db.add_all([photo, stored])
    db.flush()
    db.add(MemoryPhoto(memory_id=stored.id, photo_id=photo.id))
    db.commit()
    day = date(2026, 6, 1)
    moment.upsert_caption(db, owner.id, "all", None, day, "A generated caption", "ai")
    assert moment.get_caption(db, owner.id, "all", None, day)
    assert memory.list_owned(db, owner.id, MemoryStatus.CANDIDATE)[1] == 1

    photo.is_hidden = True
    db.commit()
    assert moment.get_caption(db, owner.id, "all", None, day) is None
    assert memory.list_owned(db, owner.id, MemoryStatus.CANDIDATE)[1] == 0
    with pytest.raises(HTTPException, match="404"):
        memory.get_detail(db, stored.id, owner.id)

    photo.is_hidden = False
    db.commit()
    assert moment.get_caption(db, owner.id, "all", None, day)
    assert memory.list_owned(db, owner.id, MemoryStatus.CANDIDATE)[1] == 1


@pytest.mark.smoke
@pytest.mark.module_photo
@pytest.mark.parametrize("entry", ["photo", "person"])
def test_live_photo_vault_keeps_companion_together(face_sqlite_session, tmp_path, entry):
    from pathlib import Path

    from app.api import privacy
    from app.db.models.album import AlbumPhoto
    from app.db.models.user import User

    db = face_sqlite_session
    owner = User(username="live-owner", hashed_password="unused")
    db.add(owner)
    db.flush()
    image_path = tmp_path / "capture.jpg"
    video_path = tmp_path / "capture.mov"
    video_path.write_bytes(b"movie")
    still = Photo(owner_id=owner.id, file_path=str(image_path), file_type=FileType.live_photo)
    companion = Photo(owner_id=owner.id, file_path=str(video_path), file_type=FileType.video)
    standalone = Photo(owner_id=owner.id, file_path=str(tmp_path / "other.mov"), file_type=FileType.video)
    person = FaceIdentity(owner_id=owner.id)
    db.add_all([still, companion, standalone, person])
    db.flush()
    db.add(Face(photo_id=still.id, face_identity_id=person.id))
    db.commit()
    login = (owner.id, "live-login")
    selection = privacy.PhotoSelection(photo_ids=[still.id])
    if entry == "photo":
        assert privacy.move_photos(selection, db, login).data == 1
    else:
        assert privacy.move_person_photos(person.id, db, login).data == 1
    vault = privacy._unlocked(db, login, "")
    assert db.get(Photo, companion.id).vault_id == vault.id
    assert db.get(Photo, standalone.id).vault_id is None
    assert Path(privacy.private_live_video(still.id, db, vault).path).samefile(video_path)
    assert privacy.private_metadata(still.id, db, vault).data.photo_id == still.id
    assert [row.id for row in privacy.list_photos(None, 0, 1, db, vault).data] == [still.id]
    assert not privacy.list_photos(None, 1, 1, db, vault).data
    album = privacy.create_album(privacy.PrivateAlbumCreate(name="Live"), db, vault).data
    assert privacy.move_into_album(album, selection, db, vault).data == 1
    assert db.query(AlbumPhoto).filter_by(album_id=album).count() == 2
    assert [row.id for row in privacy.list_photos(album, 0, 50, db, vault).data] == [still.id]
    privacy.remove_from_album(album, selection, db, vault)
    assert not privacy.list_photos(album, 0, 50, db, vault).data
    assert privacy.restore_photos(selection, db, vault).data == 1
    assert db.get(Photo, companion.id).vault_id is None


@pytest.mark.smoke
@pytest.mark.module_photo
def test_private_timeline_cursor_preserves_order_with_ties_and_unknown_dates(face_sqlite_session):
    from datetime import datetime

    from app.api import privacy
    from app.db.models.user import User

    db = face_sqlite_session
    owner = User(username="timeline-owner", hashed_password="unused")
    db.add(owner)
    db.flush()
    login = (owner.id, "timeline-login")
    privacy.setup_vault(privacy.VaultSetup(), db, login)
    vault = privacy._unlocked(db, login, "")
    dates = (datetime(2026, 11, 29), datetime(2026, 11, 29), datetime(2026, 11, 28), None, None, None)
    db.add_all(Photo(owner_id=owner.id, vault_id=vault.id, file_path=f"/photo-{i}.jpg",
                     file_type=FileType.image, photo_time=value) for i, value in enumerate(dates))
    db.commit()
    expected = privacy.list_photos(None, 0, 10, db, vault).data
    actual = privacy.list_photos(None, 0, 2, db, vault).data
    while len(actual) < len(expected):
        last = actual[-1]
        page = privacy.list_photos(None, 0, 2, db, vault, before_id=last.id, before_time=last.photo_time).data
        assert page
        actual.extend(page)
    assert [row.id for row in actual] == [row.id for row in expected]


@pytest.mark.smoke
@pytest.mark.module_photo
def test_private_timeline_groups_relocated_companion_by_storage_reference(face_sqlite_session, tmp_path):
    from app.api import privacy
    from app.db.models.storage_root import StorageRoot
    from app.db.models.user import User

    db = face_sqlite_session
    owner = User(username="relocated-owner", hashed_password="unused")
    db.add(owner)
    db.flush()
    root = StorageRoot(owner_id=owner.id, name="Test", kind="external", location=str(tmp_path))
    db.add(root)
    db.flush()
    login = (owner.id, "relocated-login")
    privacy.setup_vault(privacy.VaultSetup(), db, login)
    vault = privacy._unlocked(db, login, "")

    def add_media(name, stored_path, relative_path, file_type):
        photo = Photo(owner_id=owner.id, vault_id=vault.id, filename=name, file_path=stored_path, file_type=file_type)
        photo.storage_root_id = root.id
        photo.storage_relative_path = relative_path
        db.add(photo)
        return photo

    image = add_media("capture.HEIC", "/old/a/capture.HEIC", "a/capture.HEIC", FileType.live_photo)
    add_media("capture.MOV", "/new/a/capture.MOV", "a/capture.MOV", FileType.video)
    unrelated = add_media("capture.MOV", "/new/b/capture.MOV", "b/capture.MOV", FileType.video)
    db.commit()
    assert {row.id for row in privacy.list_photos(None, 0, 50, db, vault).data} == {image.id, unrelated.id}


@pytest.mark.smoke
@pytest.mark.module_photo
def test_vault_recovery_verifies_account_password_and_revokes_unlocks(face_sqlite_session):
    from fastapi import HTTPException

    from app.api import privacy
    from app.core.security import get_password_hash
    from app.db.models.user import User

    db = face_sqlite_session
    owner = User(username="recovery-owner", hashed_password=get_password_hash("account-password"))
    db.add(owner)
    db.commit()
    login = (owner.id, "original-session")
    other = (owner.id, "second-session")
    old = privacy.Password(password="forgotten-secret")
    new = privacy.Password(password="replacement-secret")
    assert privacy.setup_vault(old, db, login).data
    first_grant = privacy.unlock_vault(old, db, login).data
    second_grant = privacy.unlock_vault(old, db, other).data
    wrong = privacy.PasswordRecovery(account_password=old.password, new_password=new)
    assert privacy.recover_password(wrong, db, login).code == 403
    assert privacy._unlocked(db, login, first_grant)
    recovery = privacy.PasswordRecovery(account_password="account-password", new_password=new)
    assert privacy.recover_password(recovery, db, login).data
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, login, first_grant)
    with pytest.raises(HTTPException, match="423"):
        privacy._unlocked(db, other, second_grant)
    assert privacy.unlock_vault(old, db, login).code == 403
    assert privacy.unlock_vault(new, db, login).data
