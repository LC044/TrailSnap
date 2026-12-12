import logging
import traceback
import os
import base64
from datetime import datetime
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from pydantic import BaseModel, Field
from uuid import UUID
from pathlib import Path
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session
from sqlalchemy import or_, func, distinct
import aiohttp

import app.crud.photo
from app.db.models import User
from app.dependencies import get_db, BaseResponse
from app.crud import crud_vector
from app.core.config_manager import config_manager
from app.schemas.photo import Photo as PhotoSchema
from app.crud import album as crud_album
from app.api.deps import get_current_user
from app.utils.embedding import async_get_embedding

# DB Models
from app.crud.ocr_search import ocr_matching_photo_ids_clause, ocr_row_filter_clause
from app.db.models.ocr import OCR
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.face import FaceIdentity, Face
from app.db.models.album import Album
from app.crud.photo_visibility import visible_photo
from app.db.models.photo import Photo, FileType
from app.db.models.storage_root import StorageRoot
from app.db.models.tag import PhotoTag
from app.db.models.scene import Scene
from app.db.sql import location_summary

router = APIRouter()

class SearchResult(BaseModel):
    photo: PhotoSchema
    score: float

class SearchSuggestion(BaseModel):
    type: str
    value: str
    label: str

class TextSearchRequest(BaseModel):
    text: str
    limit: int = 20
    skip: int = 0
    threshold: float = 0.2
    type: Optional[str] = None # 'ocr', 'location', 'person', 'album', 'folder', 'filename', 'tag', 'scene'
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None

