from app.utils.image_loading import RAW_EXTENSIONS
import json
import errno
import os
import shutil
from stat import S_ISREG
import uuid
import re
import logging
import hashlib
import tempfile
from datetime import datetime
from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Header, Request, status, Form, UploadFile, File, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile
import anyio
import base64
from sqlalchemy import bindparam, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.crud.photo import save_and_create_photo
from app.crud.photo_visibility import covering_visible_photo, visible_photo
from app.crud import photo as crud_photo
from app.db.models.task import TaskType
from app.db.session import engine
from app.dependencies import get_db, BaseResponse
from app.db.models.photo import FileType, Photo
from app.service import storage, user_storage
from app.service.storage import _get_storage_root
from app.crud import album as crud_album
from app.crud import face as crud_face

from app.schemas import photo as schemas
from app.core.paths import BUNDLE_ROOT
from app.service.task_manager import TaskManager
from app.api.deps import get_current_user
from app.db.models.user import User

router = APIRouter()

_photo = Photo.__table__.c
_thumbnail_access = select(_photo.id).where(
    _photo.id == bindparam("photo_id"), _photo.owner_id == bindparam("owner_id"),
    _photo.is_deleted.is_(False), covering_visible_photo(_photo),
)


def _is_upload_file(value: object) -> bool:
    """Accept the concrete upload type produced by Starlette's multipart parser."""
    return isinstance(value, StarletteUploadFile)


def _existing_backup_photo(db: Session, user_id: UUID, backup_key: Optional[str]):
    if not backup_key:
        return None
    return db.query(Photo).filter(
        Photo.owner_id == user_id,
        Photo.backup_key == backup_key,
    ).first()


