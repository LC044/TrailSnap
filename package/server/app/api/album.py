import logging
import traceback
from typing import Annotated, List, Optional, Dict, Any
from uuid import UUID
from datetime import datetime
from fastapi import APIRouter, Query, Depends, HTTPException, UploadFile, File, status, Form, BackgroundTasks
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session
import aiohttp

import app.crud.photo
from app.dependencies import get_db, BaseResponse
from app.crud import album as crud
from app.crud.photo_visibility import visible_photo
from app.db.models.album import Album, AlbumPhoto
from app.db.models.photo import Photo
from app.schemas import album as schemas
from app.core.config_manager import config_manager
from app.service.tasks.album import ScanAlbumStrategy
from app.db.models.task import Task, TaskType, TaskStatus
from app.service.task_manager import TaskManager
from app.api.deps import get_current_user
from app.db.models.user import User
from app.api.media import upload_photo_generic
from app.utils.embedding import async_get_embedding

router = APIRouter()

# Album Endpoints

@router.post("", response_model=BaseResponse[schemas.Album])
async def create_album(album: schemas.AlbumCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if album.photo_ids and album.type != 'user':
        return BaseResponse.fail(code=400, msg="只能将所选照片加入普通相册")
    query_embedding = None
    if album.type == 'smart' and album.description:
        query_embedding = await async_get_embedding(album.description, current_user.id, db)

    try:
        db_album = crud.create_album(db=db, album=album, query_embedding=query_embedding, user_id=current_user.id)
    except ValueError as error:
        db.rollback()
        return BaseResponse.fail(code=400, msg=str(error))
    
    # Trigger async scan for conditional/smart albums
    if db_album.type in ['conditional', 'smart']:
        TaskManager.get_instance().add_task(db, TaskType.SCAN_ALBUM, payload={'album_id': str(db_album.id)}, priority=1, owner_id=current_user.id)
        
    return BaseResponse(data=db_album)

def _visible_albums(db: Session, albums: list[Album]) -> list[schemas.Album]:
    if not albums:
        return []
    cover_ids = {album.cover_id for album in albums if album.cover_id}
    covers = dict(
        db.query(Photo.id, Photo)
        .filter(Photo.id.in_(cover_ids), Photo.is_deleted.is_(False), visible_photo())
        .all()
    ) if cover_ids else {}
    standard_ids = [album.id for album in albums if album.type == "user"]
    counts = dict(
        db.query(AlbumPhoto.album_id, func.count(Photo.id))
        .join(Photo, Photo.id == AlbumPhoto.photo_id)
        .filter(AlbumPhoto.album_id.in_(standard_ids), Photo.is_deleted.is_(False), visible_photo())
        .group_by(AlbumPhoto.album_id)
        .all()
    ) if standard_ids else {}
    dynamic_counts = []
    for album in albums:
        if album.type != "user":
            photo_ids = (
                crud._build_album_query(db, album)
                .filter(visible_photo())
                .with_entities(Photo.id)
                .subquery()
            )
            dynamic_counts.append(select(literal(str(album.id)), func.count()).select_from(photo_ids))
    if dynamic_counts:
        counts.update((UUID(album_id), count) for album_id, count in db.execute(union_all(*dynamic_counts)))
    fallback = {}
    missing = [album.id for album in albums if album.type == "user" and album.cover_id not in covers and counts.get(album.id)]
    if missing:
        candidate = (
            select(Photo.id).join(AlbumPhoto, AlbumPhoto.photo_id == Photo.id)
            .where(
                AlbumPhoto.album_id == Album.id, Photo.owner_id == Album.owner_id,
                Photo.is_deleted.is_(False), visible_photo(),
            )
            .order_by(Photo.photo_time.desc().nulls_last(), Photo.id.desc())
            .limit(1).correlate(Album).scalar_subquery()
        )
        fallback = dict(
            db.query(Album.id, Photo).join(Photo, Photo.id == candidate)
            .filter(Album.id.in_(missing)).all()
        )
    result = []
    for album in albums:
        count = counts.get(album.id, 0)
        data = {
            name: getattr(album, name)
            for name in schemas.Album.model_fields
            if name not in {"cover", "num_photos"}
        }
        data.update(cover=covers.get(album.cover_id) or fallback.get(album.id), num_photos=count)
        result.append(schemas.Album.model_validate(data))
    return result


@router.get("", response_model=BaseResponse[List[schemas.Album]])
def read_albums(skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    albums = crud.get_albums(db, skip=skip, limit=limit, user_id=current_user.id)
    return BaseResponse.success(_visible_albums(db, albums))


@router.get("/smart-overview", response_model=BaseResponse[schemas.SmartAlbumOverview])
def read_smart_album_overview(skip: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 4, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Return counts and representative covers for built-in smart albums."""
    from app.core.read_cache import cached_read
    data = cached_read(
        db,
        ("albums_smart_overview", str(current_user.id), skip, limit),
        lambda: crud.get_smart_album_overview(db, owner_id=current_user.id, representative_limit=limit, representative_skip=skip),
        ttl_seconds=30.0,
        owner_id=current_user.id,
        namespace="albums",
    )
    return BaseResponse(data=data)


@router.get("/{album_id}", response_model=BaseResponse[schemas.Album])
def read_album(album_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    db_album = crud.get_album(db, album_id=album_id, user_id=current_user.id)
    if db_album is None:
        return BaseResponse(code=404, msg="Album not found", data=None)

    return BaseResponse.success(_visible_albums(db, [db_album])[0])


@router.delete("/{album_id}", response_model=BaseResponse[schemas.Album])
def delete_album(album_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    # Check ownership first
    db_album = crud.get_album(db, album_id, user_id=current_user.id)
    if not db_album:
        return BaseResponse(code=404, msg="Album not found", data=None)
    
    if db_album.owner_id != current_user.id:
        return BaseResponse(code=403, msg="Not authorized to delete this album", data=None)
        
    db_album = crud.delete_album(db, album_id=album_id)
    if db_album is None:
        return BaseResponse(code=404, msg="Album not found", data=None)
    return BaseResponse(data=db_album)

@router.put("/{album_id}", response_model=BaseResponse[schemas.Album])
async def update_album(album_id: UUID, album: schemas.AlbumUpdate, background_tasks: BackgroundTasks, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    current_album = crud.get_album(db, album_id, user_id=current_user.id)
    if not current_album:
        return BaseResponse(code=404, msg="Album not found", data=None)

    if current_album.owner_id != current_user.id:
        return BaseResponse(code=403, msg="Not authorized to update this album", data=None)

    query_embedding = None
    if current_album.type == 'smart':
        if album.description and album.description != current_album.description:
            query_embedding = await async_get_embedding(album.description, current_user.id, db)

    db_album = crud.update_album(db, album_id=album_id, album=album, query_embedding=query_embedding)
    
    # Trigger async scan for conditional/smart albums
    if db_album.type in ['conditional', 'smart']:
        TaskManager.get_instance().add_task(db, TaskType.SCAN_ALBUM, payload={'album_id': str(db_album.id)}, priority=1, owner_id=current_user.id)
        
    return BaseResponse(data=db_album)

@router.put("/{album_id}/cover", response_model=BaseResponse[schemas.Album])
def set_album_cover(album_id: UUID, payload: dict, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    photo_id = payload.get('photo_id')
    if not photo_id:
        return BaseResponse(code=400, msg="photo_id required", data=None)
    db_album = crud.get_album(db, album_id=album_id, user_id=current_user.id)
    if not db_album:
        return BaseResponse(code=404, msg="Album not found", data=None)
    
    if db_album.owner_id != current_user.id:
        return BaseResponse(code=403, msg="Not authorized to update this album", data=None)

    photo = app.crud.photo.get_photo(db, UUID(str(photo_id)), visible_only=True)
    if not photo:
        return BaseResponse(code=404, msg="Photo not found", data=None)
    # Verify photo ownership if necessary, or assume if user can see photo they can set it?
    # For now, just check album ownership.
    
    db_album.cover_id = photo.id
    db_album.cover = photo
    db.commit()
    db.refresh(db_album)
    return BaseResponse(data=db_album)


@router.post("/{album_id}/photos", response_model=BaseResponse[schemas.Photo])
async def upload_photo(
        album_id: UUID,
        file: UploadFile = File(...),
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user)
):
    # Check album permission
    album = crud.get_album(db, album_id, user_id=current_user.id)
    if not album:
        return BaseResponse(code=404, msg="Album not found", data=None)
    if album.owner_id != current_user.id:
        return BaseResponse(code=403, msg="Not authorized to upload to this album", data=None)

    # Forward to generic handler
    # Note: upload_photo_generic needs to be imported if not available. 
    # It seems it was expected to be available or I need to import it.
    # Assuming it is available or will be imported.
    # Wait, I checked imports and it wasn't there. I should add import.
    # But for now, I update the signature.
    return await upload_photo_generic(
        album_id=album_id,
        file=file,
        db=db,
        current_user=current_user,
    )


@router.get("/{album_id}/photos", response_model=BaseResponse[List[schemas.Photo]])
def read_photos(album_id: UUID, skip: int = 0, limit: int = 100, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    data = app.crud.photo.get_photos(db, album_id=album_id, skip=skip, limit=limit, start_time=start_time, end_time=end_time, user_id=current_user.id)
    return BaseResponse(data=data)


@router.delete("/{album_id}/photos/{photo_id}", response_model=BaseResponse[schemas.Photo])
def delete_photo(album_id: UUID, photo_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    # Check album ownership
    db_album = crud.get_album(db, album_id, user_id=current_user.id)
    if not db_album:
        return BaseResponse(code=404, msg="Album not found", data=None)

    if db_album.owner_id != current_user.id:
        return BaseResponse(code=403, msg="Not authorized to remove photos from this album", data=None)

    # Remove association
    count = crud.batch_update_album_association(db, [photo_id], album_id, 'remove_from_album')
    if count == 0:
        return BaseResponse(code=404, msg="Photo not in album or not found", data=None)

    photo = app.crud.photo.get_photo(db, photo_id, visible_only=True)
    if not photo:
        return BaseResponse(code=404, msg="Photo not found", data=None)
    return BaseResponse(data=photo)