def _collect_search_suggestions(q: str, db: Session, user: User) -> List[SearchSuggestion]:
    suggestions = []
    limit = 5
    search_term = f"%{q}%"
    is_real_session = isinstance(db, Session)

    # 1. Person Name
    person_q = db.query(distinct(FaceIdentity.identity_name)).filter(
        FaceIdentity.owner_id == user.id, FaceIdentity.identity_name.ilike(search_term)
    )
    if is_real_session:
        person_q = person_q.filter(FaceIdentity.is_deleted.is_(False), FaceIdentity.is_hidden.is_(False))
    persons = person_q.limit(limit).all()
    for p in persons:
        if p[0]:
            suggestions.append(SearchSuggestion(type="person", value=p[0], label=f"Person: {p[0]}"))

    # 2. Location (City, Country, Province, District)
    from app.db.sql import is_sqlite_session
    is_sqlite = is_real_session and is_sqlite_session(db)

    if is_real_session:
        from sqlalchemy import exists as sa_exists, false as sa_false, select as sa_select
        from app.crud.photo_visibility import covering_visible_photo

        p_tbl = Photo.__table__.c
        pm_tbl = PhotoMetadata.__table__.c
        vis_pred = covering_visible_photo(p_tbl) if is_sqlite else visible_photo(p_tbl)
        for field_name, label_prefix, cap in (
            ("city", "City", 20),
            ("country", "Country", 10),
            ("province", "Province", 15),
            ("district", "District", 20),
        ):
            if field_name != "city" and len(suggestions) >= cap:
                continue
            col = getattr(pm_tbl, field_name)
            loc_rows = db.execute(
                sa_select(distinct(col))
                .where(
                    col.ilike(search_term),
                    sa_exists(
                        sa_select(1).where(
                            p_tbl.id == pm_tbl.photo_id,
                            p_tbl.owner_id == user.id,
                            p_tbl.is_deleted == sa_false(),
                            vis_pred,
                        )
                    ),
                )
                .limit(limit)
            ).all()
            for (val,) in loc_rows:
                if val and not any(s.value == val and s.type == "location" for s in suggestions):
                    suggestions.append(SearchSuggestion(type="location", value=val, label=f"{label_prefix}: {val}"))
    else:
        loc_meta = location_summary(db) if is_real_session else PhotoMetadata

        def add_loc_suggestions(field_name: str, label_prefix: str):
            field = getattr(loc_meta, field_name)
            q_loc = (
                db.query(distinct(field))
                .join(Photo, loc_meta.photo_id == Photo.id)
                .filter(Photo.owner_id == user.id)
            )
            if is_real_session:
                q_loc = q_loc.filter(Photo.is_deleted.is_(False), visible_photo())
            res = q_loc.filter(field.ilike(search_term)).limit(limit).all()
            for r in res:
                if r[0] and not any(s.value == r[0] and s.type == "location" for s in suggestions):
                    suggestions.append(SearchSuggestion(type="location", value=r[0], label=f"{label_prefix}: {r[0]}"))

        add_loc_suggestions("city", "City")
        if len(suggestions) < 10:
            add_loc_suggestions("country", "Country")
        if len(suggestions) < 15:
            add_loc_suggestions("province", "Province")
        if len(suggestions) < 20:
            add_loc_suggestions("district", "District")

    # 3. OCR Text
    if is_real_session and (not is_sqlite or len(q) < 3):
        # Avoid `SELECT DISTINCT ... LIMIT 5` over 630k+ OCR rows when no trigram FTS prefilter runs:
        # stop scanning once a small batch of matches is found and deduplicate in Python.
        from sqlalchemy import false as sa_false, select as sa_select
        from app.crud.photo_visibility import covering_visible_photo
        p_table = Photo.__table__
        o_table = OCR.__table__
        p_tbl = p_table.c
        o_tbl = o_table.c
        raw_ocr = db.execute(
            sa_select(o_tbl.text)
            .select_from(o_table.join(p_table, o_tbl.photo_id == p_tbl.id))
            .where(
                p_tbl.owner_id == user.id,
                p_tbl.is_deleted == sa_false(),
                covering_visible_photo(p_tbl) if is_sqlite else visible_photo(p_tbl),
                ocr_row_filter_clause(db, q),
            )
            .limit(40)
        ).all()
        seen_ocr: set[str] = set()
        ocr_texts = []
        for (txt,) in raw_ocr:
            if txt and txt not in seen_ocr:
                seen_ocr.add(txt)
                ocr_texts.append((txt,))
                if len(ocr_texts) >= limit:
                    break
    else:
        ocr_q = (
            db.query(distinct(OCR.text))
            .join(Photo, OCR.photo_id == Photo.id)
            .filter(Photo.owner_id == user.id)
        )
        if is_real_session:
            ocr_q = ocr_q.filter(
                Photo.is_deleted.is_(False),
                visible_photo(),
                ocr_row_filter_clause(db, q),
            )
        else:
            ocr_q = ocr_q.filter(OCR.text.ilike(search_term))
        ocr_texts = ocr_q.limit(limit).all()
    for t in ocr_texts:
        if t[0]:
            display_text = t[0][:30] + "..." if len(t[0]) > 30 else t[0]
            suggestions.append(SearchSuggestion(type="ocr", value=t[0], label=f"Text: {display_text}"))

    # 4. Album Name
    albums = (
        db.query(distinct(Album.name))
        .filter(Album.owner_id == user.id, Album.name.ilike(search_term))
        .limit(limit)
        .all()
    )
    for a in albums:
        if a[0]:
            suggestions.append(SearchSuggestion(type="album", value=a[0], label=f"Album: {a[0]}"))

    # 5. Filename
    if is_real_session:
        from sqlalchemy import false as sa_false, select as sa_select
        from app.crud.photo_visibility import covering_visible_photo
        p_tbl = Photo.__table__.c
        raw_fn = db.execute(
            sa_select(p_tbl.filename)
            .where(
                p_tbl.owner_id == user.id,
                p_tbl.is_deleted == sa_false(),
                covering_visible_photo(p_tbl) if is_sqlite else visible_photo(p_tbl),
                p_tbl.filename.ilike(search_term),
            )
            .limit(30)
        ).all()
        seen_fn: set[str] = set()
        filenames = []
        for (fn,) in raw_fn:
            if fn and fn not in seen_fn:
                seen_fn.add(fn)
                filenames.append((fn,))
                if len(filenames) >= limit:
                    break
    else:
        filename_q = db.query(distinct(Photo.filename)).filter(
            Photo.owner_id == user.id, Photo.filename.ilike(search_term)
        )
        if is_real_session:
            filename_q = filename_q.filter(Photo.is_deleted.is_(False), visible_photo())
        filenames = filename_q.limit(limit).all()
    for f in filenames:
        if f[0]:
            suggestions.append(SearchSuggestion(type="filename", value=f[0], label=f"File: {f[0]}"))

    # 6. Folder (Path)
    found_folders = set()
    if is_real_session:
        from app.service.storage_paths import portable_enabled, resolve_path

        if portable_enabled():
            rel_rows = (
                db.query(Photo.storage_root_id, Photo.storage_relative_path)
                .filter(
                    Photo.owner_id == user.id,
                    Photo.is_deleted.is_(False),
                    visible_photo(),
                    Photo.storage_root_id.is_not(None),
                    Photo.storage_relative_path.ilike(search_term),
                )
                .limit(50)
                .all()
            )
            paths = []
            for root_id, rel_path in rel_rows:
                if not rel_path:
                    continue
                try:
                    paths.append((str(resolve_path(user.id, root_id, rel_path, db)),))
                except Exception:
                    paths.append((rel_path,))
            if len(paths) < 50:
                legacy_rows = (
                    db.query(Photo._file_path)
                    .filter(
                        Photo.owner_id == user.id,
                        Photo.is_deleted.is_(False),
                        visible_photo(),
                        Photo.storage_root_id.is_(None),
                        Photo._file_path.ilike(search_term),
                    )
                    .limit(50 - len(paths))
                    .all()
                )
                paths.extend(legacy_rows)
        elif is_sqlite:
            from sqlalchemy import false as sa_false, select as sa_select
            from app.crud.photo_visibility import covering_visible_photo
            p_tbl = Photo.__table__.c
            paths = db.execute(
                sa_select(p_tbl.file_path)
                .where(
                    p_tbl.owner_id == user.id,
                    p_tbl.is_deleted == sa_false(),
                    covering_visible_photo(p_tbl),
                    p_tbl.file_path.ilike(search_term),
                )
                .limit(60)
            ).all()
        else:
            paths = (
                db.query(distinct(Photo._file_path))
                .filter(
                    Photo.owner_id == user.id,
                    Photo.is_deleted.is_(False),
                    visible_photo(),
                    Photo._file_path.ilike(search_term),
                )
                .limit(50)
                .all()
            )
    else:
        paths = (
            db.query(distinct(Photo.file_path))
            .filter(Photo.owner_id == user.id, Photo.file_path.ilike(search_term))
            .limit(50)
            .all()
        )

    for p in paths:
        if not p[0]:
            continue
        normalized_path = p[0].replace('\\', '/')
        folder_path = os.path.dirname(normalized_path)
        folder_name = os.path.basename(folder_path)
        if q.lower() in folder_path.lower():
            if folder_path not in found_folders:
                found_folders.add(folder_path)
                suggestions.append(SearchSuggestion(type="folder", value=folder_path, label=f"Folder: {folder_name}"))
                if len(found_folders) >= limit:
                    break

    # 7. Tag
    tags = (
        db.query(distinct(PhotoTag.tag_name))
        .filter(or_(PhotoTag.owner_id.is_(None), PhotoTag.owner_id == user.id), PhotoTag.tag_name.ilike(search_term))
        .limit(limit)
        .all()
    )
    for t in tags:
        if t[0]:
            suggestions.append(SearchSuggestion(type="tag", value=t[0], label=f"Tag: {t[0]}"))

    # 8. Scene
    scenes = (
        db.query(distinct(Scene.name))
        .filter(or_(Scene.owner_id == None, Scene.owner_id == user.id), Scene.name.ilike(search_term))
        .limit(limit)
        .all()
    )
    for s in scenes:
        if s[0]:
            suggestions.append(SearchSuggestion(type="scene", value=s[0], label=f"Scene: {s[0]}"))

    return suggestions[:20]