def _normalized_md5(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{32}", normalized):
        raise HTTPException(status_code=400, detail="content_md5 must be a 32-character hexadecimal MD5")
    return normalized


def _existing_content_photo(db: Session, user_id: UUID, content_md5: Optional[str]):
    if not content_md5:
        return None
    candidates = db.query(Photo).filter(
        Photo.owner_id == user_id,
        Photo.md5 == content_md5,
        Photo.is_deleted == False,
    ).all()
    return next((photo for photo in candidates if photo.file_path and os.path.isfile(photo.file_path)), None)


def _existing_content_hashes(db: Session, user_id: UUID, hashes: list[str]) -> list[str]:
    if not hashes:
        return []
    rows = db.query(Photo.md5, Photo.file_path).filter(
        Photo.owner_id == user_id,
        Photo.is_deleted == False,
        Photo.md5.in_(hashes),
    ).all()
    return list(dict.fromkeys(md5 for md5, file_path in rows if file_path and os.path.isfile(file_path)))


def _stream_md5(stream) -> str:
    digest = hashlib.md5()
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
    return digest.hexdigest()


def _live_content_state(db: Session, user_id: UUID, image_md5: str, video_md5: str):
    image = _existing_content_photo(db, user_id, image_md5)
    attached = None
    if image:
        attached = storage.get_live_photo_vide(image.file_path)
        if not attached:
            thumb = _get_thumbnail_path(user_id, image.id, db, 'medium')
            candidate = os.path.splitext(thumb)[0] + '.mp4'
            if os.path.isfile(candidate):
                attached = candidate
        if attached:
            with open(attached, 'rb') as stream:
                if _stream_md5(stream) == video_md5:
                    return image, attached, True
    video = _existing_content_photo(db, user_id, video_md5)
    return image, video.file_path if video else None, False


@router.post('/backup/live/check', response_model=BaseResponse[dict])
def check_live_backup_content(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pairs = payload.get('pairs')
    if not isinstance(pairs, list) or len(pairs) > 200:
        raise HTTPException(status_code=400, detail='pairs must be an array with at most 200 items')
    result = {}
    for pair in pairs:
        if not isinstance(pair, dict) or not isinstance(pair.get('key'), str) or len(pair['key']) > 255:
            raise HTTPException(status_code=400, detail='Invalid live photo key')
        image_md5 = _normalized_md5(pair.get('image_md5'))
        video_md5 = _normalized_md5(pair.get('video_md5'))
        if not image_md5 or not video_md5:
            raise HTTPException(status_code=400, detail='Both live photo hashes are required')
        image, video, complete = _live_content_state(db, current_user.id, image_md5, video_md5)
        result[pair['key']] = {'image_exists': image is not None, 'video_exists': video is not None, 'complete': complete}
    return BaseResponse.success(data=result)


def _apply_mobile_source_metadata(
    db: Session, photo: Photo, source_photo_time: Optional[datetime], content_md5: Optional[str]
) -> Photo:
    changed = False
    normalized_time = source_photo_time.replace(tzinfo=None) if source_photo_time is not None else None
    current_time = getattr(photo, "photo_time", None)
    upload_time = getattr(photo, "upload_time", None)
    used_upload_fallback = current_time is None or (
        upload_time is not None and abs((current_time - upload_time).total_seconds()) <= 5
    )
    if normalized_time is not None and used_upload_fallback and current_time != normalized_time:
        # Photo.photo_time is stored as a timezone-naive local wall-clock value.
        photo.photo_time = normalized_time
        changed = True
    if content_md5 and not photo.md5:
        photo.md5 = content_md5
        changed = True
    if changed:
        db.commit()
        db.refresh(photo)
    return photo


def _preserve_source_file_time(file_path: str, source_photo_time: Optional[datetime]) -> None:
    if source_photo_time is None:
        return
    normalized = source_photo_time.replace(tzinfo=None)
    timestamp = normalized.timestamp()
    os.utime(file_path, (timestamp, timestamp))


@router.post('/backup/check', response_model=BaseResponse[dict])
def check_mobile_backup_assets(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    keys = payload.get("keys") if isinstance(payload, dict) else None
    hashes = payload.get("hashes", []) if isinstance(payload, dict) else None
    source_times = payload.get("source_times", {}) if isinstance(payload, dict) else None
    if not isinstance(keys, list) or len(keys) > 200 or any(not isinstance(key, str) for key in keys):
        raise HTTPException(status_code=400, detail="keys must be a string array with at most 200 items")
    if not isinstance(hashes, list) or len(hashes) > 200 or any(not isinstance(value, str) for value in hashes):
        raise HTTPException(status_code=400, detail="hashes must be a string array with at most 200 items")
    if not isinstance(source_times, dict) or len(source_times) > 200:
        raise HTTPException(status_code=400, detail="source_times must be an object with at most 200 items")
    parsed_source_times: dict[str, datetime] = {}
    try:
        for key, value in source_times.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError
            parsed_source_times[key[:255]] = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="source_times contains an invalid datetime") from exc
    normalized_hashes = list(dict.fromkeys(_normalized_md5(value) for value in hashes if value))
    normalized = list(dict.fromkeys(key[:255] for key in keys if key))
    if not normalized:
        existing_hashes = []
        if normalized_hashes:
            existing_hashes = _existing_content_hashes(db, current_user.id, normalized_hashes)
        return BaseResponse.success(data={"existing": [], "complete": [], "live_photos": [], "hashes": existing_hashes})
    photos = db.query(Photo).filter(
        Photo.owner_id == current_user.id,
        Photo.backup_key.in_(normalized),
    ).all()
    existing: list[str] = []
    complete: list[str] = []
    live_photos: list[str] = []
    repaired_live_type = False
    for photo in photos:
        existing.append(photo.backup_key)
        if not photo.file_path or not os.path.isfile(photo.file_path):
            continue
        complete.append(photo.backup_key)
        live_video = storage.get_live_photo_vide(photo.file_path)
        if not live_video:
            thumb_path = _get_thumbnail_path(photo.owner_id, photo.id, db, 'medium')
            embedded_video = os.path.splitext(thumb_path)[0] + '.mp4'
            if os.path.isfile(embedded_video):
                live_video = embedded_video
        if live_video:
            live_photos.append(photo.backup_key)
            if photo.file_type != FileType.live_photo:
                photo.file_type = FileType.live_photo
                db.add(photo)
                repaired_live_type = True
    if repaired_live_type:
        db.commit()
    if parsed_source_times:
        metadata_photos = db.query(Photo).filter(
            Photo.owner_id == current_user.id,
            Photo.backup_key.in_(list(parsed_source_times)),
        ).all()
        for photo in metadata_photos:
            _apply_mobile_source_metadata(db, photo, parsed_source_times.get(photo.backup_key), None)
    existing_hashes = []
    if normalized_hashes:
        existing_hashes = _existing_content_hashes(db, current_user.id, normalized_hashes)
    return BaseResponse.success(data={
        "existing": existing,
        "complete": complete,
        "live_photos": live_photos,
        "hashes": existing_hashes,
    })


def _geojson_path(level_cn: str) -> str:
    """Resolve bundled GeoJSON independently of the process working directory."""
    return os.path.join(BUNDLE_ROOT, "resources", "geo_data", f"中国_{level_cn}.geojson")


def _get_thumbnail_path(user_id: UUID, photo_id: UUID, db: Optional[Session], size: str = 'small') -> str:
    compact = str(photo_id).replace('-', '')
    p1, p2 = compact[:2], compact[2:4]
    root = _get_storage_root(user_id, db)
    base = os.path.join(root, 'thumbnails', p1, p2)
    
    if size == 'small':
        webp = os.path.join(base, f"{compact}-thumb.webp")
        if os.path.exists(webp):
            return webp
        else:
            return os.path.join(base, f"{compact}-thumb.jpg")
    else:
        webp = os.path.join(base, f"{compact}.webp")
        if os.path.exists(webp):
            return webp
        else:
            return os.path.join(base, f"{compact}.jpg")


def _upload_root(user_id: UUID, db: Session) -> str:
    return os.path.join(_get_storage_root(user_id, db), "uploads")


def _chunk_dir(user_id: UUID, upload_id: UUID, db: Session) -> str:
    return os.path.join(_get_storage_root(user_id, db), "chunks", str(upload_id))


@router.get('/folders', response_model=BaseResponse[dict])
def list_upload_folders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return internal upload folders and configured external directories."""
    root = _upload_root(current_user.id, db)
    os.makedirs(root, exist_ok=True)
    folders = []
    for current, dir_names, _ in os.walk(root):
        dir_names.sort(key=str.lower)
        relative = os.path.relpath(current, root)
        if relative != '.':
            folders.append(relative.replace('\\', '/'))

    external_folders: set[str] = set()
    for external_root in storage.get_external_upload_roots(current_user.id, db):
        if not os.path.isdir(external_root):
            continue
        for current, dir_names, _ in os.walk(external_root):
            dir_names.sort(key=str.lower)
            if storage._path_is_within(external_root, current):
                external_folders.add(os.path.abspath(current))

    return BaseResponse.success(data={
        "folders": folders,
        "external_folders": sorted(external_folders, key=str.lower),
    })


@router.post('/folders', response_model=BaseResponse[dict])
def create_upload_folder(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        folder = storage._validate_upload_folder(payload.get("path"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid folder path") from exc
    if not folder:
        raise HTTPException(status_code=400, detail="Folder path is required")
    path = os.path.abspath(os.path.join(_upload_root(current_user.id, db), *folder.split('/')))
    root = os.path.abspath(_upload_root(current_user.id, db))
    if os.path.commonpath((root, path)) != root:
        raise HTTPException(status_code=400, detail="Invalid folder path")
    os.makedirs(path, exist_ok=True)
    return BaseResponse.success(data={"path": folder})

@router.get('/{photo_id}/video')
async def get_live_photo_video(
    photo_id: UUID,
    request: Request,
    range: str = Header(None),
    db: Session = Depends(get_db)
):
    photo = await run_in_threadpool(lambda: db.query(Photo).filter(Photo.id == photo_id, Photo.is_deleted.is_(False), visible_photo()).first())
    if not photo:
        raise HTTPException(status_code=404, detail="Video file not found")

    # Live photo 视频按约定生成在 thumbnail 目录下，与缩略图同名但扩展名为 .mp4
    # （见 tasks/basic.py 的 motion_photo.extract_video）。用 splitext 去掉缩略图后缀
    # 再拼 .mp4，避免对 .webp（5 字符）做 [:-4] 切片导致多出一个点。
    thumb_path = await run_in_threadpool(_get_thumbnail_path, photo.owner_id, photo_id, db, 'medium')
    file_path = os.path.splitext(thumb_path)[0] + '.mp4'

    ext = os.path.splitext(photo.file_path)[1].lower()
    if ext in ('.jpg', '.jpeg'):
        file_path = os.path.splitext(photo.file_path)[0] + '.mp4'
        exists = await run_in_threadpool(os.path.exists, file_path)
        if not exists:
            file_path = os.path.splitext(photo.file_path)[0] + '.mov'
            exists = await run_in_threadpool(os.path.exists, file_path)
            if not exists:
                # iPhone JPG + MOV Live Photos keep the camera's upper-case name.
                file_path = os.path.splitext(photo.file_path)[0] + '.MOV'
                exists = await run_in_threadpool(os.path.exists, file_path)
            if not exists:
                thumb_path = await run_in_threadpool(_get_thumbnail_path, photo.owner_id, photo_id, db, 'medium')
                file_path = os.path.splitext(thumb_path)[0] + '.mp4'
    else:
        file_path = os.path.splitext(photo.file_path)[0] + '.MOV'

    file_size = await run_in_threadpool(os.path.getsize, file_path)

    # Determine media type (usually mp4 or mov)
    ext = os.path.splitext(file_path)[1].lower()
    media_type = f"video/{ext.lstrip('.')}"
    if ext == '.mov': media_type = "video/quicktime"

    # Handle Range header
    if range:
        try:
            start, end = range.replace("bytes=", "").split("-")
            start = int(start)
            end = int(end) if end else file_size - 1
            
            if start >= file_size:
                 # Requesting past end of file
                 headers = {"Content-Range": f"bytes */{file_size}"}
                 return Response(status_code=416, headers=headers)

            chunk_size = end - start + 1
            buffer_size = 1024 * 1024 # 1MB buffer

            async def iterfile():
                async with await anyio.open_file(file_path, "rb") as f:
                    await f.seek(start)
                    bytes_read = 0
                    while bytes_read < chunk_size:
                        # Read in larger chunks for better performance
                        read_size = min(buffer_size, chunk_size - bytes_read)
                        chunk = await f.read(read_size)
                        if not chunk:
                            break
                        bytes_read += len(chunk)
                        yield chunk
            
            headers = {
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk_size),
                "Content-Type": media_type,
                "Cache-Control": "private, no-store",
            }
            
            return StreamingResponse(iterfile(), status_code=206, headers=headers, media_type=media_type)
        except ValueError:
            pass # Fallback to full content if range parse fails

    # Full content
    return FileResponse(file_path, media_type=media_type, headers={"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"})

@router.get('/{owner_id}/{photo_id}/thumbnail')
def get_static_thumbnail(
    owner_id: UUID,
    photo_id: UUID,
    size: str = 'small',
    format: str = 'file',
):
    if size not in ('small', 'medium'):
        raise HTTPException(status_code=400, detail="Invalid size. Use 'small' or 'medium'")

    with engine.connect() as connection:
        accessible = connection.scalar(_thumbnail_access, {"photo_id": photo_id, "owner_id": owner_id})
    if accessible is None:
        raise HTTPException(status_code=404, detail="Thumbnail not found")

    storage_base = user_storage.get_cached_storage_base(owner_id)
    if storage_base is None:
        raise HTTPException(status_code=404, detail="Thumbnail owner not found")

    user_root = user_storage.get_user_root(owner_id, storage_base)
    path = _get_thumbnail_path(owner_id, photo_id, None, size)
    resolved_root = os.path.realpath(user_root)
    try:
        if os.path.commonpath((os.path.realpath(path), resolved_root)) != resolved_root:
            raise HTTPException(status_code=404, detail="Thumbnail not found")
        file_stat = os.stat(path)
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    if not S_ISREG(file_stat.st_mode):
        raise HTTPException(status_code=404, detail="Thumbnail not found")

    if format == 'file':
        return FileResponse(
            path,
            stat_result=file_stat,
            media_type="image/webp" if path.endswith('.webp') else "image/jpeg",
            headers={"Cache-Control": "private, no-store"},
        )
    if format == 'base64':
        with open(path, "rb") as stream:
            encoded = base64.b64encode(stream.read()).decode("utf-8")
        return JSONResponse({"base64": encoded}, headers={"Cache-Control": "private, no-store"})
    raise HTTPException(status_code=400, detail="Invalid format. Use 'file' or 'base64'")


# Backward compatibility for old clients, saved avatar URLs and agent messages.
# New UI and CLI code use the owner-qualified route above.
@router.get('/{photo_id}/thumbnail')
async def get_thumbnail(photo_id: UUID, size: str = 'small', format: str = 'file', db: Session = Depends(get_db)):
    photo = await run_in_threadpool(lambda: db.query(Photo).filter(Photo.id == photo_id, Photo.is_deleted.is_(False), visible_photo()).first())
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")
    path = await run_in_threadpool(_get_thumbnail_path, photo.owner_id, photo_id, db, size)
    exists = await run_in_threadpool(os.path.exists, path)
    if not exists:
        raise HTTPException(status_code=404, detail="Thumbnail not found")

    if format == 'file':
        return FileResponse(path, media_type="image/webp" if path.endswith('.webp') else "image/jpeg", headers={"Cache-Control": "private, no-store"})
    elif format == 'base64':
        with open(path, "rb") as f:
            thumbnail_base64 = base64.b64encode(f.read()).decode("utf-8")
        return JSONResponse({"base64": thumbnail_base64}, headers={"Cache-Control": "private, no-store"})

    raise HTTPException(status_code=400, detail="Invalid format. Use 'file' or 'base64'")

@router.get('/{photo_id}/file')
async def get_media_file(
    photo_id: UUID,
    request: Request,
    range: str = Header(None),
    original: bool = False,
    db: Session = Depends(get_db)
):
    photo = await run_in_threadpool(lambda: db.query(Photo).filter(Photo.id == photo_id, Photo.is_deleted.is_(False), visible_photo()).first())
    if not photo:
        raise HTTPException(status_code=404, detail="File not found")

    exists = await run_in_threadpool(os.path.exists, photo.file_path)
    if not exists:
        raise HTTPException(status_code=404, detail="File not found")

    file_path = photo.file_path
    # Determine media type
    ext = os.path.splitext(file_path)[1].lower()
    # Downloads opt out; the viewer file route provides full-resolution RAW JPEG.
    if ext in RAW_EXTENSIONS and not original:
        try:
            file_path = await run_in_threadpool(storage.get_raw_high_resolution_path, photo.owner_id, photo_id, file_path)
        except Exception:
            logging.exception("RAW high-resolution generation failed for %s", photo_id)
            raise HTTPException(status_code=422, detail="RAW 高清图生成失败，请重试或下载原文件")
        ext = '.jpg'
    elif ext in ('.heic', '.heif') and not original:
        file_path = _get_thumbnail_path(photo.owner_id, photo_id, db, 'medium')
        ext = os.path.splitext(file_path)[1].lower()
    file_size = await run_in_threadpool(os.path.getsize, file_path)

    media_type = "application/octet-stream"
    if ext in ('.png', '.jpg', '.jpeg', '.webp', '.tiff', '.gif'):
        media_type = f"image/{ext.lstrip('.')}"
        if ext == '.jpg': media_type = "image/jpeg"
    elif ext in ('.mp4', '.mov', '.avi', '.mkv', '.webm'):
        media_type = f"video/{ext.lstrip('.')}"
        if ext == '.mov': media_type = "video/quicktime"
        if ext == '.mkv': media_type = "video/x-matroska"

    # Handle Range header
    if range:
        try:
            start, end = range.replace("bytes=", "").split("-")
            start = int(start)
            end = int(end) if end else file_size - 1
            
            if start >= file_size:
                 # Requesting past end of file
                 headers = {"Content-Range": f"bytes */{file_size}"}
                 return Response(status_code=416, headers=headers)

            chunk_size = end - start + 1
            buffer_size = 1 * 1024 * 1024 # 1MB buffer
            
            async def iterfile():
                async with await anyio.open_file(file_path, "rb") as f:
                    await f.seek(start)
                    bytes_read = 0
                    while bytes_read < chunk_size:
                        # Read in larger chunks for better performance
                        read_size = min(buffer_size, chunk_size - bytes_read)
                        chunk = await f.read(read_size)
                        if not chunk:
                            break
                        bytes_read += len(chunk)
                        yield chunk
            
            headers = {
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk_size),
                "Content-Type": media_type,
                "Cache-Control": "private, no-store",
            }
            
            return StreamingResponse(iterfile(), status_code=206, headers=headers, media_type=media_type)
        except ValueError:
            pass # Fallback to full content if range parse fails

    # Full content
    return FileResponse(file_path, media_type=media_type, headers={"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"})

def add_tasks(db: Session, user_id: UUID, photo_id: UUID, file_path: str, live_photo_video_path: Optional[str] = None):
    payload = {'photo_id': str(photo_id), 'file_path': file_path, 'user_id': str(user_id)}
    if live_photo_video_path:
        payload.update({'is_live_photo': True, 'live_photo_video_path': live_photo_video_path})
    TaskManager.get_instance().add_tasks(db, [
        {
            'type': TaskType.PROCESS_BASIC,
            'payload': payload
        }
    ], owner_id=user_id)


def _live_photo_video_path(image_path: str, video_name: str) -> str:
    image_ext = os.path.splitext(image_path)[1].lower()
    video_ext = os.path.splitext(video_name)[1].lower()
    if image_ext not in ('.jpg', '.jpeg', '.heic', '.heif'):
        raise ValueError("Unsupported live photo image type")
    if video_ext not in ('.mp4', '.mov'):
        raise ValueError("Unsupported live photo video type")
    expected_ext = '.MOV' if image_ext in ('.heic', '.heif') else video_ext
    return os.path.splitext(image_path)[0] + expected_ext


def _attach_live_photo_video(
    db: Session,
    image_photo: Photo,
    video: UploadFile,
    companion_backup_key: Optional[str],
    user_id: UUID,
) -> str:
    image_stem = os.path.splitext(image_photo.filename or os.path.basename(image_photo.file_path))[0].casefold()
    video_stem = os.path.splitext(video.filename or '')[0].casefold()
    if not video_stem or image_stem != video_stem:
        raise ValueError("Live photo image and video names must match")
    target_path = _live_photo_video_path(image_photo.file_path, video.filename or 'live.mov')
    companion = _existing_backup_photo(db, user_id, companion_backup_key)

    # Always write the submitted companion. It was opened with
    # MediaStore.setRequireOriginal(), while a previously stored file may be a
    # redacted/transcoded MediaStore stream even when it already has this path.
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    storage.validate_target_path(target_path)
    temporary_path = target_path + f'.{uuid.uuid4().hex}.uploading'
    storage.validate_target_path(temporary_path)
    try:
        with open(temporary_path, 'wb') as output:
            shutil.copyfileobj(video.file, output)
        os.replace(temporary_path, target_path)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)

    image_photo.file_type = FileType.live_photo
    db.commit()
    db.refresh(image_photo)
    logging.getLogger(__name__).info(
        "Saved mobile live-photo companion: photo_id=%s image=%s video=%s bytes=%s",
        image_photo.id, image_photo.file_path, target_path, os.path.getsize(target_path),
    )

    if companion and companion.id != image_photo.id:
        same_file = os.path.normcase(os.path.abspath(companion.file_path)) == os.path.normcase(os.path.abspath(target_path))
        crud_photo.delete_photo(db, companion.id, is_delete_file=not same_file, user_id=user_id)
    return target_path


def _finalize_backup_file_replacement(db: Session, photo: Photo, temporary_path: str, user_id: UUID) -> Photo:
    target_path = photo.file_path
    storage.validate_target_path(target_path)
    os.replace(temporary_path, target_path)
    storage.delete_thumbnails(user_id, photo.id)
    storage.generate_thumbnail(user_id, target_path, photo.id)
    width, height, duration = storage.get_image_dimensions(target_path)
    photo.size = storage.get_file_size(target_path)
    if width is not None:
        photo.width = width
    if height is not None:
        photo.height = height
    if duration is not None:
        photo.duration = duration
    processed = dict(photo.processed_tasks or {})
    processed['metadata'] = False
    photo.processed_tasks = processed
    db.commit()
    db.refresh(photo)
    return photo


def _verify_replacement(path: str, expected_size=None, expected_sha256=None, expected_md5=None):
    if expected_size is not None and os.path.getsize(path) != expected_size:
        raise HTTPException(status_code=400, detail="Uploaded file size does not match the original")
    sha = hashlib.sha256() if expected_sha256 else None
    md5 = hashlib.md5() if expected_md5 else None
    if sha or md5:
        with open(path, 'rb') as stream:
            while block := stream.read(1024 * 1024):
                if sha: sha.update(block)
                if md5: md5.update(block)
    if sha and sha.hexdigest() != expected_sha256 or md5 and md5.hexdigest() != expected_md5:
        raise HTTPException(status_code=400, detail="Uploaded file hash does not match the original")


def _replace_backup_file(db: Session, photo: Photo, upload: UploadFile, user_id: UUID, expected_md5=None) -> Photo:
    temporary_path = photo.file_path + f'.{uuid.uuid4().hex}.original-upload'
    storage.validate_target_path(temporary_path)
    try:
        with open(temporary_path, 'wb') as output:
            shutil.copyfileobj(upload.file, output)
        _verify_replacement(temporary_path, expected_md5=expected_md5)
        return _finalize_backup_file_replacement(db, photo, temporary_path, user_id)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)


def _replace_backup_file_from_chunks(
    db: Session, photo: Photo, chunk_dir: str, chunks: list[int], user_id: UUID,
    expected_size=None, expected_sha256=None, expected_md5=None,
) -> Photo:
    temporary_path = photo.file_path + f'.{uuid.uuid4().hex}.original-upload'
    storage.validate_target_path(temporary_path)
    try:
        with open(temporary_path, 'wb') as output:
            for chunk_index in chunks:
                with open(os.path.join(chunk_dir, str(chunk_index)), 'rb') as source:
                    shutil.copyfileobj(source, output)
        _verify_replacement(temporary_path, expected_size, expected_sha256, expected_md5)
        return _finalize_backup_file_replacement(db, photo, temporary_path, user_id)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
        shutil.rmtree(chunk_dir, ignore_errors=True)


def _finalize_chunk_upload(
    chunk_dir: str,
    chunks: list[int],
    file_name: str,
    user_id: UUID,
    folder: Optional[str],
    db: Session,
    expected_size: Optional[int] = None,
    expected_chunks: Optional[int] = None,
    expected_sha256: Optional[str] = None,
    expected_md5: Optional[str] = None,
) -> str:
    """Commit uploaded chunks with one destination write and an atomic rename."""
    _validate_chunk_sequence(chunks, expected_chunks)
    final_path = storage.prepare_upload_path(file_name, user_id, folder, db)
    temporary_path = final_path + f'.{uuid.uuid4().hex}.uploading'
    storage.validate_target_path(temporary_path)
    try:
        digest = hashlib.sha256() if expected_sha256 else None
        md5_digest = hashlib.md5() if expected_md5 else None
        if len(chunks) == 1 and digest is None and md5_digest is None:
            source_path = os.path.join(chunk_dir, str(chunks[0]))
            try:
                os.replace(source_path, temporary_path)
            except OSError as exc:
                if exc.errno != errno.EXDEV and getattr(exc, 'winerror', None) != 17:
                    raise
                shutil.copyfile(source_path, temporary_path)
        else:
            with open(temporary_path, 'wb') as output:
                for chunk_index in chunks:
                    with open(os.path.join(chunk_dir, str(chunk_index)), 'rb') as source:
                        while block := source.read(1024 * 1024):
                            output.write(block)
                            if digest is not None:
                                digest.update(block)
                            if md5_digest is not None:
                                md5_digest.update(block)
        if expected_size is not None and os.path.getsize(temporary_path) != expected_size:
            raise ValueError("Uploaded file size does not match the original")
        if digest is not None and digest.hexdigest() != expected_sha256:
            raise ValueError("Uploaded file SHA-256 does not match the original")
        if md5_digest is not None and md5_digest.hexdigest() != expected_md5:
            raise ValueError("Uploaded file MD5 does not match the original")
        os.replace(temporary_path, final_path)
        return final_path
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
        shutil.rmtree(chunk_dir, ignore_errors=True)


def _validate_chunk_sequence(chunks: list[int], expected_chunks: Optional[int] = None) -> None:
    if not chunks or any(index != value for index, value in enumerate(chunks)):
        raise ValueError("Upload chunks are missing or out of sequence")
    if expected_chunks is not None and len(chunks) != expected_chunks:
        raise ValueError("Upload chunk count does not match the original")


def _normalized_sha256(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise HTTPException(status_code=400, detail="Invalid SHA-256")
    return value.lower()

@router.post("", response_model=schemas.Photo)
async def upload_photo_generic(
        album_id: Optional[UUID] = Form(None),
        folder: Optional[str] = Form(None),
        backup_key: Optional[str] = Form(None),
        source_photo_time: Optional[datetime] = Form(None),
        content_md5: Optional[str] = Form(None),
        companion_backup_key: Optional[str] = Form(None),
        live_photo_video: Optional[UploadFile] = File(None),
        replace_existing: bool = Form(False),
        file: UploadFile = File(...),
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)
):
    if not _is_upload_file(live_photo_video):
        live_photo_video = None
    if not isinstance(folder, str):
        folder = None
    if not isinstance(companion_backup_key, str):
        companion_backup_key = None
    if not isinstance(replace_existing, bool):
        replace_existing = False
    if not isinstance(backup_key, str):
        backup_key = None
    if not isinstance(source_photo_time, datetime):
        source_photo_time = None
    if backup_key and len(backup_key) > 255:
        raise HTTPException(status_code=400, detail="backup_key is too long")
    content_md5 = _normalized_md5(content_md5)
    if live_photo_video:
        image_stem, image_ext = os.path.splitext(file.filename or '')
        video_stem, video_ext = os.path.splitext(live_photo_video.filename or '')
        valid_pair = (
            image_stem.casefold() == video_stem.casefold()
            and image_ext.lower() in ('.jpg', '.jpeg', '.heic', '.heif')
            and video_ext.lower() in ('.mp4', '.mov')
        )
        if not valid_pair:
            raise HTTPException(status_code=400, detail="Invalid live photo pair")
    existing = await run_in_threadpool(_existing_backup_photo, db, current_user.id, backup_key)
    if existing:
        if replace_existing:
            existing = await run_in_threadpool(_replace_backup_file, db, existing, file, current_user.id, content_md5)
            await run_in_threadpool(_preserve_source_file_time, existing.file_path, source_photo_time)
        if live_photo_video:
            await run_in_threadpool(
                _attach_live_photo_video, db, existing, live_photo_video, companion_backup_key, current_user.id
            )
        if replace_existing:
            await run_in_threadpool(
                add_tasks, db, current_user.id, existing.id, existing.file_path,
                _live_photo_video_path(existing.file_path, live_photo_video.filename) if live_photo_video else None,
            )
        return await run_in_threadpool(
            _apply_mobile_source_metadata, db, existing, source_photo_time, content_md5
        )
    duplicate = await run_in_threadpool(_existing_content_photo, db, current_user.id, content_md5)
    if duplicate:
        if live_photo_video:
            await run_in_threadpool(
                _attach_live_photo_video, db, duplicate, live_photo_video, companion_backup_key, current_user.id
            )
        return await run_in_threadpool(
            _apply_mobile_source_metadata, db, duplicate, source_photo_time, content_md5
        )
    if album_id:
        # Verify album exists
        db_album = await run_in_threadpool(crud_album.get_album, db, album_id=album_id, user_id=current_user.id)
        if not db_album:
            raise HTTPException(status_code=404, detail="Album not found")

    # Generate ID
    photo_id = uuid.uuid4()
    # Save file
    try:
        try:
            file_path = await run_in_threadpool(storage.save_upload_file, file, photo_id, current_user.id, folder, db, content_md5)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await run_in_threadpool(_preserve_source_file_time, file_path, source_photo_time)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Create and Save
    live_photo_video_path = None
    try:
        photo = await run_in_threadpool(
            save_and_create_photo, db, file_path, file.filename, album_id, photo_id,
            user_id=current_user.id, backup_key=backup_key,
            source_photo_time=source_photo_time, source_md5=content_md5,
        )
        if live_photo_video:
            live_photo_video_path = await run_in_threadpool(
                _attach_live_photo_video, db, photo, live_photo_video, companion_backup_key, current_user.id
            )
    except IntegrityError:
        await run_in_threadpool(db.rollback)
        existing = await run_in_threadpool(_existing_backup_photo, db, current_user.id, backup_key)
        if not existing:
            raise
        await run_in_threadpool(os.remove, file_path)
        return existing
    # Add tasks
    await run_in_threadpool(add_tasks, db, current_user.id, photo_id, file_path, live_photo_video_path)

    return photo

@router.post('/backup/live', response_model=BaseResponse[schemas.Photo])
async def upload_missing_live_content(
    image_md5: str = Form(...),
    video_md5: str = Form(...),
    video_name: str = Form(...),
    backup_key: str = Form(...),
    companion_backup_key: Optional[str] = Form(None),
    folder: Optional[str] = Form(None),
    source_photo_time: Optional[datetime] = Form(None),
    image: Optional[UploadFile] = File(None),
    video: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    image_md5, video_md5 = _normalized_md5(image_md5), _normalized_md5(video_md5)
    if not image_md5 or not video_md5 or len(backup_key) > 255:
        raise HTTPException(status_code=400, detail='Invalid live photo manifest')
    if os.path.splitext(video_name)[1].lower() not in ('.mp4', '.mov'):
        raise HTTPException(status_code=400, detail='Invalid live photo video name')
    image = image if _is_upload_file(image) else None
    video = video if _is_upload_file(video) else None
    photo, existing_video, complete = await run_in_threadpool(
        _live_content_state, db, current_user.id, image_md5, video_md5,
    )
    for upload, expected in ((image, image_md5), (video, video_md5)):
        if upload:
            digest = await run_in_threadpool(_stream_md5, upload.file)
            await upload.seek(0)
            if digest != expected:
                raise HTTPException(status_code=400, detail='Live photo content hash mismatch')
    if (not photo and not image) or (not complete and not existing_video and not video):
        raise HTTPException(status_code=409, detail='A missing live photo part must be uploaded')
    if not photo:
        photo = await upload_photo_generic(
            file=image, album_id=None, folder=folder, backup_key=backup_key,
            source_photo_time=source_photo_time, content_md5=image_md5,
            companion_backup_key=None, live_photo_video=None, replace_existing=True,
            db=db, current_user=current_user,
        )
    if not complete:
        # The stored image may have another filename but identical bytes.
        stored_name = os.path.splitext(photo.filename)[0] + os.path.splitext(video_name)[1]
        if video:
            video.filename = stored_name
            await run_in_threadpool(_attach_live_photo_video, db, photo, video, companion_backup_key, current_user.id)
        else:
            # Spool the existing clip locally, so removing its old standalone
            # record cannot invalidate an open source file on Windows.
            with tempfile.TemporaryFile() as spool:
                with open(existing_video, 'rb') as source:
                    await run_in_threadpool(shutil.copyfileobj, source, spool)
                spool.seek(0)
                if await run_in_threadpool(_stream_md5, spool) != video_md5:
                    raise HTTPException(status_code=409, detail='Existing live video changed; retry backup')
                spool.seek(0)
                reused = StarletteUploadFile(file=spool, filename=stored_name)
                await run_in_threadpool(_attach_live_photo_video, db, photo, reused, companion_backup_key, current_user.id)
    elif photo.file_type != FileType.live_photo:
        photo.file_type = FileType.live_photo
        await run_in_threadpool(db.commit)
    photo = await run_in_threadpool(_apply_mobile_source_metadata, db, photo, source_photo_time, image_md5)
    logging.getLogger(__name__).info('Mobile live backup: photo_id=%s uploaded_image=%s uploaded_video=%s', photo.id, image is not None, video is not None)
    return BaseResponse.success(data=schemas.Photo.model_validate(photo))


# Chunked Upload Endpoints

@router.post("/upload/init")
async def init_upload(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    upload_id = uuid.uuid4()
    upload_dir = _chunk_dir(current_user.id, upload_id, db)
    await run_in_threadpool(os.makedirs, upload_dir, exist_ok=True)
    return {"upload_id": upload_id}


@router.post("/upload/chunk")
async def upload_chunk(
    upload_id: UUID = Form(...),
    chunk_index: int = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    content_sha256: Optional[str] = Form(None),
):
    if chunk_index < 0:
        raise HTTPException(status_code=400, detail="Invalid chunk index")
    content_sha256 = _normalized_sha256(content_sha256 if isinstance(content_sha256, str) else None)
    chunk_dir = _chunk_dir(current_user.id, upload_id, db)
    exists = await run_in_threadpool(os.path.exists, chunk_dir)
    if not exists:
        raise HTTPException(status_code=404, detail="Upload session not found")

    chunk_path = os.path.join(chunk_dir, str(chunk_index))
    def save_chunk():
        temporary_path = chunk_path + f'.{uuid.uuid4().hex}.uploading'
        digest = hashlib.sha256() if content_sha256 else None
        try:
            with open(temporary_path, "wb") as buffer:
                while block := file.file.read(1024 * 1024):
                    buffer.write(block)
                    if digest is not None:
                        digest.update(block)
            if digest is not None and digest.hexdigest() != content_sha256:
                raise HTTPException(status_code=400, detail="Chunk SHA-256 mismatch")
            os.replace(temporary_path, chunk_path)
        finally:
            if os.path.exists(temporary_path):
                os.remove(temporary_path)
    await run_in_threadpool(save_chunk)
    return {"status": "success"}


@router.get("/upload/{upload_id}", response_model=BaseResponse[dict])
async def get_upload_status(
    upload_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    def read_chunks():
        directory = _chunk_dir(current_user.id, upload_id, db)
        if not os.path.isdir(directory):
            raise HTTPException(status_code=404, detail="Upload session not found")
        return {int(name): os.path.getsize(os.path.join(directory, name))
                for name in os.listdir(directory) if name.isdigit()}
    return BaseResponse.success(data={"chunks": await run_in_threadpool(read_chunks)})


@router.delete("/upload/{upload_id}", response_model=BaseResponse[dict])
async def discard_upload(
    upload_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await run_in_threadpool(shutil.rmtree, _chunk_dir(current_user.id, upload_id, db), True)
    return BaseResponse.success({"discarded": True})


@router.post("/upload/finish", response_model=schemas.Photo)
async def finish_upload_generic(
        upload_id: UUID = Form(...),
        file_name: str = Form(...),
        album_id: Optional[UUID] = Form(None),
        folder: Optional[str] = Form(None),
        backup_key: Optional[str] = Form(None),
        source_photo_time: Optional[datetime] = Form(None),
        content_md5: Optional[str] = Form(None),
        companion_backup_key: Optional[str] = Form(None),
        live_photo_video: Optional[UploadFile] = File(None),
        replace_existing: bool = Form(False),
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
        expected_size: Optional[int] = Form(None),
        expected_chunks: Optional[int] = Form(None),
        content_sha256: Optional[str] = Form(None),
):
    expected_size = expected_size if isinstance(expected_size, int) else None
    expected_chunks = expected_chunks if isinstance(expected_chunks, int) else None
    content_sha256 = _normalized_sha256(content_sha256 if isinstance(content_sha256, str) else None)
    if expected_size is not None and expected_size <= 0:
        raise HTTPException(status_code=400, detail="Invalid expected file size")
    if expected_chunks is not None and expected_chunks <= 0:
        raise HTTPException(status_code=400, detail="Invalid expected chunk count")
    if not _is_upload_file(live_photo_video):
        live_photo_video = None
    if not isinstance(folder, str):
        folder = None
    if not isinstance(companion_backup_key, str):
        companion_backup_key = None
    if not isinstance(replace_existing, bool):
        replace_existing = False
    if not isinstance(backup_key, str):
        backup_key = None
    if not isinstance(source_photo_time, datetime):
        source_photo_time = None
    if backup_key and len(backup_key) > 255:
        raise HTTPException(status_code=400, detail="backup_key is too long")
    content_md5 = _normalized_md5(content_md5)
    if live_photo_video:
        image_stem, image_ext = os.path.splitext(file_name or '')
        video_stem, video_ext = os.path.splitext(live_photo_video.filename or '')
        if not (
            image_stem.casefold() == video_stem.casefold()
            and image_ext.lower() in ('.jpg', '.jpeg', '.heic', '.heif')
            and video_ext.lower() in ('.mp4', '.mov')
        ):
            raise HTTPException(status_code=400, detail="Invalid live photo pair")
    existing = await run_in_threadpool(_existing_backup_photo, db, current_user.id, backup_key)
    if existing:
        if replace_existing:
            chunk_dir = _chunk_dir(current_user.id, upload_id, db)
            exists = await run_in_threadpool(os.path.exists, chunk_dir)
            if not exists:
                raise HTTPException(status_code=404, detail="Upload session not found")
            chunks = await run_in_threadpool(
                lambda: sorted([int(name) for name in os.listdir(chunk_dir) if name.isdigit()])
            )
            if not chunks:
                raise HTTPException(status_code=400, detail="No chunks found")
            try:
                _validate_chunk_sequence(chunks, expected_chunks)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            existing = await run_in_threadpool(
                _replace_backup_file_from_chunks, db, existing, chunk_dir, chunks, current_user.id,
                expected_size, content_sha256, content_md5,
            )
            await run_in_threadpool(_preserve_source_file_time, existing.file_path, source_photo_time)
        if live_photo_video:
            await run_in_threadpool(
                _attach_live_photo_video, db, existing, live_photo_video, companion_backup_key, current_user.id
            )
        if replace_existing:
            await run_in_threadpool(
                add_tasks, db, current_user.id, existing.id, existing.file_path,
                _live_photo_video_path(existing.file_path, live_photo_video.filename) if live_photo_video else None,
            )
        else:
            await run_in_threadpool(shutil.rmtree, _chunk_dir(current_user.id, upload_id, db), True)
        return await run_in_threadpool(
            _apply_mobile_source_metadata, db, existing, source_photo_time, content_md5
        )
    duplicate = await run_in_threadpool(_existing_content_photo, db, current_user.id, content_md5)
    if duplicate:
        await run_in_threadpool(shutil.rmtree, _chunk_dir(current_user.id, upload_id, db), True)
        if live_photo_video:
            await run_in_threadpool(
                _attach_live_photo_video, db, duplicate, live_photo_video, companion_backup_key, current_user.id
            )
        return await run_in_threadpool(
            _apply_mobile_source_metadata, db, duplicate, source_photo_time, content_md5
        )
    if album_id:
        # Verify album exists
        db_album = await run_in_threadpool(crud_album.get_album, db, album_id=album_id, user_id=current_user.id)
        if not db_album:
            raise HTTPException(status_code=404, detail="Album not found")

    # Merge chunks
    chunk_dir = _chunk_dir(current_user.id, upload_id, db)
    exists = await run_in_threadpool(os.path.exists, chunk_dir)
    if not exists:
        raise HTTPException(status_code=404, detail="Upload session not found")

    def get_chunks():
        return sorted([int(f) for f in os.listdir(chunk_dir) if f.isdigit()])
        
    chunks = await run_in_threadpool(get_chunks)
    if not chunks:
        raise HTTPException(status_code=400, detail="No chunks found")

    photo_id = uuid.uuid4()
    try:
        final_path = await run_in_threadpool(
            _finalize_chunk_upload, chunk_dir, chunks, file_name, current_user.id, folder, db,
            expected_size, expected_chunks, content_sha256, content_md5,
        )
        await run_in_threadpool(_preserve_source_file_time, final_path, source_photo_time)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Create and Save
    live_photo_video_path = None
    try:
        photo = await run_in_threadpool(
            save_and_create_photo, db, final_path, file_name, album_id, photo_id,
            user_id=current_user.id, backup_key=backup_key,
            source_photo_time=source_photo_time, source_md5=content_md5,
        )
        if live_photo_video:
            live_photo_video_path = await run_in_threadpool(
                _attach_live_photo_video, db, photo, live_photo_video, companion_backup_key, current_user.id
            )
    except IntegrityError:
        await run_in_threadpool(db.rollback)
        existing = await run_in_threadpool(_existing_backup_photo, db, current_user.id, backup_key)
        if not existing:
            raise
        await run_in_threadpool(os.remove, final_path)
        return existing

    # Add tasks
    await run_in_threadpool(add_tasks, db, current_user.id, photo_id, final_path, live_photo_video_path)

    return photo

@router.get('/geojson')
async def get_geojson(level: str = Query("city"), parent: Optional[str] = Query(None)):
    if level not in ["province", "city", "district"]:
        raise HTTPException(status_code=400, detail="Invalid level. Must be province, city, or district.")
    try:
        level_cn = {"province": "省", "city": "市", "district": "县"}[level]
        path = _geojson_path(level_cn)
        exists = await run_in_threadpool(os.path.exists, path)
        if not exists:
            raise FileNotFoundError

        if parent and level in ["city", "district"]:
            # Load parent level to find its gb code
            # For district level, the parent is usually a city.
            # But for municipalities (Beijing, Shanghai, etc.), the parent might be considered a province.
            # We will search in both province and city geojson to find the parent.
            parent_gb = None
            
            def get_short(name):
                for suffix in ['省', '市', '自治区', '特别行政区', '回族自治区', '壮族自治区', '维吾尔自治区', '自治州', '地区', '盟', '县', '区', '自治县']:
                    if name.endswith(suffix):
                        name = name[:-len(suffix)]
                return name
                
            def clean_name(n):
                n = get_short(n)
                for s in ['藏族', '彝族', '苗族', '土家族', '蒙古族', '回族', '壮族', '维吾尔族', '哈萨克族', '朝鲜族', '满族', '瑶族', '白族', '布依族', '侗族', '水族', '傣族', '黎族', '傈僳族', '佤族', '畲族', '高山族', '拉祜族', '族']:
                    n = n.replace(s, '')
                return n

            # Pass 1: Exact match or short match
            for parent_level in ["省", "市"]:
                parent_path = _geojson_path(parent_level)
                if os.path.exists(parent_path):
                    with open(parent_path, 'r', encoding='utf-8') as f:
                        parent_data = json.load(f)
                    
                    for feature in parent_data.get('features', []):
                        props = feature.get('properties', {})
                        name = props.get('name', '')
                        if not name: continue
                        if name == parent or get_short(name) == get_short(parent):
                            parent_gb = props.get('gb')
                            break
                if parent_gb:
                    break
                    
            # Pass 2: Clean match (if exact match fails)
            if not parent_gb:
                for parent_level in ["省", "市"]:
                    parent_path = _geojson_path(parent_level)
                    if os.path.exists(parent_path):
                        with open(parent_path, 'r', encoding='utf-8') as f:
                            parent_data = json.load(f)
                        
                        for feature in parent_data.get('features', []):
                            props = feature.get('properties', {})
                            name = props.get('name', '')
                            if not name: continue
                            if clean_name(name) == clean_name(parent):
                                parent_gb = props.get('gb')
                                break
                    if parent_gb:
                        break

            if parent_gb:
                if parent_gb.endswith('0000'):
                    prefix_len = 5
                elif parent_gb.endswith('00'):
                    prefix_len = 7
                else:
                    prefix_len = len(parent_gb)
                
                prefix = parent_gb[:prefix_len]
                
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                filtered_features = []
                for feature in data.get('features', []):
                    gb = feature.get('properties', {}).get('gb', '')
                    if gb.startswith(prefix):
                        filtered_features.append(feature)
                
                data['features'] = filtered_features
                return Response(content=json.dumps(data), media_type="application/geo+json", headers={"Cache-Control": "public, max-age=31536000"})

        return FileResponse(path, media_type="application/geo+json", headers={"Cache-Control": "public, max-age=31536000"})
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"GeoJSON file for {level} not found.")
