"""Owner-only access to the private gallery."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path, PurePosixPath
from secrets import token_urlsafe
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, case, delete, func, literal, literal_column, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, aliased

from app.api.deps import get_current_user, reusable_oauth2
from app.core.security import get_password_hash, verify_password
from app.db.models.album import Album, AlbumPhoto
from app.db.models.face import Face, FaceIdentity
from app.db.models import PhotoMetadata as PhotoMetadataRow
from app.db.models.photo import FileType, Photo
from app.db.models.privacy_vault import PrivacyVault, VaultUnlock
from app.db.models.user import User
from app.dependencies import BaseResponse, get_db
from app.schemas.metadata import PhotoMetadata

router = APIRouter()
UNLOCK_TTL = timedelta(minutes=15)


class Password(BaseModel):
    password: str = Field(min_length=6, max_length=72)

    @field_validator("password")
    @classmethod
    def limit_bcrypt_input(cls, value: str):
        if len(value.encode("utf-8")) > 72:
            raise ValueError("口令不能超过 72 字节")
        return value


class VaultSetup(BaseModel):
    password: str | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str | None):
        if value is not None:
            Password(password=value)
        return value


class PasswordChange(VaultSetup):
    new_password: Password | None


class PasswordRecovery(BaseModel):
    account_password: str = Field(min_length=1, max_length=72)
    new_password: Password

    @field_validator("account_password")
    @classmethod
    def validate_account_password(cls, value: str):
        return Password.limit_bcrypt_input(value)


class VaultStatus(BaseModel):
    exists: bool
    password_required: bool


class PrivateAlbumCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class PhotoSelection(BaseModel):
    photo_ids: list[UUID] = Field(min_length=1, max_length=500)


class VaultPhoto(BaseModel):
    id: UUID
    filename: str | None
    photo_time: datetime | None
    file_type: FileType
    upload_time: datetime | None
    width: int | None
    height: int | None
    size: int | None
    duration: float | None


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _digest(value: str):
    return sha256(value.encode()).hexdigest()


def _login_digest(token: str):
    if token.startswith("ts_"):
        raise HTTPException(403, "此操作需要用户登录")
    return _digest(token)


def _credentials(
    user: User = Depends(get_current_user),
    token: str = Depends(reusable_oauth2),
):
    return user.id, _login_digest(token)


def _private_db(db: Session = Depends(get_db)):
    # These routes use explicit vault and owner constraints for every photo query.
    db.info["public_gallery"] = False
    return db


def _unlocked(
    db: Session = Depends(_private_db),
    credentials=Depends(_credentials),
    grant: str = Header("", alias="X-TrailSnap-Vault", max_length=128),
):
    owner_id, login = credentials
    active_grant = select(VaultUnlock.credential_digest).where(
        VaultUnlock.vault_id == PrivacyVault.id,
        VaultUnlock.credential_digest == _digest(grant),
        VaultUnlock.login_digest == login,
        VaultUnlock.auth_version == PrivacyVault.auth_version,
        VaultUnlock.expires_at > _now(),
    ).exists()
    vault = db.scalar(select(PrivacyVault).where(
        PrivacyVault.owner_id == owner_id,
        or_(PrivacyVault.password_hash.is_(None), active_grant),
    ))
    if vault is None:
        raise HTTPException(423, "请解锁私密空间")
    return vault


@router.get("/status", response_model=BaseResponse[VaultStatus])
def vault_status(db: Session = Depends(get_db), credentials=Depends(_credentials)):
    owner_id, _ = credentials
    row = db.execute(select(PrivacyVault.password_hash.is_not(None)).where(
        PrivacyVault.owner_id == owner_id,
    )).one_or_none()
    return BaseResponse.success(VaultStatus(exists=row is not None, password_required=bool(row and row[0])))


def _create_vault(db: Session, owner_id: UUID, password_hash: str | None = None):
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    return db.scalar(insert(PrivacyVault).values(owner_id=owner_id, password_hash=password_hash)
                     .on_conflict_do_nothing(index_elements=[PrivacyVault.owner_id]).returning(PrivacyVault.id))


@router.post("/setup", response_model=BaseResponse[bool])
def setup_vault(payload: VaultSetup, db: Session = Depends(get_db), credentials=Depends(_credentials)):
    owner_id, _ = credentials
    password_hash = get_password_hash(payload.password) if payload.password is not None else None
    created = _create_vault(db, owner_id, password_hash)
    db.commit()
    if created is None and password_hash is not None:
        return BaseResponse.fail(409, "私密空间已创建")
    return BaseResponse.success(True)


def _verify(db: Session, owner_id: UUID, password: str | None, *, account_recovery: bool = False):
    now = _now()
    # Serialize attempts for one vault on both databases before verifying bcrypt.
    result = db.execute(
        update(PrivacyVault).where(
            PrivacyVault.owner_id == owner_id,
            or_(PrivacyVault.retry_after.is_(None), PrivacyVault.retry_after <= now),
        ).values(failed_attempts=PrivacyVault.failed_attempts + 1)
    )
    if result.rowcount != 1:
        db.rollback()
        return None, BaseResponse.fail(429, "私密空间不可解锁，请稍后再试")
    vault = db.scalar(select(PrivacyVault).where(PrivacyVault.owner_id == owner_id))
    if account_recovery:
        password_hash = db.scalar(select(User.hashed_password).where(User.id == owner_id))
        verified = bool(password_hash and password and verify_password(password, password_hash))
    else:
        verified = password is None if vault.password_hash is None else (
            password is not None and verify_password(password, vault.password_hash)
        )
    if not verified:
        if vault.failed_attempts >= 5:
            vault.failed_attempts = 0
            vault.retry_after = now + timedelta(minutes=5)
        db.commit()
        return None, BaseResponse.fail(403, "账号密码错误" if account_recovery else "私密空间口令错误")
    vault.failed_attempts = 0
    vault.retry_after = None
    return vault, None


@router.post("/unlock", response_model=BaseResponse[str])
def unlock_vault(payload: Password, db: Session = Depends(get_db), credentials=Depends(_credentials)):
    owner_id, login = credentials
    vault, error = _verify(db, owner_id, payload.password)
    if error is not None:
        return error
    grant = token_urlsafe(32)
    db.execute(delete(VaultUnlock).where(VaultUnlock.vault_id == vault.id, VaultUnlock.expires_at <= _now()))
    db.add(VaultUnlock(
        credential_digest=_digest(grant), vault_id=vault.id, login_digest=login,
        auth_version=vault.auth_version, expires_at=_now() + UNLOCK_TTL,
    ))
    db.commit()
    return BaseResponse.success(grant)


@router.post("/lock", response_model=BaseResponse[bool])
def lock_vault(db: Session = Depends(get_db), credentials=Depends(_credentials)):
    _, login = credentials
    db.execute(delete(VaultUnlock).where(VaultUnlock.login_digest == login))
    db.commit()
    return BaseResponse.success(True)


@router.put("/password", response_model=BaseResponse[bool])
def change_password(payload: PasswordChange, db: Session = Depends(get_db), credentials=Depends(_credentials)):
    owner_id, _ = credentials
    vault, error = _verify(db, owner_id, payload.password)
    if error is not None:
        return error
    return _replace_password(db, vault, payload.new_password)


@router.post("/password/recover", response_model=BaseResponse[bool])
def recover_password(payload: PasswordRecovery, db: Session = Depends(get_db), credentials=Depends(_credentials)):
    owner_id, _ = credentials
    vault, error = _verify(db, owner_id, payload.account_password, account_recovery=True)
    if error is not None:
        return error
    return _replace_password(db, vault, payload.new_password)


def _replace_password(db: Session, vault: PrivacyVault, password: Password | None):
    vault.password_hash = get_password_hash(password.password) if password else None
    vault.auth_version += 1
    db.execute(delete(VaultUnlock).where(VaultUnlock.vault_id == vault.id))
    db.commit()
    return BaseResponse.success(True)


@router.get("/albums", response_model=BaseResponse[list[dict]])
def list_albums(db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    rows = db.execute(select(Album.id, Album.name).where(Album.vault_id == vault.id).order_by(Album.name, Album.id))
    return BaseResponse.success([dict(row._mapping) for row in rows])


@router.post("/albums", response_model=BaseResponse[UUID])
def create_album(payload: PrivateAlbumCreate, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    album = Album(name=payload.name, owner_id=vault.owner_id, vault_id=vault.id, type="user")
    db.add(album)
    db.commit()
    return BaseResponse.success(album.id)


def _album(db: Session, vault: PrivacyVault, album_id: UUID):
    album = db.scalar(select(Album).where(Album.id == album_id, Album.vault_id == vault.id).with_for_update())
    if album is None:
        raise HTTPException(404, "私密相册不存在")
    return album


@router.delete("/albums/{album_id}", response_model=BaseResponse[bool])
def delete_album(album_id: UUID, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    db.delete(_album(db, vault, album_id))
    db.commit()
    return BaseResponse.success(True)


def _legacy_hidden(vault: PrivacyVault):
    return (Photo.owner_id == vault.owner_id) & Photo.vault_id.is_(None) & (Photo.is_hidden == literal_column("true"))


def _in_space(vault: PrivacyVault):
    return or_(Photo.vault_id == vault.id, _legacy_hidden(vault))


def _companion_ids(db: Session, owner_id: UUID, selected):
    from app.service.storage import get_live_photo_vide

    stills = db.scalars(select(Photo).where(
        selected, Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.file_type == FileType.live_photo,
    ))
    paths = set()
    portable = set()
    for still in stills:
        companion = get_live_photo_vide(still.file_path)
        if not companion:
            continue
        paths.add(companion)
        paths.add(str(Path(still._file_path).with_suffix(Path(companion).suffix)))
        if still.storage_root_id and still.storage_relative_path:
            relative = PurePosixPath(still.storage_relative_path)
            portable.add((still.storage_root_id, str(relative.with_name(Path(companion).name))))
    ids = set()
    candidates = list(paths)
    for start in range(0, len(candidates), 300):
        ids.update(db.scalars(select(Photo.id).where(
            Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.file_type == FileType.video,
            Photo._file_path.in_(candidates[start:start + 300]),
        )))
    candidates = list(portable)
    for start in range(0, len(candidates), 300):
        ids.update(db.scalars(select(Photo.id).where(
            Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.file_type == FileType.video,
            tuple_(Photo.storage_root_id, Photo.storage_relative_path).in_(candidates[start:start + 300]),
        )))
    return ids


def _not_companion(vault: PrivacyVault, album_id: UUID | None, *, portable_paths: bool):
    still = aliased(Photo)

    def image_paths(video_path):
        stem = func.substr(video_path, 1, func.length(video_path) - 4)
        suffix = func.lower(func.substr(video_path, func.length(video_path) - 3, 4))
        extensions = (".jpg", ".jpeg", ".JPG", ".JPEG")
        return [case((suffix.in_((".mov", ".mp4")), stem + ext)) for ext in extensions] + [
            # HEIC/HEIF Live Photos use a MOV companion.
            case((suffix == ".mov", stem + ext))
            for ext in (".heic", ".heif", ".HEIC", ".HEIF")
        ]

    linked = select(still.id).where(
        still.owner_id == vault.owner_id, still.is_deleted.is_(False), still.file_type == FileType.live_photo,
        or_(still.vault_id == vault.id, and_(still.vault_id.is_(None), still.is_hidden.is_(True))),
    )
    if album_id is not None:
        still_membership = aliased(AlbumPhoto)
        linked = linked.join(still_membership, still_membership.photo_id == still.id).where(still_membership.album_id == album_id)
    # Keep the absolute-path probe separate so it can use the file-path index.
    absolute = linked.where(still._file_path.in_(image_paths(Photo._file_path)))
    if not portable_paths:
        return or_(Photo.file_type != FileType.video, ~absolute.exists())
    portable = linked.where(
        still.storage_root_id.is_not_distinct_from(Photo.storage_root_id),
        still.filename.in_(image_paths(Photo.filename)),
        still.storage_relative_path.in_(image_paths(Photo.storage_relative_path)),
    )
    return or_(Photo.file_type != FileType.video, and_(
        ~absolute.exists(), or_(Photo.storage_root_id.is_(None), ~portable.exists()),
    ))


def _destination_id(db: Session, owner_id: UUID):
    # Writing an existing vault's contents does not grant read access. Insert first
    # so concurrent first moves cannot create two vaults or upgrade a SQLite read lock.
    return _create_vault(db, owner_id) or db.scalar(select(PrivacyVault.id).where(PrivacyVault.owner_id == owner_id))


@router.put("/photos/move", response_model=BaseResponse[int])
def move_photos(payload: PhotoSelection, db: Session = Depends(_private_db), credentials=Depends(_credentials)):
    owner_id, _ = credentials
    ids = set(payload.photo_ids)
    vault_id = _destination_id(db, owner_id)
    companions = _companion_ids(db, owner_id, Photo.id.in_(ids)) - ids
    result = db.execute(update(Photo).where(
        Photo.id.in_(ids), Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.vault_id.is_(None),
    ).values(vault_id=vault_id, is_hidden=False))
    if result.rowcount != len(ids):
        db.rollback()
        return BaseResponse.fail(404, "照片不存在或无法移动")
    if companions:
        db.execute(update(Photo).where(
            Photo.id.in_(companions), Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.vault_id.is_(None),
        ).values(vault_id=vault_id, is_hidden=False))
    db.commit()
    return BaseResponse.success(result.rowcount)


@router.put("/people/{identity_id}/photos/move", response_model=BaseResponse[int])
def move_person_photos(identity_id: UUID, db: Session = Depends(_private_db), credentials=Depends(_credentials)):
    owner_id, _ = credentials
    vault_id = _destination_id(db, owner_id)
    identity = select(FaceIdentity.id).where(
        FaceIdentity.id == identity_id, FaceIdentity.owner_id == owner_id, FaceIdentity.is_deleted.is_(False),
    )
    if db.scalar(identity) is None:
        db.rollback()
        return BaseResponse.fail(404, "人物不存在")
    linked_photos = select(Face.photo_id).where(
        Face.face_identity_id == identity_id, Face.is_deleted == literal_column("false"),
    )
    companions = _companion_ids(db, owner_id, Photo.id.in_(linked_photos))
    result = db.execute(update(Photo).where(
        Photo.id.in_(linked_photos), Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.vault_id.is_(None),
    ).values(vault_id=vault_id, is_hidden=False))
    if companions:
        db.execute(update(Photo).where(
            Photo.id.in_(companions), Photo.owner_id == owner_id, Photo.is_deleted.is_(False), Photo.vault_id.is_(None),
        ).values(vault_id=vault_id, is_hidden=False))
    db.commit()
    return BaseResponse.success(result.rowcount)


@router.get("/photos", response_model=BaseResponse[list[VaultPhoto]])
def list_photos(
    album_id: UUID | None = None, skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked),
    before_id: UUID | None = None, before_time: datetime | None = None,
):
    columns = select(Photo.id, Photo.filename, Photo.photo_time, Photo.file_type, Photo.upload_time,
                     Photo.width, Photo.height, Photo.size, Photo.duration).where(
        Photo.is_deleted.is_(False),
        _not_companion(vault, album_id, portable_paths=db.get_bind().dialect.name == "sqlite"),
    )
    if album_id is not None:
        _album(db, vault, album_id)
        columns = columns.join(AlbumPhoto).where(AlbumPhoto.album_id == album_id)

    def read_page(condition, offset, size, *, mixed_dates=False):
        page = columns.where(Photo.vault_id == vault.id, condition)
        if album_id is None:
            page = page.union_all(columns.where(_legacy_hidden(vault), condition))
            time_column, id_column = literal_column("photo_time"), literal_column("id")
        else:
            time_column, id_column = Photo.photo_time, Photo.id
        newest = time_column.desc()
        page = page.order_by(newest.nulls_last() if mixed_dates else newest, id_column.desc())
        return db.execute(page.offset(offset).limit(size)).all()

    if before_id is None and skip:
        rows = read_page(True, skip, limit, mixed_dates=True)
    elif before_id is not None and before_time is None:
        rows = read_page(and_(Photo.photo_time.is_(None), Photo.id < before_id), 0, limit)
    else:
        condition = Photo.photo_time.is_not(None)
        if before_id is not None:
            boundary = tuple_(literal(before_time, Photo.photo_time.type), literal(before_id, Photo.id.type))
            condition = and_(condition, tuple_(Photo.photo_time, Photo.id) < boundary)
        rows = read_page(condition, 0, limit)
        if len(rows) < limit:
            rows.extend(read_page(Photo.photo_time.is_(None), 0, limit - len(rows)))
    return BaseResponse.success([VaultPhoto.model_validate(row, from_attributes=True) for row in rows])


@router.put("/albums/{album_id}/photos", response_model=BaseResponse[int])
def move_into_album(album_id: UUID, payload: PhotoSelection, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    album = _album(db, vault, album_id)
    ids = set(payload.photo_ids)
    changed = db.execute(update(Photo).where(
        Photo.id.in_(ids), Photo.owner_id == vault.owner_id, Photo.is_deleted.is_(False),
        or_(Photo.vault_id.is_(None), Photo.vault_id == vault.id),
    ).values(vault_id=vault.id, is_hidden=False))
    if changed.rowcount != len(ids):
        db.rollback()
        return BaseResponse.fail(404, "照片不存在或无法移动")
    companions = _companion_ids(db, vault.owner_id, Photo.id.in_(ids)) - ids
    if companions:
        db.execute(update(Photo).where(
            Photo.id.in_(companions), Photo.owner_id == vault.owner_id, Photo.is_deleted.is_(False),
            or_(Photo.vault_id.is_(None), Photo.vault_id == vault.id),
        ).values(vault_id=vault.id, is_hidden=False))
    contents = ids | companions
    existing = set(db.scalars(select(AlbumPhoto.photo_id).where(AlbumPhoto.album_id == album.id, AlbumPhoto.photo_id.in_(contents))))
    db.add_all(AlbumPhoto(album_id=album.id, photo_id=item) for item in contents - existing)
    db.commit()
    return BaseResponse.success(len(ids))


@router.delete("/albums/{album_id}/photos", response_model=BaseResponse[int])
def remove_from_album(album_id: UUID, payload: PhotoSelection, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    album = _album(db, vault, album_id)
    ids = set(payload.photo_ids)
    contents = ids | _companion_ids(db, vault.owner_id, Photo.id.in_(ids))
    changed = db.execute(delete(AlbumPhoto).where(
        AlbumPhoto.album_id == album.id, AlbumPhoto.photo_id.in_(contents),
    ))
    db.commit()
    return BaseResponse.success(changed.rowcount)


@router.put("/photos/restore", response_model=BaseResponse[int])
def restore_photos(payload: PhotoSelection, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    ids = set(payload.photo_ids)
    companions = _companion_ids(db, vault.owner_id, Photo.id.in_(ids)) - ids
    changed = db.execute(update(Photo).where(
        Photo.id.in_(ids), _in_space(vault), Photo.is_deleted.is_(False),
    ).values(vault_id=None, is_hidden=False))
    if changed.rowcount != len(ids):
        db.rollback()
        return BaseResponse.fail(404, "照片不存在或无法恢复")
    if companions:
        db.execute(update(Photo).where(
            Photo.id.in_(companions), _in_space(vault), Photo.is_deleted.is_(False),
        ).values(vault_id=None, is_hidden=False))
    private_album_ids = select(Album.id).where(Album.vault_id == vault.id)
    db.execute(delete(AlbumPhoto).where(AlbumPhoto.photo_id.in_(ids | companions), AlbumPhoto.album_id.in_(private_album_ids)))
    db.commit()
    return BaseResponse.success(len(ids))


@router.get("/photos/{photo_id}/thumbnail")
def private_thumbnail(photo_id: UUID, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    return _thumbnail(db, _vault_photo(db, photo_id, vault))


def _release_db(db: Session):
    """Return the pooled connection before a file is streamed.

    FastAPI closes a yield dependency (get_db) only after the response body has
    been sent, so a FileResponse would keep one of the 60 pool connections for the
    whole download. The main gallery thumbnail route avoids this the same way
    (short check, then release). Closing here is idempotent with get_db's close.
    """
    db.close()


def _vault_photo(db: Session, photo_id: UUID, vault: PrivacyVault):
    photo = db.scalar(select(Photo).where(
        Photo.id == photo_id, Photo.owner_id == vault.owner_id,
        _in_space(vault), Photo.is_deleted.is_(False),
    ))
    if photo is None:
        raise HTTPException(404, "照片不存在")
    return photo


def _thumbnail(db: Session, photo: Photo):
    from app.api.media import _get_thumbnail_path

    path = Path(_get_thumbnail_path(photo.owner_id, photo.id, db, "medium"))
    if not path.is_file():
        raise HTTPException(404, "缩略图不存在")
    media_type = "image/webp" if path.suffix == ".webp" else "image/jpeg"
    _release_db(db)
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, no-store"})


@router.get("/photos/{photo_id}/file")
def private_file(photo_id: UUID, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    photo = _vault_photo(db, photo_id, vault)
    path = Path(photo.file_path)
    if not path.is_file():
        raise HTTPException(404, "文件不存在")
    media_type = {
        ".webp": "image/webp", ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    }.get(path.suffix.lower())
    filename = photo.filename or path.name
    _release_db(db)
    return FileResponse(path, media_type=media_type, filename=filename,
                        headers={"Cache-Control": "private, no-store"})


@router.get("/photos/{photo_id}/metadata", response_model=BaseResponse[PhotoMetadata])
def private_metadata(photo_id: UUID, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    photo = _vault_photo(db, photo_id, vault)
    record = db.scalar(select(PhotoMetadataRow).where(PhotoMetadataRow.photo_id == photo.id))
    metadata = PhotoMetadata.model_validate(record) if record else PhotoMetadata(photo_id=photo_id)
    metadata.photo_time = photo.photo_time
    metadata.file_path = photo.file_path
    return BaseResponse.success(metadata)


@router.get("/photos/{photo_id}/live-video")
def private_live_video(photo_id: UUID, db: Session = Depends(_private_db), vault: PrivacyVault = Depends(_unlocked)):
    from app.api.media import _get_thumbnail_path
    from app.service.storage import get_live_photo_vide

    photo = _vault_photo(db, photo_id, vault)
    if photo.file_type != FileType.live_photo:
        raise HTTPException(404, "实况视频不存在")
    companion = get_live_photo_vide(photo.file_path)
    path = Path(companion) if companion else Path(_get_thumbnail_path(photo.owner_id, photo.id, db, "medium")).with_suffix(".mp4")
    if not path.is_file():
        raise HTTPException(404, "实况视频不存在")
    media_type = "video/quicktime" if Path(path).suffix.lower() == ".mov" else "video/mp4"
    _release_db(db)
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, no-store"})