@router.get("/suggestions", response_model=BaseResponse[List[SearchSuggestion]])
async def get_search_suggestions(
    q: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Get search suggestions based on query string.
    """
    try:
        from app.core.read_cache import cached_read
        suggestions = await run_in_threadpool(
            lambda: cached_read(
                db,
                ("search_suggestions", str(user.id), q.strip()),
                lambda: _collect_search_suggestions(q, db, user),
                ttl_seconds=30.0,
                owner_id=user.id,
                namespace="photos",
            )
        )
        return BaseResponse(code=200, msg="获取成功", data=suggestions)
    except Exception as e:
        logging.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


def _build_vector_search_response(db, results, threshold):
    """results: List[Tuple[ImageVector, distance]]; 一次批取 Photo，按 threshold 过滤"""
    items = [(v, 1 - d) for v, d in results if (1 - d) >= threshold]
    if not items:
        return []
    photo_ids = [v.photo_id for v, _ in items]
    photos_map = {
        p.id: p for p in app.crud.photo.get_photos_by_ids(db, photo_ids)
    }
    return [
        SearchResult(photo=photos_map[v.photo_id], score=score)
        for v, score in items
        if v.photo_id in photos_map
    ]


@router.post("/text", response_model=BaseResponse[List[SearchResult]])
async def search_by_text(
    request: TextSearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Search photos by text query using vector similarity.
    """
    try:
        if request.type:
            # Metadata Search (run in threadpool to avoid blocking event loop)
            def _run_metadata_search():
                query = db.query(Photo).filter(
                    Photo.owner_id == user.id, Photo.is_deleted.is_(False), visible_photo()
                )

                if request.start_time:
                    query = query.filter(Photo.photo_time >= request.start_time)
                if request.end_time:
                    query = query.filter(Photo.photo_time <= request.end_time)

                term = f"%{request.text}%"

                if request.type == 'person':
                    query = query.join(Photo.faces).join(Face.identity).filter(FaceIdentity.identity_name.ilike(term))
                elif request.type == 'location':
                    query = query.join(Photo.metadata_info).filter(
                        or_(
                            PhotoMetadata.city.ilike(term),
                            PhotoMetadata.province.ilike(term),
                            PhotoMetadata.country.ilike(term),
                            PhotoMetadata.district.ilike(term),
                            PhotoMetadata.address.ilike(term)
                        )
                    )
                elif request.type == 'ocr':
                    if isinstance(db, Session):
                        query = query.filter(ocr_matching_photo_ids_clause(db, request.text))
                    else:
                        query = query.join(OCR, OCR.photo_id == Photo.id).filter(OCR.text.ilike(term))
                elif request.type == 'album':
                    query = query.join(Photo.albums).filter(Album.name.ilike(term))
                elif request.type == 'filename':
                    query = query.filter(Photo.filename.ilike(term))
                elif request.type == 'folder':
                    query = query.filter(Photo.file_path.ilike(term))
                elif request.type == 'tag':
                    query = query.join(Photo.tags).filter(PhotoTag.tag_name.ilike(term))
                elif request.type == 'scene':
                    query = query.join(Photo.metadata_info).join(Scene).filter(Scene.name.ilike(term))

                photos = query.limit(request.limit).offset(request.skip).all()
                return [SearchResult(photo=p, score=1.0) for p in photos]

            results = await run_in_threadpool(_run_metadata_search)
            return BaseResponse(code=200, msg="搜索成功", data=results)

        else:
            # 1. Get Text Embedding from AI Service
            embedding = await async_get_embedding(request.text, user.id, db)

            # 2. Search Vectors & Format Response in threadpool to avoid blocking event loop
            def _run_text_vector_search():
                results = crud_vector.search_similar_vectors(
                    db, embedding, request.limit, request.skip, user_id=user.id
                )
                return _build_vector_search_response(db, results, request.threshold)

            response = await run_in_threadpool(_run_text_vector_search)
            return BaseResponse(code=200, msg="搜索成功", data=response)

    except HTTPException:
        raise
    except Exception as e:
        logging.info(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

class PhotoSearchRequest(BaseModel):
    photo_id: UUID
    limit: int = Field(default=100, ge=1, le=200)
    threshold: float = Field(default=0.0, ge=-1, le=1)


async def _image_query_embedding(content: bytes, db: Session, user: User):
    # Always encode the query with the active model, including old library photos.
    timeout = aiohttp.ClientTimeout(total=60, connect=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            url = f"{config_manager.get_user_config(user.id, db).ai.ai_api_url.rstrip('/')}/embedding/image"
            async with session.post(url, json={"images": [base64.b64encode(content).decode('ascii')]}) as resp:
                if resp.status != 200:
                    raise HTTPException(status_code=502, detail="图片特征提取失败，请检查 AI 模型是否就绪")
                result = await resp.json()
                if not result or not result[0]:
                    raise HTTPException(status_code=502, detail="AI 服务未返回图片特征")
                return result[0]
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail="无法连接图片特征提取服务，请稍后重试")


@router.post("/photo", response_model=BaseResponse[List[SearchResult]])
async def search_by_photo(
    body: PhotoSearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    photo = db.query(Photo).filter(Photo.id == body.photo_id, Photo.owner_id == user.id,
                                   Photo.is_deleted == False, visible_photo()).first()
    if photo is None:
        raise HTTPException(status_code=404, detail="照片不存在")
    if photo.file_type == FileType.video:
        raise HTTPException(status_code=400, detail="请选择图片进行搜索")
    try:
        content = await run_in_threadpool(Path(photo.file_path).read_bytes)
    except OSError:
        raise HTTPException(status_code=404, detail="照片原文件不可用")
    embedding = await _image_query_embedding(content, db, user)
    def _run_photo_vector_search():
        results = crud_vector.search_similar_vectors(db, embedding, body.limit + 1, user_id=user.id)
        filtered = [row for row in results if row[0].photo_id != body.photo_id][:body.limit]
        return _build_vector_search_response(db, filtered, body.threshold)

    return BaseResponse.success(data=await run_in_threadpool(_run_photo_vector_search), msg="搜索成功")


@router.post("/image", response_model=BaseResponse[List[SearchResult]])
async def search_by_image(
    file: UploadFile = File(...),
    limit: int = Form(100, ge=1, le=200),
    threshold: float = Form(0.0, ge=-1, le=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Search photos by image query using vector similarity.
    """
    if file.content_type and not file.content_type.startswith('image/'):
        raise HTTPException(status_code=400, detail="请选择图片文件")
    content = await file.read(20 * 1024 * 1024 + 1)
    if not content or len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片不能为空且不能超过 20 MB")
    embedding = await _image_query_embedding(content, db, user)
    def _run_image_vector_search():
        results = crud_vector.search_similar_vectors(db, embedding, limit, user_id=user.id)
        return _build_vector_search_response(db, results, threshold)

    return BaseResponse(code=200, msg="搜索成功", data=await run_in_threadpool(_run_image_vector_search))
