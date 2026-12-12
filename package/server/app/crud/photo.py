#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
@Time        : 2026/3/8 21:05
@Author      : SiYuan
@Email       : sixyuan044@gmail.com
@File        : server-photo.py
@Description : 
"""
import logging
import os
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from sqlalchemy import func, case
from sqlalchemy.orm import Session, joinedload, selectinload

from app.crud.photo_visibility import visible_photo
from app.crud.album import (
    get_album,
    _build_album_query,
    _update_album_photo_count,
    update_album_photo_counts,
)
from app.crud.cluster import remove_photo_from_clusters, remove_photos_from_clusters
from app.crud.search_vector import get_search_vectors
from app.crud.photo_paths import build_indexed_folder_filter, escape_like, normalized_file_path
from app.db.models import Photo, PhotoMetadata, ImageVector, Album, Face, PhotoTag, ImageDescription, Scene, PhotoDeclutterRecord
from app.db.models.tag import PhotoTagRelation
from app.db.models.album import AlbumPhoto
from app.db.models.photo import FileType, ImageType
from app.schemas import photo as photo_schemas
from app.schemas.metadata import PhotoMetadataUpdate
from app.service import storage
from app.utils.exif import extract_metadata
from app.utils.gps_writeback import WriteBackUnsupported, update_photo_md5, write_gps_to_file
from app.utils.path_validation import validate_target_path


def batch_create_photos(db: Session, photos_data: List[dict], user_id: Optional[UUID] = None, *, commit: bool = True) -> List[UUID]:
    """
    Batch create photos and metadata.
    photos_data: List of dicts containing:
        - photo: PhotoCreate schema
        - metadata: PhotoMetadataCreate schema (optional)
        - photo_id: UUID
        - file_path: str
    Returns the list of photo_ids that were actually inserted (i.e. after the
    file_path dedup filter). Callers that write child rows keyed by photo_id
    (e.g. PhotoColor) or enqueue downstream tasks must scope their work to
    this returned set — deduped photo_ids never make it into the `photos`
    table, so referencing them triggers foreign-key violations.
    """
    if not photos_data:
        return []

    try:
        # 兜底去重：过滤掉数据库中已存在的 (owner_id, file_path)，避免并发扫描
        # 或历史重复任务导致同一文件被多次入库。
        incoming_paths = [item['file_path'] for item in photos_data if item.get('file_path')]
        if incoming_paths:
            existing_query = db.query(Photo.file_path).filter(
                Photo.file_path.in_(incoming_paths)
            )
            if user_id is not None:
                existing_query = existing_query.filter(Photo.owner_id == user_id)
            existing_paths = {row[0] for row in existing_query.all()}

            # 同一批次内也需要去重（比如多个 PROCESS_BASIC 并发时打包了同一文件）
            seen_in_batch = set()
            deduped = []
            for item in photos_data:
                fp = item.get('file_path')
                if not fp:
                    continue
                if fp in existing_paths or fp in seen_in_batch:
                    continue
                seen_in_batch.add(fp)
                deduped.append(item)

            skipped = len(photos_data) - len(deduped)
            if skipped > 0:
                import logging
                logging.info(
                    f"batch_create_photos: skipped {skipped} duplicate file_path(s) for user={user_id}"
                )
            photos_data = deduped

        if not photos_data:
            return []

        photos = []
        metadatas = []

        for item in photos_data:
            p_schema = item['photo']
            m_schema = item.get('metadata')
            photo_id = item['photo_id']
            file_path = item['file_path']

            photo = Photo(
                id=photo_id,
                filename=p_schema.filename,
                photo_time=p_schema.photo_time,
                file_path=file_path,
                file_type=p_schema.file_type,
                size=p_schema.size,
                width=p_schema.width,
                height=p_schema.height,
                duration=p_schema.duration,
                md5=getattr(p_schema, 'md5', None),
                owner_id=user_id
            )
            photos.append(photo)

            if m_schema:
                meta = PhotoMetadata(
                    photo_id=photo_id,
                    exif_info=m_schema.exif_info,
                    # Other fields from schema if any
                )
                metadatas.append(meta)

        from app.service.storage_paths import apply_photo_reference
        for photo in photos:
            apply_photo_reference(photo, db)
        db.bulk_save_objects(photos)
        if metadatas:
            exif_records = [
                m.exif_record
                for m in metadatas
                if m.exif_record is not None and m.exif_record.exif_info is not None
            ]
            db.bulk_save_objects(metadatas + exif_records)

        from app.service.journey_queue import enqueue
        enqueue(db, user_id)
        if commit:
            db.commit()
        else:
            db.flush()

        if user_id:
            from app.crud.album import trigger_conditional_albums_update
            if commit:
                trigger_conditional_albums_update(db, user_id, [p.id for p in photos])
            else:
                trigger_conditional_albums_update(db, user_id, [p.id for p in photos], commit=False)

        return [p.id for p in photos]
    except Exception as e:
        db.rollback()
        raise e


def update_photo_metadata(db: Session, photo_id: UUID, metadata: PhotoMetadataUpdate, user_id: UUID = None):
    db_metadata = get_photo_metadata(db, photo_id, user_id)
    if not db_metadata:
        # Check if photo exists and owned by user before creating metadata
        photo = get_photo(db, photo_id)
        if not photo:
            return None
        if user_id is not None and photo.owner_id != user_id:
            return None

        db_metadata = PhotoMetadata(photo_id=photo_id)
        db.add(db_metadata)

    # GPS 写回开关不落库：它属于本次请求的行为参数，不是元数据字段
    write_to_file = bool(getattr(metadata, 'write_to_file', False))

    update_data = metadata.model_dump(exclude_unset=True, exclude={'write_to_file'})
    for key, value in update_data.items():
        setattr(db_metadata, key, value)

    db.add(db_metadata)
    if {"city", "province", "latitude", "longitude"} & update_data.keys():
        from app.service.journey_queue import enqueue
        photo = get_photo(db, photo_id)
        if photo:
            enqueue(db, photo.owner_id)
    db.commit()
    db.refresh(db_metadata)

    # 数据库更新已提交。写回是尽力而为的附加动作：文件写失败不回滚数据库，
    # 失败原因记入日志并由返回对象的 _write_back 属性带回 API 层统计。
    write_back_status = None
    if write_to_file and update_data.get("latitude") is not None \
            and update_data.get("longitude") is not None:
        write_back_status = _write_gps_back(db, photo_id, user_id,
                                            update_data["latitude"], update_data["longitude"])
        if write_back_status == 'written':
            db.refresh(db_metadata)

    if user_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, user_id, [photo_id])

    if write_back_status is not None:
        # API 层读取该临时属性做分项统计；不进 ORM flush（下划线开头且
        # 不在表字段中，SQLAlchemy 只 flush 映射列）。
        object.__setattr__(db_metadata, '_write_back', write_back_status)
    return db_metadata


def _write_gps_back(db: Session, photo_id: UUID, user_id: UUID, latitude, longitude) -> str:
    """把 GPS 写回原文件并同步 md5。返回 written / skipped / failed 之一。

    数据库位置更新已在调用前提交，本函数任何失败都不回滚它。
    """
    photo = get_photo(db, photo_id)
    if photo is None:
        return 'skipped'
    if user_id is not None and photo.owner_id != user_id:
        return 'skipped'
    try:
        file_path = photo.file_path
    except ValueError:
        import logging
        logging.getLogger(__name__).warning(
            "GPS write-back skipped: storage reference broken for photo %s", photo_id)
        return 'skipped'
    if not file_path or not os.path.exists(file_path):
        return 'skipped'

    import logging
    log = logging.getLogger(__name__)
    try:
        write_gps_to_file(file_path, latitude, longitude)
    except WriteBackUnsupported as e:
        log.info("GPS write-back skipped for %s: %s", photo_id, e)
        return 'skipped'
    except Exception as e:
        log.error("GPS write-back failed for %s: %s", photo_id, e)
        return 'failed'

    if update_photo_md5(db, photo):
        db.commit()
    else:
        log.warning("GPS write-back succeeded but md5 update failed for %s", photo_id)
    return 'written'


def get_photo_metadata(db: Session, photo_id: UUID, user_id: UUID = None):
    query = (
        db.query(PhotoMetadata)
        .options(joinedload(PhotoMetadata.exif_record), joinedload(PhotoMetadata.photo))
        .join(Photo)
        .filter(PhotoMetadata.photo_id == photo_id, visible_photo())
    )
    if user_id is not None:
        query = query.filter(Photo.owner_id == user_id)
    return query.first()


def save_and_create_photo(
    db: Session, file_path: str, file_name: str, album_id: Optional[UUID], photo_id: UUID,
    user_id: UUID = None, backup_key: Optional[str] = None,
    source_photo_time: Optional[datetime] = None, source_md5: Optional[str] = None,
):
    # Determine file type
    ext = os.path.splitext(file_name)[1]
    file_type = FileType.image
    if ext.lower() in ['.mp4', '.mov', '.avi', '.mkv', '.webm']:
        file_type = FileType.video

    # Heavy decoding, thumbnails and metadata run once in PROCESS_BASIC.
    # The upload response acknowledges the durable original, not derived media.
    size = storage.get_file_size(file_path)

    # Create Schema for DB
    photo_create = photo_schemas.PhotoCreate(
        file_type=file_type,
        size=size,
        width=None,
        height=None,
        duration=None,
        filename=file_name,
        photo_time=source_photo_time,
        md5=source_md5,
    )

    db_photo = create_photo(db, photo_create, album_id, file_path, photo_id=photo_id, user_id=user_id, backup_key=backup_key)

    # 预写 PhotoMetadata，避免上传后立刻查询 /metadata 返回 404。
    # 后台 EXTRACT_METADATA 任务走 "先查再插" 逻辑，会 update 而非 insert，不会冲突。
    try:
        existing_meta = db.query(PhotoMetadata).filter(PhotoMetadata.photo_id == photo_id).first()
        if not existing_meta:
            db.add(PhotoMetadata(photo_id=photo_id, exif_info=None))
            db.commit()
    except Exception as e:
        db.rollback()
        import logging as _logging
        _logging.getLogger(__name__).warning(
            f"save_and_create_photo: pre-create PhotoMetadata failed for {photo_id}: {e}"
        )

    return db_photo


def get_photos(db: Session, album_id: UUID, skip: int = 0, limit: int = 100, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None, user_id: UUID = None):
    # Retrieve album details first
    album = get_album(db, album_id, user_id)
    if not album:
        return []

    from app.db.sql import cosine_distance_1d, in_uuid_values, is_sqlite_dialect, is_sqlite_session

    if (
        album.type == 'smart'
        and album.query_embedding is not None
        and is_sqlite_session(db)
    ):
        from app.service.sqlite_vector_cache import sqlite_vector_cache

        user_threshold = album.threshold if album.threshold is not None else 0.25
        dist_threshold = max(0.0, min(1.0, 1.0 - user_threshold))
        ranked = sqlite_vector_cache.rank_ids(
            db,
            album.query_embedding,
            user_id=album.owner_id,
            public_only=True,
            max_distance=dist_threshold,
            strict_less=True,
            zero_distance=1.0,
        )
        ranked_ids = [uid for uid, _ in ranked]
        if not ranked_ids:
            return []
        if start_time or end_time:
            time_q = db.query(Photo.id).filter(
                in_uuid_values(db, Photo.id, ranked_ids),
                Photo.is_deleted == False,
                visible_photo(),
            )
            if album.owner_id is not None:
                time_q = time_q.filter(Photo.owner_id == album.owner_id)
            if start_time:
                time_q = time_q.filter(Photo.photo_time >= start_time)
            if end_time:
                time_q = time_q.filter(Photo.photo_time <= end_time)
            allowed = {row[0] for row in time_q.all()}
            ranked_ids = [uid for uid in ranked_ids if uid in allowed]
        page_ids = ranked_ids[skip:] if limit == 0 else ranked_ids[skip : skip + limit]
        if not page_ids:
            return []
        photos_by_id = {
            photo.id: photo
            for photo in db.query(Photo).filter(in_uuid_values(db, Photo.id, page_ids)).all()
        }
        return [photos_by_id[uid] for uid in page_ids if uid in photos_by_id]

    query = _build_album_query(db, album).filter(visible_photo())

    # Ordering
    mock_sqlite_smart_sort = bool(
        album.type == 'smart'
        and album.query_embedding is not None
        and not is_sqlite_session(db)
        and is_sqlite_dialect(db)
    )
    if album.type == 'smart' and album.query_embedding is not None:
        if not mock_sqlite_smart_sort:
            distance = ImageVector.embedding.cosine_distance(album.query_embedding)
            query = query.order_by(distance)
    else:
        # Default order by time
        query = query.order_by(Photo.photo_time.desc())

    # Common filters (start_time, end_time from args)
    if start_time:
        query = query.filter(Photo.photo_time >= start_time)
    if end_time:
        query = query.filter(Photo.photo_time <= end_time)

    # Optimization for user albums
    if album.type == 'user':
        query = query.options(joinedload(Photo.albums))

    if mock_sqlite_smart_sort:
        rows = query.with_entities(Photo, ImageVector.embedding).all()
        rows.sort(key=lambda row: cosine_distance_1d(row[1], album.query_embedding))
        photos = [row[0] for row in rows]
        return photos[skip:] if limit == 0 else photos[skip:skip + limit]

    if limit == 0:
        return query.offset(skip).all()
    return query.offset(skip).limit(limit).all()


def get_photos_by_time(db: Session, owner_id: UUID, skip: int = 0, limit: int = 100, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None):
    query = db.query(Photo).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo())
    if start_time:
        query = query.filter(Photo.photo_time >= start_time)
    if end_time:
        query = query.filter(Photo.photo_time <= end_time)
    # 按拍摄时间倒序
    query = query.order_by(Photo.photo_time.desc())
    if limit == 0:
        # 不限制数量，返回所有照片
        return query.offset(skip).all()
    return query.offset(skip).limit(limit).all()


def _sorted_by_usage(rows) -> list:
    """选项面板只平铺前若干项，顺序必须对用户有信息量：高频在前，同频按名称稳定排序。"""
    return [name for name, _count in sorted(rows, key=lambda row: (-row[1], row[0]))]


def get_filter_options(db: Session, user_id: UUID):
    from sqlalchemy import false, select, text
    from app.crud.photo_visibility import covering_visible_photo
    from app.db.sql import is_sqlite_session

    if is_sqlite_session(db):
        p_tbl = Photo.__table__.c
        uid_str = str(user_id)
        years_set = {
            int(y)
            for (y,) in db.execute(
                select(func.distinct(func.substr(p_tbl.photo_time, 1, 4))).where(
                    p_tbl.owner_id == user_id,
                    p_tbl.is_deleted == false(),
                    covering_visible_photo(p_tbl),
                    p_tbl.photo_time.isnot(None),
                )
            ).all()
            if y is not None and str(y).strip().lstrip("-").isdigit()
        }

        mm_rows = db.execute(
            text("""
                SELECT DISTINCT pm.make, pm.model
                FROM photo_metadata pm
                CROSS JOIN photos p
                  ON p.id = pm.photo_id
                WHERE (pm.make IS NOT NULL OR pm.model IS NOT NULL)
                  AND p.owner_id = :uid
                  AND p.is_deleted = 0
                  AND p.is_hidden = 0
                  AND p.vault_id IS NULL
            """),
            {"uid": uid_str},
        ).all()
        makes_set = {r[0] for r in mm_rows if r[0]}
        models_set = {r[1] for r in mm_rows if r[1]}

        city_rows = db.execute(
            text("""
                SELECT pm.city, COUNT(*) AS photo_count
                FROM photo_metadata pm
                CROSS JOIN photos p
                  ON p.id = pm.photo_id
                WHERE pm.city IS NOT NULL AND pm.city <> ''
                  AND p.owner_id = :uid
                  AND p.is_deleted = 0
                  AND p.is_hidden = 0
                  AND p.vault_id IS NULL
                GROUP BY pm.city
            """),
            {"uid": uid_str},
        ).all()
        cities = _sorted_by_usage(city_rows)

        # In typical personal/desktop libraries >99% of photos belong to :uid and are visible;
        # excluding the tiny complement set avoids 138k+ 6-column B-tree seeks into photos.
        non_vis_count = int(
            db.execute(
                text("""
                    SELECT COUNT(*) FROM photos
                    WHERE owner_id IS NULL OR owner_id != :uid OR is_deleted != 0 OR is_hidden != 0 OR vault_id IS NOT NULL
                """),
                {"uid": uid_str},
            ).scalar() or 0
        )
        if non_vis_count <= 5000:
            category_rows = db.execute(
                text("""
                    WITH excluded_photos AS MATERIALIZED (
                        SELECT id FROM photos
                        WHERE owner_id IS NULL OR owner_id != :uid OR is_deleted != 0 OR is_hidden != 0 OR vault_id IS NOT NULL
                    )
                    SELECT pt.tag_name, COUNT(*) AS photo_count
                    FROM photo_tags pt
                    CROSS JOIN photo_tag_relations ptr
                      ON ptr.tag_id = pt.id AND ptr.is_deleted = false
                    WHERE pt.is_deleted = 0
                      AND ptr.photo_id NOT IN (SELECT id FROM excluded_photos)
                    GROUP BY pt.tag_name
                """),
                {"uid": uid_str},
            ).all()
        else:
            category_rows = db.execute(
                text("""
                    SELECT pt.tag_name, COUNT(*) AS photo_count
                    FROM photo_tags pt
                    CROSS JOIN photo_tag_relations ptr
                      ON ptr.tag_id = pt.id AND ptr.is_deleted = false
                    CROSS JOIN photos p
                      ON p.id = ptr.photo_id
                    WHERE pt.is_deleted = 0
                      AND (pt.owner_id = :uid OR pt.owner_id IS NULL)
                      AND p.owner_id = :uid
                      AND p.is_deleted = 0
                      AND p.is_hidden = 0
                      AND p.vault_id IS NULL
                    GROUP BY pt.tag_name
                """),
                {"uid": uid_str},
            ).all()
        categories = _sorted_by_usage(category_rows)
    elif isinstance(db, Session):
        p_tbl = Photo.__table__.c
        pm_tbl = PhotoMetadata.__table__.c
        pt_tbl = PhotoTag.__table__.c
        ptr_tbl = PhotoTagRelation.__table__.c

        years_set = {
            int(y)
            for (y,) in db.execute(
                select(func.distinct(func.extract("year", p_tbl.photo_time))).where(
                    p_tbl.owner_id == user_id,
                    p_tbl.is_deleted == false(),
                    visible_photo(p_tbl),
                    p_tbl.photo_time.isnot(None),
                )
            ).all()
            if y is not None
        }

        mm_rows = db.execute(
            select(pm_tbl.make, pm_tbl.model)
            .distinct()
            .select_from(PhotoMetadata.__table__.join(Photo.__table__, p_tbl.id == pm_tbl.photo_id))
            .where(
                (pm_tbl.make.isnot(None)) | (pm_tbl.model.isnot(None)),
                p_tbl.owner_id == user_id,
                p_tbl.is_deleted == false(),
                visible_photo(p_tbl),
            )
        ).all()
        makes_set = {r[0] for r in mm_rows if r[0]}
        models_set = {r[1] for r in mm_rows if r[1]}

        city_rows = db.execute(
            select(pm_tbl.city, func.count().label("photo_count"))
            .select_from(PhotoMetadata.__table__.join(Photo.__table__, p_tbl.id == pm_tbl.photo_id))
            .where(
                pm_tbl.city.isnot(None),
                pm_tbl.city != "",
                p_tbl.owner_id == user_id,
                p_tbl.is_deleted == false(),
                visible_photo(p_tbl),
            )
            .group_by(pm_tbl.city)
        ).all()
        cities = _sorted_by_usage(city_rows)

        category_rows = db.execute(
            select(pt_tbl.tag_name, func.count().label("photo_count"))
            .select_from(
                PhotoTag.__table__
                .join(PhotoTagRelation.__table__, ptr_tbl.tag_id == pt_tbl.id)
                .join(Photo.__table__, p_tbl.id == ptr_tbl.photo_id)
            )
            .where(
                pt_tbl.is_deleted == false(),
                ptr_tbl.is_deleted == false(),
                p_tbl.owner_id == user_id,
                p_tbl.is_deleted == false(),
                visible_photo(p_tbl),
            )
            .group_by(pt_tbl.tag_name)
        ).all()
        categories = _sorted_by_usage(category_rows)
    else:
        # Optimize: Fetch all distinct combinations in a single query.
        # Keep a single .filter(...) call for mock-based unit test compatibility.
        results = db.query(
            func.extract('year', Photo.photo_time).label('year'),
            PhotoMetadata.make,
            PhotoMetadata.model
        ).outerjoin(
            PhotoMetadata, Photo.id == PhotoMetadata.photo_id
        ).filter(
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False),
            visible_photo(),
        ).distinct().all()

        years_set = set()
        makes_set = set()
        models_set = set()

        for r in results:
            if r.year is not None:
                years_set.add(int(r.year))
            if r.make:
                makes_set.add(r.make)
            if r.model:
                models_set.add(r.model)

        # 城市按照片数降序（同名同数再按名称），避免按 Unicode 码位排出的"乱序"。
        city_rows = db.query(
            PhotoMetadata.city, func.count(Photo.id).label('photo_count')
        ).select_from(PhotoMetadata).join(
            Photo, Photo.id == PhotoMetadata.photo_id
        ).filter(
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False), visible_photo(),
            PhotoMetadata.city.isnot(None),
            PhotoMetadata.city != '',
        ).group_by(PhotoMetadata.city).all()
        cities = _sorted_by_usage(city_rows)

        category_rows = db.query(
            PhotoTag.tag_name, func.count(Photo.id).label('photo_count')
        ).select_from(PhotoTag).join(
            PhotoTagRelation, PhotoTagRelation.tag_id == PhotoTag.id
        ).join(
            Photo, Photo.id == PhotoTagRelation.photo_id
        ).filter(
            PhotoTag.is_deleted.is_(False),
            PhotoTagRelation.is_deleted.is_(False),
            Photo.owner_id == user_id,
            Photo.is_deleted.is_(False), visible_photo(),
        ).group_by(PhotoTag.tag_name).all()
        categories = _sorted_by_usage(category_rows)

    # Image Types
    image_types = [t.value for t in ImageType]

    # File Types
    # Panorama is a virtual filter, not a stored file type.
    file_types = [t.value for t in FileType] + ['panorama']

    from app.db.models.face import FaceIdentity
    from app.crud.face import _identity_photo_counts

    if is_sqlite_session(db):
        import json as _json
        uid_str = str(user_id)
        sqlite_person_rows = db.execute(
            text("""
                WITH vis_faces AS (
                    SELECT f.face_identity_id, COUNT(DISTINCT f.photo_id) AS cnt
                    FROM faces f
                    CROSS JOIN photos p ON p.id = f.photo_id
                    WHERE f.face_identity_id IS NOT NULL
                      AND f.is_deleted = false
                      AND p.owner_id = :uid
                      AND p.is_deleted = 0
                      AND p.is_hidden = 0
                      AND p.vault_id IS NULL
                    GROUP BY f.face_identity_id
                )
                SELECT
                    fi.id AS id,
                    fi.identity_name AS identity_name,
                    COALESCE(vf.cnt, 0) AS photo_count,
                    CASE WHEN dp.id IS NOT NULL THEN df.photo_id ELSE NULL END AS photo_id,
                    CASE WHEN dp.id IS NOT NULL THEN df.face_rect ELSE NULL END AS face_rect
                FROM face_identities fi
                LEFT JOIN vis_faces vf ON vf.face_identity_id = fi.id
                LEFT JOIN faces df ON df.id = fi.default_face_id AND df.is_deleted = false
                LEFT JOIN photos dp
                  ON dp.id = df.photo_id
                 AND dp.owner_id = :uid
                 AND dp.is_deleted = 0
                 AND dp.is_hidden = 0
                 AND dp.vault_id IS NULL
                WHERE fi.owner_id = :uid
                  AND fi.is_deleted = 0
                ORDER BY photo_count DESC, fi.identity_name ASC, fi.id ASC
            """),
            {"uid": uid_str},
        ).mappings().all()

        missing_avatar_ids = [
            row["id"]
            for row in sqlite_person_rows
            if row["photo_count"] > 0 and row["photo_id"] is None
        ]
        fallback_avatars = {}
        if missing_avatar_ids:
            placeholders = ", ".join(f":id{i}" for i in range(len(missing_avatar_ids)))
            params = {"uid": uid_str, **{f"id{i}": mid for i, mid in enumerate(missing_avatar_ids)}}
            fb_rows = db.execute(
                text(f"""
                    SELECT face_identity_id, photo_id, face_rect FROM (
                        SELECT
                            f.face_identity_id,
                            f.photo_id,
                            f.face_rect,
                            ROW_NUMBER() OVER (PARTITION BY f.face_identity_id ORDER BY f.id ASC) AS rn
                        FROM faces f
                        CROSS JOIN photos p ON p.id = f.photo_id
                        WHERE f.face_identity_id IN ({placeholders})
                          AND f.is_deleted = false
                          AND p.owner_id = :uid
                          AND p.is_deleted = 0
                          AND p.is_hidden = 0
                          AND p.vault_id IS NULL
                    ) WHERE rn = 1
                """),
                params,
            ).mappings().all()
            fallback_avatars = {r["face_identity_id"]: (r["photo_id"], r["face_rect"]) for r in fb_rows}

        person_options = []
        for row in sqlite_person_rows:
            pid = row["photo_id"]
            frect = row["face_rect"]
            if pid is None and row["id"] in fallback_avatars:
                pid, frect = fallback_avatars[row["id"]]
            if isinstance(frect, str):
                try:
                    frect = _json.loads(frect)
                except Exception:
                    pass
            person_options.append(
                dict(
                    id=str(row["id"]),
                    name=(row["identity_name"] or '').strip() or '未命名',
                    photo_count=int(row["photo_count"] or 0),
                    photo_id=str(pid) if pid else None,
                    face_rect=frect,
                )
            )
    elif isinstance(db, Session):
        uid_str = str(user_id)
        pg_person_rows = db.execute(
            text("""
                WITH vis_faces AS (
                    SELECT f.face_identity_id, COUNT(DISTINCT f.photo_id) AS cnt
                    FROM faces f
                    JOIN photos p ON p.id = f.photo_id
                    WHERE f.face_identity_id IS NOT NULL
                      AND f.is_deleted = false
                      AND p.owner_id = :uid
                      AND p.is_deleted = false
                      AND p.is_public = true
                    GROUP BY f.face_identity_id
                )
                SELECT
                    fi.id AS id,
                    fi.identity_name AS identity_name,
                    COALESCE(vf.cnt, 0) AS photo_count,
                    CASE WHEN dp.id IS NOT NULL THEN df.photo_id ELSE NULL END AS photo_id,
                    CASE WHEN dp.id IS NOT NULL THEN df.face_rect ELSE NULL END AS face_rect
                FROM face_identities fi
                LEFT JOIN vis_faces vf ON vf.face_identity_id = fi.id
                LEFT JOIN faces df ON df.id = fi.default_face_id AND df.is_deleted = false
                LEFT JOIN photos dp
                  ON dp.id = df.photo_id
                 AND dp.owner_id = :uid
                 AND dp.is_deleted = false
                 AND dp.is_public = true
                WHERE fi.owner_id = :uid
                  AND fi.is_deleted = false
                ORDER BY photo_count DESC, fi.identity_name ASC, fi.id ASC
            """),
            {"uid": uid_str},
        ).mappings().all()

        missing_avatar_ids = [
            str(row["id"])
            for row in pg_person_rows
            if row["photo_count"] > 0 and row["photo_id"] is None
        ]
        fallback_avatars = {}
        if missing_avatar_ids:
            placeholders = ", ".join(f":id{i}" for i in range(len(missing_avatar_ids)))
            params = {"uid": uid_str, **{f"id{i}": mid for i, mid in enumerate(missing_avatar_ids)}}
            fb_rows = db.execute(
                text(f"""
                    SELECT DISTINCT ON (f.face_identity_id)
                        f.face_identity_id,
                        f.photo_id,
                        f.face_rect
                    FROM faces f
                    JOIN photos p ON p.id = f.photo_id
                    WHERE f.face_identity_id IN ({placeholders})
                      AND f.is_deleted = false
                      AND p.owner_id = :uid
                      AND p.is_deleted = false
                      AND p.is_public = true
                    ORDER BY f.face_identity_id, f.id ASC
                """),
                params,
            ).mappings().all()
            fallback_avatars = {str(r["face_identity_id"]): (r["photo_id"], r["face_rect"]) for r in fb_rows}

        person_options = []
        for row in pg_person_rows:
            pid = row["photo_id"]
            frect = row["face_rect"]
            row_id_str = str(row["id"])
            if pid is None and row_id_str in fallback_avatars:
                pid, frect = fallback_avatars[row_id_str]
            person_options.append(
                dict(
                    id=row_id_str,
                    name=(row["identity_name"] or '').strip() or '未命名',
                    photo_count=int(row["photo_count"] or 0),
                    photo_id=str(pid) if pid else None,
                    face_rect=frect,
                )
            )
    else:
        counts = _identity_photo_counts(db, owner_id=user_id, active_only=True)
        # Prefer the configured avatar; fall back to another active face if needed.
        avatars = db.query(
            Face.face_identity_id, Face.photo_id, Face.face_rect,
            func.row_number().over(partition_by=Face.face_identity_id, order_by=(
                case((Face.id == FaceIdentity.default_face_id, 0), else_=1), Face.id
            )).label('rank'),
        ).join(Photo, Photo.id == Face.photo_id).join(
            FaceIdentity, FaceIdentity.id == Face.face_identity_id
        ).filter(Photo.owner_id == user_id, Photo.is_deleted.is_(False), visible_photo(),
                 Face.is_deleted.is_(False), FaceIdentity.owner_id == user_id,
                 FaceIdentity.is_deleted.is_(False)).subquery()
        photo_count = func.coalesce(counts.c.count, 0)
        person_rows = db.query(FaceIdentity.id, FaceIdentity.identity_name,
                               photo_count.label('photo_count'), avatars.c.photo_id, avatars.c.face_rect).outerjoin(
            counts, counts.c.face_identity_id == FaceIdentity.id
        ).outerjoin(avatars, (avatars.c.face_identity_id == FaceIdentity.id) & (avatars.c.rank == 1)).filter(
            FaceIdentity.owner_id == user_id, FaceIdentity.is_deleted.is_(False),
        ).order_by(photo_count.desc(), FaceIdentity.identity_name, FaceIdentity.id).all()
        person_options = [dict(id=str(row.id), name=(row.identity_name or '').strip() or '未命名',
                               photo_count=row.photo_count,
                               photo_id=str(row.photo_id) if row.photo_id else None,
                               face_rect=row.face_rect) for row in person_rows]

    return {
        "years": sorted(list(years_set), reverse=True),
        "cities": cities,
        "makes": sorted(list(makes_set)),
        "models": sorted(list(models_set)),
        "image_types": image_types,
        "file_types": file_types,
        "people": [person['id'] for person in person_options],
        "person_options": person_options,
        "categories": categories,
    }


def _build_photo_filter_query(
    db: Session,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    uploaded_after: Optional[datetime] = None,
    uploaded_before: Optional[datetime] = None,
    years: Optional[List[int]] = None,
    city: Optional[str] = None,
    cities: Optional[List[str]] = None,
    scene: Optional[str] = None,
    scenes: Optional[List[str]] = None,
    province: Optional[str] = None,
    provinces: Optional[List[str]] = None,
    country: Optional[str] = None,
    countries: Optional[List[str]] = None,
    make: Optional[str] = None,
    makes: Optional[List[str]] = None,
    model: Optional[str] = None,
    models: Optional[List[str]] = None,
    is_panorama: Optional[bool] = None,
    image_type: Optional[str] = None,
    image_types: Optional[List[str]] = None,
    file_type: Optional[str] = None,
    file_types: Optional[List[str]] = None,
    tag: Optional[str] = None,
    album_id: Optional[UUID] = None,
    album_ids: Optional[List[UUID]] = None,
    face_id: Optional[UUID] = None,
    face_ids: Optional[List[UUID]] = None,
    tag_id: Optional[UUID] = None,
    tag_ids: Optional[List[UUID]] = None,
    lat_min: Optional[float] = None,
    lat_max: Optional[float] = None,
    lng_min: Optional[float] = None,
    lng_max: Optional[float] = None,
    radius: Optional[float] = None,
    center_lat: Optional[float] = None,
    center_lng: Optional[float] = None,
    ids: Optional[List[UUID]] = None,
    order_by: Optional[str] = None,
    folder: Optional[str] = None,
    folder_direct: bool = False,
    folder_roots: Optional[List[str]] = None,
    user_id: UUID = None,
    is_deleted: bool = False,
    search_type: Optional[str] = None,
    search_text: Optional[str] = None,
    people: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    eager_detail: bool = False,
):
    is_real_session = isinstance(db, Session)
    query = db.query(Photo).filter(Photo.is_deleted == is_deleted)
    if not is_deleted:
        query = query.filter(visible_photo())

    if user_id is not None:
        query = query.filter(Photo.owner_id == user_id)

    if search_type or people or categories:
        from app.crud.metadata_search import apply_metadata_search
        query = apply_metadata_search(query, search_type, search_text, cities, people, categories)

    # Filter by IDs if provided
    if ids:
        from app.db.sql import in_uuid_values
        query = query.filter(in_uuid_values(db, Photo.id, ids) if is_real_session else Photo.id.in_(ids))

    # Folder Filter：按文件夹路径匹配。
    # 支持形态：
    #   - 绝对路径（以 / 开头）：按原始路径前缀匹配（兼容旧调用）。
    #   - 相对路径（层级树浏览，如 "旅游/景点"）：匹配任意根目录下该相对路径。
    # folder_direct=True 时只匹配「本层直属」照片（不含更深子目录）。
    from sqlalchemy import or_ as _or
    norm_expr = normalized_file_path()

    if folder and folder.strip():
        indexed_folder = build_indexed_folder_filter(
            db, user_id, folder, folder_direct=folder_direct
        )
        if indexed_folder is not None:
            query = query.filter(indexed_folder)
        else:
            f = folder.strip().replace('\\', '/').rstrip('/')
            esc = escape_like(f)
            if f.startswith('/'):
                base_pat = esc + '/%'
                query = query.filter(norm_expr.like(base_pat, escape='\\'))
                if folder_direct:
                    query = query.filter(~norm_expr.like(esc + '/%/%', escape='\\'))
            else:
                # 相对路径：前面必须紧跟 /（避免 "b旅游" 误命中 "旅游"）
                query = query.filter(norm_expr.like('%/' + esc + '/%', escape='\\'))
                if folder_direct:
                    query = query.filter(~norm_expr.like('%/' + esc + '/%/%', escape='\\'))
    elif folder_direct and folder_roots:
        # 根层直属：浏览模型下每个扫描根都作为一个顶层文件夹，因此归属到任一扫描根
        # 的照片都属于对应根文件夹，根层本身只保留「无法归属到任何扫描根」的孤儿照片。
        for r in folder_roots:
            if not r:
                continue
            rn = r.replace('\\', '/').rstrip('/')
            esc = escape_like(rn)
            query = query.filter(~norm_expr.like(esc + '/%', escape='\\'))

    # 时间范围过滤（Photo 表）
    from app.db.sql import is_sqlite_dialect, year_range_condition

    if search_type == 'date' and years and (start_time or end_time):
        from sqlalchemy import and_, or_
        query = query.filter(or_(
            and_(Photo.photo_time >= (start_time or datetime.min),
                 Photo.photo_time <= (end_time or datetime.max)),
            year_range_condition(Photo.photo_time, years),
        ))
        start_time = end_time = None
        years = None

    if start_time or end_time:
        if not start_time:
            start_time = datetime.min
        if not end_time:
            end_time = datetime.max
        query = query.filter(Photo.photo_time >= start_time, Photo.photo_time <= end_time)

    # 导入时间过滤，与拍摄时间过滤分离，用于“今日新增”等入口。
    if uploaded_after is not None:
        query = query.filter(Photo.upload_time >= uploaded_after)
    if uploaded_before is not None:
        query = query.filter(Photo.upload_time < uploaded_before)

    # Years Filter
    if years:
        query = query.filter(year_range_condition(Photo.photo_time, years))

    # Image Types Filter
    if is_panorama is not None:
        query = query.filter(Photo.panorama_projection.isnot(None) if is_panorama else Photo.panorama_projection.is_(None))

    if image_types:
        query = query.filter(Photo.image_type.in_(image_types))
    elif image_type:
        query = query.filter(Photo.image_type == image_type)

    # File Types Filter
    selected_file_types = file_types or ([file_type] if file_type else [])
    if selected_file_types:
        ordinary_types = [value for value in selected_file_types if value != 'panorama']
        type_conditions = []
        if ordinary_types:
            type_conditions.append(Photo.file_type.in_(ordinary_types))
        if 'panorama' in selected_file_types:
            type_conditions.append(Photo.panorama_projection.isnot(None))
        query = query.filter(_or(*type_conditions))

    # 1-to-many relation filters: use EXISTS semi-joins on real sessions so
    # Photo rows stay unique without a self-join subquery or DISTINCT sort.
    if is_real_session:
        if album_ids:
            query = query.filter(Photo.albums.any(Album.id.in_(album_ids)))
        elif album_id is not None:
            query = query.filter(Photo.albums.any(Album.id == album_id))

        if face_ids:
            query = query.filter(Photo.faces.any(Face.face_identity_id.in_(face_ids)))
        elif face_id is not None:
            query = query.filter(Photo.faces.any(Face.face_identity_id == face_id))

        if tag_ids:
            query = query.filter(Photo.tags.any(PhotoTag.id.in_(tag_ids)))
        elif tag_id is not None:
            query = query.filter(Photo.tags.any(PhotoTag.id == tag_id))

        if tag is not None and tag.strip():
            query = query.filter(Photo.tags.any(PhotoTag.tag_name.ilike(f"%{tag.strip()}%")))
    else:
        needs_distinct = False
        if album_ids:
            query = query.join(Photo.albums).filter(Album.id.in_(album_ids))
            needs_distinct = True
        elif album_id is not None:
            query = query.join(Photo.albums).filter(Album.id == album_id)
            needs_distinct = True

        if face_ids:
            query = query.join(Photo.faces).filter(Face.face_identity_id.in_(face_ids))
            needs_distinct = True
        elif face_id is not None:
            query = query.join(Photo.faces).filter(Face.face_identity_id == face_id)
            needs_distinct = True

        if tag_ids:
            query = query.join(Photo.tags).filter(PhotoTag.id.in_(tag_ids))
            needs_distinct = True
        elif tag_id is not None:
            query = query.join(Photo.tags).filter(PhotoTag.id == tag_id)
            needs_distinct = True

        if tag is not None and tag.strip():
            query = query.join(Photo.tags).filter(PhotoTag.tag_name.ilike(f"%{tag.strip()}%"))
            needs_distinct = True

        if needs_distinct:
            query = query.distinct()

    if search_type == 'location':
        cities = None

    has_metadata_filters = bool(
        (city and city.strip()) or cities or
        (scene and scene.strip()) or scenes or
        province or provinces or country or countries or
        (make and make.strip()) or makes or
        (model and model.strip()) or models or
        lat_min is not None or lat_max is not None or
        lng_min is not None or lng_max is not None or
        (radius is not None and center_lat is not None and center_lng is not None)
    )

    if has_metadata_filters:
        query = query.join(PhotoMetadata) if is_real_session else query.outerjoin(PhotoMetadata)

        # 地理位置与标签过滤（PhotoMetadata 表）
        if cities:
            query = query.filter(PhotoMetadata.city.in_(cities))
        elif city is not None and city.strip():
            query = query.filter(PhotoMetadata.city.ilike(f"%{city.strip()}%"))

        if scenes:
            query = query.filter(PhotoMetadata.scene.has(Scene.name.in_(scenes)))
        elif scene is not None and scene.strip():
            query = query.filter(PhotoMetadata.scene.has(Scene.name.ilike(f"%{scene.strip()}%")))

        if provinces:
            query = query.filter(PhotoMetadata.province.in_(provinces))
        elif province:
            query = query.filter(PhotoMetadata.province.ilike(f"%{province.strip()}%"))

        if countries:
            query = query.filter(PhotoMetadata.country.in_(countries))
        elif country:
            query = query.filter(PhotoMetadata.country.ilike(f"%{country.strip()}%"))

        # Camera Make/Model Filters
        if makes:
            query = query.filter(PhotoMetadata.make.in_(makes))
        elif make and make.strip():
            query = query.filter(PhotoMetadata.make.ilike(f"%{make.strip()}%"))

        if models:
            query = query.filter(PhotoMetadata.model.in_(models))
        elif model and model.strip():
            query = query.filter(PhotoMetadata.model.ilike(f"%{model.strip()}%"))

        if lat_min is not None:
            query = query.filter(PhotoMetadata.latitude >= lat_min)
        if lat_max is not None:
            query = query.filter(PhotoMetadata.latitude <= lat_max)
        if lng_min is not None:
            query = query.filter(PhotoMetadata.longitude >= lng_min)
        if lng_max is not None:
            query = query.filter(PhotoMetadata.longitude <= lng_max)

        if radius is not None and center_lat is not None and center_lng is not None:
            import math
            # Bounding-box pre-filter lets idx_location_lat_lng prune rows before acos().
            lat_delta = abs(float(radius)) / 110.574
            cos_lat = max(abs(math.cos(math.radians(float(center_lat)))), 1e-6)
            lng_delta = min(180.0, abs(float(radius)) / (111.320 * cos_lat))
            query = query.filter(
                PhotoMetadata.latitude.between(float(center_lat) - lat_delta, float(center_lat) + lat_delta),
                PhotoMetadata.longitude.between(float(center_lng) - lng_delta, float(center_lng) + lng_delta),
            )
            cos_val = (
                func.cos(func.radians(PhotoMetadata.latitude)) *
                func.cos(func.radians(center_lat)) *
                func.cos(func.radians(PhotoMetadata.longitude) - func.radians(center_lng)) +
                func.sin(func.radians(PhotoMetadata.latitude)) *
                func.sin(func.radians(center_lat))
            )
            distance_expr = 6371 * func.acos(func.min(1.0, func.max(-1.0, cos_val)) if is_sqlite_dialect(db) else func.least(1.0, func.greatest(-1.0, cos_val)))
            query = query.filter(distance_expr <= radius)

    if order_by == 'quality_score':
        score_order = ImageDescription.quality_score.desc() if is_sqlite_dialect(db) else ImageDescription.quality_score.desc().nulls_last()
        query = query.outerjoin(ImageDescription, Photo.id == ImageDescription.photo_id).order_by(score_order)
    elif order_by == 'memory_score':
        score_order = ImageDescription.memory_score.desc() if is_sqlite_dialect(db) else ImageDescription.memory_score.desc().nulls_last()
        query = query.outerjoin(ImageDescription, Photo.id == ImageDescription.photo_id).order_by(score_order)
    return query


def get_all_photos(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    uploaded_after: Optional[datetime] = None,
    uploaded_before: Optional[datetime] = None,
    years: Optional[List[int]] = None,
    city: Optional[str] = None,
    cities: Optional[List[str]] = None,
    scene: Optional[str] = None,
    scenes: Optional[List[str]] = None,
    province: Optional[str] = None,
    provinces: Optional[List[str]] = None,
    country: Optional[str] = None,
    countries: Optional[List[str]] = None,
    make: Optional[str] = None,
    makes: Optional[List[str]] = None,
    model: Optional[str] = None,
    models: Optional[List[str]] = None,
    is_panorama: Optional[bool] = None,
    image_type: Optional[str] = None,
    image_types: Optional[List[str]] = None,
    file_type: Optional[str] = None,
    file_types: Optional[List[str]] = None,
    tag: Optional[str] = None,
    album_id: Optional[UUID] = None,
    album_ids: Optional[List[UUID]] = None,
    face_id: Optional[UUID] = None,
    face_ids: Optional[List[UUID]] = None,
    tag_id: Optional[UUID] = None,
    tag_ids: Optional[List[UUID]] = None,
    lat_min: Optional[float] = None,
    lat_max: Optional[float] = None,
    lng_min: Optional[float] = None,
    lng_max: Optional[float] = None,
    radius: Optional[float] = None,
    center_lat: Optional[float] = None,
    center_lng: Optional[float] = None,
    ids: Optional[List[UUID]] = None,
    order_by: Optional[str] = None,
    order_dir: Optional[str] = None,
    time_field: str = "photo_time",
    browse_year: Optional[int] = None,
    browse_month: Optional[int] = None,
    folder: Optional[str] = None,
    folder_direct: bool = False,
    folder_roots: Optional[List[str]] = None,
    user_id: UUID = None,
    search_type: Optional[str] = None,
    search_text: Optional[str] = None,
    people: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    eager_detail: bool = False,
):
    query = _build_photo_filter_query(
        db=db,
        search_type=search_type, search_text=search_text, people=people, categories=categories,
        start_time=start_time,
        end_time=end_time,
        uploaded_after=uploaded_after,
        uploaded_before=uploaded_before,
        years=years,
        city=city,
        cities=cities,
        scene=scene,
        scenes=scenes,
        province=province,
        provinces=provinces,
        country=country,
        countries=countries,
        make=make,
        makes=makes,
        model=model,
        models=models,
        is_panorama=is_panorama,
        image_type=image_type,
        image_types=image_types,
        file_type=file_type,
        file_types=file_types,
        tag=tag,
        album_id=album_id,
        album_ids=album_ids,
        face_id=face_id,
        face_ids=face_ids,
        tag_id=tag_id,
        tag_ids=tag_ids,
        lat_min=lat_min,
        lat_max=lat_max,
        lng_min=lng_min,
        lng_max=lng_max,
        radius=radius,
        center_lat=center_lat,
        center_lng=center_lng,
        ids=ids,
        order_by=order_by,
        folder=folder,
        folder_direct=folder_direct,
        folder_roots=folder_roots,
        user_id=user_id
    )

    # Browse buckets are independent of the existing capture-time filters.
    timeline_col = Photo.upload_time if time_field == "upload_time" else Photo.photo_time
    if browse_year == 0:
        query = query.filter(timeline_col.is_(None))
    elif browse_year is not None:
        start = datetime(browse_year, browse_month or 1, 1)
        end = (datetime(browse_year + 1, 1, 1) if not browse_month or browse_month == 12
               else datetime(browse_year, browse_month + 1, 1))
        query = query.filter(timeline_col >= start, timeline_col < end)

    # Eager load albums/detail relationships only when detail serialization needs them;
    # standard timeline/photo list responses do not expose albums and benefit from narrow projection.
    from sqlalchemy.orm import load_only, selectinload
    from app.db.sql import is_sqlite_dialect
    if isinstance(db, Session):
        if eager_detail:
            query = query.options(
                selectinload(Photo.albums),
                selectinload(Photo.metadata_info).selectinload(PhotoMetadata.exif_record),
                selectinload(Photo.image_description),
            )
        else:
            query = query.options(
                load_only(
                    Photo.id,
                    Photo.owner_id,
                    Photo.file_type,
                    Photo.size,
                    Photo.width,
                    Photo.height,
                    Photo.duration,
                    Photo.filename,
                    Photo.photo_time,
                    Photo.upload_time,
                    Photo.md5,
                    Photo.panorama_projection,
                    Photo.panorama_metadata,
                    Photo.panorama_override,
                    Photo.is_deleted,
                    Photo.is_hidden,
                    Photo.vault_id,
                )
            )
    else:
        query = query.options(joinedload(Photo.albums))
    # 排序：name/size/photo_time 在此统一处理（nulls 一律置末）；
    # quality_score/memory_score 已在 _build_photo_filter_query 内排序，此处跳过。
    if order_by == 'filename':
        col, default_dir = Photo.filename, 'asc'
    elif order_by == 'size':
        col, default_dir = Photo.size, 'desc'
    elif order_by == 'upload_time':
        col, default_dir = Photo.upload_time, 'desc'
    elif order_by in (None, 'photo_time'):
        col, default_dir = Photo.photo_time, 'desc'
    else:
        col, default_dir = None, None
    if col is not None:
        direction = order_dir if order_dir in ('asc', 'desc') else default_dir
        if direction == 'asc':
            primary_order = col.asc().nulls_last()
        else:
            # SQLite B-tree indexes naturally place NULLs last in DESC order.
            primary_order = col.desc() if is_sqlite_dialect(db) else col.desc().nulls_last()
        query = query.order_by(
            primary_order,
            Photo.id.desc(),
        )
    return query.offset(skip).limit(limit).all()


def get_timeline_stats(
    db: Session,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    uploaded_after: Optional[datetime] = None,
    uploaded_before: Optional[datetime] = None,
    years: Optional[List[int]] = None,
    city: Optional[str] = None,
    cities: Optional[List[str]] = None,
    scene: Optional[str] = None,
    scenes: Optional[List[str]] = None,
    province: Optional[str] = None,
    provinces: Optional[List[str]] = None,
    country: Optional[str] = None,
    countries: Optional[List[str]] = None,
    make: Optional[str] = None,
    makes: Optional[List[str]] = None,
    model: Optional[str] = None,
    models: Optional[List[str]] = None,
    is_panorama: Optional[bool] = None,
    image_type: Optional[str] = None,
    image_types: Optional[List[str]] = None,
    file_type: Optional[str] = None,
    file_types: Optional[List[str]] = None,
    tag: Optional[str] = None,
    album_id: Optional[UUID] = None,
    album_ids: Optional[List[UUID]] = None,
    face_id: Optional[UUID] = None,
    face_ids: Optional[List[UUID]] = None,
    tag_id: Optional[UUID] = None,
    tag_ids: Optional[List[UUID]] = None,
    lat_min: Optional[float] = None,
    lat_max: Optional[float] = None,
    lng_min: Optional[float] = None,
    lng_max: Optional[float] = None,
    radius: Optional[float] = None,
    center_lat: Optional[float] = None,
    center_lng: Optional[float] = None,
    ids: Optional[List[UUID]] = None,
    folder: Optional[str] = None,
    folder_direct: bool = False,
    folder_roots: Optional[List[str]] = None,
    time_field: str = "photo_time",
    include_covers: bool = False,
    user_id: UUID = None,
    search_type: Optional[str] = None,
    search_text: Optional[str] = None,
    people: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    eager_detail: bool = False,
):
    query = _build_photo_filter_query(
        db=db,
        search_type=search_type, search_text=search_text, people=people, categories=categories,
        start_time=start_time,
        end_time=end_time,
        uploaded_after=uploaded_after,
        uploaded_before=uploaded_before,
        years=years,
        city=city,
        cities=cities,
        scene=scene,
        scenes=scenes,
        province=province,
        provinces=provinces,
        country=country,
        countries=countries,
        make=make,
        makes=makes,
        model=model,
        models=models,
        is_panorama=is_panorama,
        image_type=image_type,
        image_types=image_types,
        file_type=file_type,
        file_types=file_types,
        tag=tag,
        album_id=album_id,
        album_ids=album_ids,
        face_id=face_id,
        face_ids=face_ids,
        tag_id=tag_id,
        tag_ids=tag_ids,
        lat_min=lat_min,
        lat_max=lat_max,
        lng_min=lng_min,
        lng_max=lng_max,
        radius=radius,
        center_lat=center_lat,
        center_lng=center_lng,
        ids=ids,
        folder=folder,
        folder_direct=folder_direct,
        folder_roots=folder_roots,
        user_id=user_id
    )

    timeline_col = Photo.upload_time if time_field == "upload_time" else Photo.photo_time

    # Fast covering-index path on SQLite when no extra filters are active and grouping by photo_time.
    from app.db.sql import is_sqlite_session
    no_extra_filters = not any([
        start_time, end_time, uploaded_after, uploaded_before, years,
        city, cities, scene, scenes, province, provinces, country, countries,
        make, makes, model, models, is_panorama is not None, image_type, image_types,
        file_type, file_types, tag, album_id, album_ids, face_id, face_ids,
        tag_id, tag_ids, lat_min is not None, lat_max is not None,
        lng_min is not None, lng_max is not None, radius is not None,
        ids, folder, folder_direct, search_type, people, categories,
    ])
    if is_sqlite_session(db) and time_field == "photo_time" and user_id is not None and no_extra_filters:
        from sqlalchemy import false, select as sa_select
        from app.crud.photo_visibility import covering_visible_photo
        p_tbl = Photo.__table__.c
        day_prefix = func.substr(p_tbl.photo_time, 1, 10)
        raw_days = db.execute(
            sa_select(
                day_prefix.label('day_str'),
                func.count(p_tbl.id).label('count'),
            )
            .where(p_tbl.owner_id == user_id, p_tbl.is_deleted == false(), covering_visible_photo(p_tbl))
            .group_by(day_prefix)
            .order_by(day_prefix.desc())
        ).all()
        timeline_query = []
        for d_str, cnt in raw_days:
            if not d_str:
                timeline_query.append((None, None, None, cnt))
            else:
                try:
                    timeline_query.append((int(d_str[0:4]), int(d_str[5:7]), int(d_str[8:10]), cnt))
                except (ValueError, TypeError, IndexError):
                    continue
    else:
        # 按年-月-日分组
        # 使用 extract 保证跨数据库兼容性
        timeline_query = query.with_entities(
            func.extract('year', timeline_col).label('year'),
            func.extract('month', timeline_col).label('month'),
            func.extract('day', timeline_col).label('day'),
            func.count(Photo.id).label('count')
        ).group_by(
            func.extract('year', timeline_col),
            func.extract('month', timeline_col),
            func.extract('day', timeline_col)
        ).order_by(
            func.extract('year', timeline_col).desc(),
            func.extract('month', timeline_col).desc(),
            func.extract('day', timeline_col).desc()
        ).all()

    total = sum(count for _, _, _, count in timeline_query)
    if not total:
        return {'total_photos': 0, 'time_range': None, 'months': [], 'timeline': []}

    timeline = []
    min_time = None
    max_time = None
    for y, m, d, c in timeline_query:
        if y is None and include_covers:
            timeline.append({'year': 0, 'month': 0, 'day': 0, 'count': c})
        if y is not None and m is not None and d is not None:
            timeline.append({
                'year': int(y),
                'month': int(m),
                'day': int(d),
                'count': c
            })
            dt = datetime(int(y), int(m), int(d))
            if min_time is None or dt < min_time:
                min_time = dt
            if max_time is None or dt > max_time:
                max_time = dt

    months = []
    if include_covers:
        counts = {}
        for item in timeline:
            key = (item['year'], item['month'])
            counts[key] = counts.get(key, 0) + item['count']

        if isinstance(db, Session) and counts:
            from sqlalchemy import select as sa_select, union_all

            base_q = query.order_by(None)
            month_keys = sorted(counts.keys(), reverse=True)
            representatives = []
            # Each UNION ALL branch picks 1 cover via indexed range + LIMIT 1
            # instead of sorting 100k rows inside a ROW_NUMBER() window.
            for batch_start in range(0, len(month_keys), 60):
                batch_keys = month_keys[batch_start : batch_start + 60]
                arms = []
                for y_val, m_val in batch_keys:
                    if y_val == 0 and m_val == 0:
                        arm_q = base_q.filter(timeline_col.is_(None))
                    else:
                        m_start = datetime(y_val, m_val, 1)
                        m_end = (
                            datetime(y_val + 1, 1, 1)
                            if m_val == 12
                            else datetime(y_val, m_val + 1, 1)
                        )
                        arm_q = base_q.filter(timeline_col >= m_start, timeline_col < m_end)
                    arm_sub = (
                        arm_q.with_entities(
                            Photo.id.label('id'),
                            Photo.owner_id.label('owner_id'),
                            Photo.photo_time.label('photo_time'),
                            Photo.upload_time.label('upload_time'),
                            Photo.width.label('width'),
                            Photo.height.label('height'),
                        )
                        .order_by(timeline_col.desc().nulls_last(), Photo.id.desc())
                        .limit(1)
                        .subquery()
                    )
                    arms.append(sa_select(arm_sub))
                if len(arms) == 1:
                    representatives.extend(db.execute(arms[0]).all())
                else:
                    representatives.extend(db.execute(union_all(*arms)).all())
        else:
            ranked = query.order_by(None).with_entities(
                Photo.id.label('id'), Photo.owner_id.label('owner_id'),
                Photo.photo_time.label('photo_time'), Photo.upload_time.label('upload_time'),
                Photo.width.label('width'), Photo.height.label('height'),
                func.row_number().over(
                    partition_by=[func.extract('year', timeline_col), func.extract('month', timeline_col)],
                    order_by=[timeline_col.desc().nulls_last(), Photo.id.desc()],
                ).label('rank'),
            ).subquery()
            representatives = db.query(ranked).filter(ranked.c.rank == 1).all()

        for row in representatives:
            stamp = row.upload_time if time_field == 'upload_time' else row.photo_time
            year, month = (stamp.year, stamp.month) if stamp else (0, 0)
            months.append({'year': year, 'month': month, 'count': counts[(year, month)],
                           'cover': {'id': row.id, 'owner_id': row.owner_id, 'time': stamp,
                                     'width': row.width, 'height': row.height}})
        months.sort(key=lambda item: (item['year'], item['month']), reverse=True)
    timeline.sort(key=lambda item: (item['year'], item['month'], item['day']), reverse=True)
    return {
        'months': months,
        'total_photos': total,
        'time_range': {
            'start': min_time.isoformat() if min_time else None,
            'end': max_time.isoformat() if max_time else None
        },
        'timeline': timeline
    }


def get_photo(db: Session, photo_id: UUID, include_deleted: bool = False, *, visible_only: bool = False):
    query = db.query(Photo).filter(Photo.id == photo_id)
    if not include_deleted:
        query = query.filter(Photo.is_deleted == False)
    if visible_only:
        query = query.filter(visible_photo())
    return query.first()


def create_photo(db: Session, photo: photo_schemas.PhotoCreate, album_id: Optional[UUID], file_path: str, photo_id: Optional[UUID] = None, user_id: UUID = None, backup_key: Optional[str] = None):
    db_photo = Photo(
        id=photo_id,
        file_path=file_path,
        file_type=photo.file_type,
        size=photo.size,
        width=photo.width,
        height=photo.height,
        duration=photo.duration,
        filename=photo.filename,
        photo_time=photo.photo_time or datetime.now(),
        owner_id=user_id,
        backup_key=backup_key,
        md5=photo.md5,
    )

    if album_id:
        album = get_album(db, album_id, user_id)
        if album:
            db_photo.albums.append(album)
    db.add(db_photo)
    db.commit()
    db.refresh(db_photo)

    if album_id:
        _update_album_photo_count(db, album_id)

    db.commit()

    if user_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, user_id, [db_photo.id])

    return db_photo


import os
def update_photo(db: Session, photo_id: UUID, photo_update: photo_schemas.PhotoUpdate, user_id: UUID = None):
    db_photo = get_photo(db, photo_id)
    if db_photo:
        if user_id is not None and db_photo.owner_id != user_id:
            return None

        file_path = db_photo.file_path

        filename_to_store = photo_update.filename
        if photo_update.modify_original_file and not os.path.exists(file_path):
            raise ValueError("修改原文件失败: 原文件不存在")

        if photo_update.modify_original_file:
            try:
                if photo_update.photo_time is not None:
                    timestamp = photo_update.photo_time.timestamp()
                    os.utime(file_path, (timestamp, timestamp))

                # 修改文件名
                if photo_update.filename is not None and photo_update.filename != db_photo.filename:
                    dirname = os.path.dirname(file_path)
                    _, ext = os.path.splitext(file_path)
                    new_filename = photo_update.filename
                    if not new_filename.lower().endswith(ext.lower()):
                        new_filename += ext
                    
                    new_file_path = os.path.join(dirname, new_filename)
                    validate_target_path(new_file_path)
                    if not os.path.exists(new_file_path):
                        os.rename(file_path, new_file_path)
                        db_photo.file_path = new_file_path
                        # 更新 filename 为带后缀的实际文件名
                        filename_to_store = new_filename
                    else:
                        raise ValueError("目标文件名已存在")
            except (OSError, ValueError) as e:
                db.rollback()
                raise ValueError(f"修改原文件失败: {e}") from e

        if filename_to_store is not None:
            db_photo.filename = filename_to_store
        if photo_update.photo_time is not None:
            db_photo.photo_time = photo_update.photo_time
            from app.service.journey_queue import enqueue
            enqueue(db, db_photo.owner_id)
        db.commit()
        db.refresh(db_photo)
        if user_id:
            from app.crud.album import trigger_conditional_albums_update
            trigger_conditional_albums_update(db, user_id, [photo_id])
    return db_photo


def replace_photo_file(db: Session, db_photo: Photo, new_file_path: str, user_id: UUID):
    old_file_path = db_photo.file_path

    # Delete old file if different from new
    if old_file_path != new_file_path and os.path.exists(old_file_path):
        try:
            os.remove(old_file_path)
        except Exception as e:
            logging.getLogger("app.crud.photo").warning(f"Failed to delete old file {old_file_path}: {e}")

    # Update file path and filename
    new_filename = os.path.basename(new_file_path)
    db_photo.file_path = new_file_path
    db_photo.filename = new_filename

    # Edited pixels no longer share the original spherical coordinate system.
    db_photo.panorama_projection = None
    db_photo.panorama_metadata = None
    db_photo.panorama_detected = None
    db_photo.panorama_override = None

    # Delete old thumbnails and regenerate
    storage.delete_thumbnails(user_id, db_photo.id)
    storage.generate_thumbnail(user_id, new_file_path, db_photo.id)

    # Update dimensions and size
    width, height, _ = storage.get_image_dimensions(new_file_path)
    size = storage.get_file_size(new_file_path)
    if width is not None:
        db_photo.width = width
    if height is not None:
        db_photo.height = height
    if size is not None:
        db_photo.size = size

    db.commit()
    db.refresh(db_photo)

    # Trigger re-processing tasks (face, OCR, description may be stale)
    from app.service.task_manager import TaskManager
    from app.db.models.task import TaskType
    TaskManager.get_instance().add_tasks(db, [
        {'type': TaskType.RECOGNIZE_FACE, 'payload': {'photo_id': str(db_photo.id), 'file_path': new_file_path, 'user_id': str(user_id)}},
        {'type': TaskType.OCR, 'payload': {'photo_id': str(db_photo.id), 'file_path': new_file_path, 'user_id': str(user_id)}},
        {'type': TaskType.VISUAL_DESCRIPTION, 'payload': {'photo_id': str(db_photo.id), 'file_path': new_file_path, 'user_id': str(user_id)}},
    ])

    if user_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, user_id, [db_photo.id])

    return db_photo


def get_photos_by_ids(db: Session, photo_ids: List[UUID], user_id: UUID = None, include_deleted: bool = False):
    query = db.query(Photo).filter(Photo.id.in_(photo_ids))
    if not include_deleted:
        query = query.filter(Photo.is_deleted == False, visible_photo())
    if user_id is not None:
        query = query.filter(Photo.owner_id == user_id)
    return query.all()


def delete_photo(db: Session, photo_id: UUID, is_delete_file = False, user_id: UUID = None):
    db_photo = get_photo(db, photo_id)
    if db_photo:
        if user_id is not None and db_photo.owner_id != user_id:
            return None
        affected_album_ids = [album.id for album in db_photo.albums]
        if is_delete_file:
            storage.delete_file(user_id, db_photo.file_path, db_photo.id, db_photo.file_type == FileType.live_photo)
        else:
            storage.delete_thumbnails(user_id, db_photo.id)
        for album_id in affected_album_ids:
            _update_album_photo_count(db, album_id)
            
        remove_photo_from_clusters(db, db_photo.id)
        
        from app.service.face_appearance_clusters import detach_photo_clusters
        detach_photo_clusters(db, [db_photo.id])
        db.delete(db_photo)
        db.commit()
    return db_photo


def batch_soft_delete_photos(db: Session, photo_ids: List[UUID], user_id: UUID = None):
    query = db.query(Photo).options(joinedload(Photo.albums)).filter(Photo.id.in_(photo_ids))
    if user_id is not None:
        query = query.filter(Photo.owner_id == user_id)
    
    photos = query.all()
    count = len(photos)
    
    from app.service.face_appearance_clusters import detach_photo_clusters
    detach_photo_clusters(db, [photo.id for photo in photos])
    for photo in photos:
        photo.is_deleted = True
        photo.deleted_at = datetime.now()
        
    db.commit()
    
    # Update album counts. Recounting in one batched transaction avoids the
    # commit-per-album fsync storm that made large selections crawl.
    affected_album_ids = set()
    for photo in photos:
        for album in photo.albums:
            affected_album_ids.add(album.id)

    update_album_photo_counts(db, affected_album_ids)
        
    if user_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, user_id, [])
        
    return count

def restore_photos(db: Session, photo_ids: List[UUID], user_id: UUID = None):
    query = db.query(Photo).options(joinedload(Photo.albums)).filter(Photo.id.in_(photo_ids), Photo.is_deleted == True)
    if user_id is not None:
        query = query.filter(Photo.owner_id == user_id)
        
    photos = query.all()
    count = len(photos)
    
    for photo in photos:
        photo.is_deleted = False
        photo.deleted_at = None

    from app.service.tasks.face_cluster import enqueue_cluster_faces
    for owner_id in {photo.owner_id for photo in photos}:
        enqueue_cluster_faces(db, owner_id, commit=False)

    # Restoring a photo discarded by the swipe filter reverses that decision,
    # so the photo can be considered again. Keep decisions are intentionally
    # preserved when a photo happened to be deleted through another workflow.
    restored_ids = [photo.id for photo in photos]
    if restored_ids:
        decision_query = db.query(PhotoDeclutterRecord).filter(
            PhotoDeclutterRecord.photo_id.in_(restored_ids),
            PhotoDeclutterRecord.decision == "delete",
        )
        if user_id is not None:
            decision_query = decision_query.filter(PhotoDeclutterRecord.owner_id == user_id)
        decision_query.delete(synchronize_session=False)
        
    db.commit()
    
    # Update album counts in a single batched transaction (see above).
    affected_album_ids = set()
    for photo in photos:
        for album in photo.albums:
            affected_album_ids.add(album.id)

    update_album_photo_counts(db, affected_album_ids)
        
    if user_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, user_id, [])
        
    return count

def get_recycle_bin_photos(db: Session, user_id: UUID, skip: int = 0, limit: int = 100):
    query = db.query(Photo).filter(Photo.owner_id == user_id, Photo.is_deleted == True)
    query = query.order_by(Photo.deleted_at.desc())
    if limit == 0:
        return query.offset(skip).all()
    return query.offset(skip).limit(limit).all()


def count_recycle_bin_photos(db: Session, user_id: UUID) -> int:
    """Total number of photos sitting in a user's recycle bin.

    The list endpoint is paginated, so the client has no way to tell how much is
    actually in the bin without walking every page. Exposing the count lets the
    UI offer "select all N" / "empty bin" without pre-loading every row.
    """
    from app.db.sql import is_sqlite_session
    if isinstance(db, Session) and is_sqlite_session(db):
        from sqlalchemy import select as sa_select, true as sa_true
        from app.crud.photo_visibility import covering_visible_photo
        p_tbl = Photo.__table__.c
        stmt = sa_select(func.count(p_tbl.id)).where(
            p_tbl.owner_id == user_id,
            p_tbl.is_deleted == sa_true(),
        )
        if db.info.get("public_gallery_read"):
            stmt = stmt.where(covering_visible_photo(p_tbl))
        elif db.info.get("public_gallery"):
            stmt = stmt.where(p_tbl.vault_id.is_(None))
        return int(db.execute(stmt).scalar() or 0)
    return (
        db.query(func.count(Photo.id))
        .filter(Photo.owner_id == user_id, Photo.is_deleted == True)
        .scalar()
    ) or 0


def get_recycle_bin_photo_ids(db: Session, user_id: UUID, limit: Optional[int] = None) -> List[UUID]:
    """Fetch only the ids of a user's recycle-bin photos.

    Used by the "empty recycle bin" flow: ids are two orders of magnitude cheaper
    to load than hydrated ``Photo`` entities, so the purge worker can enumerate
    the whole bin without inflating memory.
    """
    query = (
        db.query(Photo.id)
        .filter(Photo.owner_id == user_id, Photo.is_deleted == True)
        .order_by(Photo.deleted_at.asc())
    )
    if limit is not None and limit > 0:
        query = query.limit(limit)
    return [row[0] for row in query.all()]


# Batch size for the bulk-delete statements. Keeps the `IN (...)` parameter count
# well below SQLite's default SQLITE_MAX_VARIABLE_NUMBER (999 on older builds)
# and bounds how long a single write transaction holds the database lock.
DELETE_CHUNK_SIZE = 200

# Photo files are removed with a small thread pool: os.remove / os.path.exists
# release the GIL, so fanning out turns a long serial stat+unlink walk into
# mostly-parallel I/O. Kept low to avoid thrashing spinning disks / NAS mounts.
_FILE_DELETE_WORKERS = 8


def _reassign_face_identity_defaults(db: Session, photo_ids: List[UUID]) -> None:
    """Re-point ``face_identities.default_face_id`` away from faces about to die.

    The column is ``ON DELETE SET NULL``, so the database would not break — but
    the identity would silently lose its avatar. The original code called
    ``handle_face_deletion_dependency`` once per face (a SELECT + flush each),
    which is the single worst N+1 in the purge path. Here every affected
    identity is resolved with two queries for the whole batch.
    """
    if not photo_ids:
        return

    from app.service.face_appearance_clusters import detach_photo_clusters
    detach_photo_clusters(db, photo_ids)
    doomed_face_ids = [
        row[0] for row in db.query(Face.id).filter(Face.photo_id.in_(photo_ids)).all()
    ]
    if not doomed_face_ids:
        return

    from app.db.models.face import FaceIdentity

    identities = (
        db.query(FaceIdentity)
        .filter(FaceIdentity.default_face_id.in_(doomed_face_ids))
        .all()
    )
    if not identities:
        return

    doomed = set(doomed_face_ids)
    for identity in identities:
        # Pick the newest surviving face of this identity as the new default.
        replacement = (
            db.query(Face.id)
            .filter(
                Face.face_identity_id == identity.id,
                Face.id.notin_(doomed_face_ids),
                Face.is_deleted == False,
            )
            .order_by(Face.create_time.desc())
            .first()
        )
        identity.default_face_id = replacement[0] if replacement else None
        db.add(identity)
    db.flush()


def _remove_photo_files(user_id: Optional[UUID], targets: List[tuple]) -> None:
    """Delete the on-disk payload for already-removed photo rows.

    ``targets`` holds ``(file_path, photo_id, is_live_photo, delete_original)``
    tuples. Failures are swallowed by ``storage`` itself: an orphaned file is a
    much smaller problem than a half-committed purge.
    """
    if not targets:
        return

    def _remove(target):
        file_path, photo_id, is_live_photo, delete_original = target
        if delete_original:
            storage.delete_file(user_id, file_path, photo_id, is_live_photo)
        else:
            storage.delete_thumbnails(user_id, photo_id)

    if len(targets) == 1:
        _remove(targets[0])
        return

    from concurrent.futures import ThreadPoolExecutor

    workers = min(_FILE_DELETE_WORKERS, len(targets))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # list() drains the iterator so exceptions (if any escape storage) surface here.
        list(pool.map(_remove, targets))


def delete_photo_chunk(db: Session, photo_ids: List[UUID]) -> set[UUID]:
    """Delete one batch and return affected albums. The caller owns the transaction."""
    album_ids = {
        row[0]
        for row in db.query(Album.id)
        .join(AlbumPhoto, AlbumPhoto.album_id == Album.id)
        .filter(AlbumPhoto.photo_id.in_(photo_ids))
        .distinct()
        .all()
    }
    _reassign_face_identity_defaults(db, photo_ids)
    remove_photos_from_clusters(db, photo_ids)
    # Foreign keys cascade metadata, faces, vectors, OCR, and photo relations.
    db.query(Photo).filter(Photo.id.in_(photo_ids)).delete(synchronize_session=False)
    return album_ids


def batch_delete_photos_db(
    db: Session,
    photo_ids: List[UUID],
    is_delete_file=False,
    user_id: UUID = None,
    progress_cb=None,
):
    """Permanently delete photos, in bulk.

    Rewritten to be set-based. The previous implementation walked the batch one
    photo at a time and, for each photo, ran a face-dependency SELECT per face,
    two cluster queries, a blocking ``os.remove`` and an ORM ``db.delete()``
    (which lazy-loads ``metadata_info`` / ``faces`` / ``image_description`` /
    ``color_info`` to cascade them in Python). Deleting a few thousand photos
    therefore issued tens of thousands of statements inside one transaction and
    froze every other request behind it.

    Now, per chunk of ``DELETE_CHUNK_SIZE`` photos:

    * only ``(id, file_path, file_type)`` is loaded — no entity hydration;
    * affected album ids come from one ``album_photos`` query;
    * face-identity defaults and cluster counters are fixed set-based;
    * the rows go away with a single ``DELETE ... WHERE id IN (...)`` and the
      child tables are reaped by their ``ON DELETE CASCADE`` constraints
      (``PRAGMA foreign_keys=ON`` is set for SQLite in ``app/db/session.py``);
    * the transaction is committed per chunk, so the write lock is released
      often and concurrent readers/writers keep making progress;
    * file-system removal happens *after* the commit, in parallel.

    ``progress_cb(processed, total)`` is invoked after each chunk so long-running
    callers (the async purge job) can report progress.
    """
    photo_id_list = list(photo_ids or [])
    total = len(photo_id_list)
    if not total:
        return 0

    affected_album_ids = set()
    deleted_count = 0

    for offset in range(0, total, DELETE_CHUNK_SIZE):
        chunk = photo_id_list[offset:offset + DELETE_CHUNK_SIZE]

        # Fetch just the columns needed for file cleanup; ownership is enforced
        # here so the DELETE below can never touch another user's rows.
        row_query = db.query(Photo.id, Photo.file_path, Photo.file_type).filter(
            Photo.id.in_(chunk)
        )
        if user_id is not None:
            row_query = row_query.filter(Photo.owner_id == user_id)
        rows = row_query.all()

        if not rows:
            if progress_cb:
                progress_cb(min(offset + len(chunk), total), total)
            continue

        chunk_ids = [row[0] for row in rows]
        file_targets = [
            (row[1], row[0], row[2] == FileType.live_photo, bool(is_delete_file))
            for row in rows
        ]

        affected_album_ids.update(delete_photo_chunk(db, chunk_ids))
        db.commit()

        deleted_count += len(chunk_ids)

        # Only touch the filesystem once the rows are durably gone, so a crash
        # can never leave a DB row pointing at a deleted file.
        _remove_photo_files(user_id, file_targets)

        if progress_cb:
            progress_cb(min(offset + len(chunk), total), total)

    # One recount pass for every album that lost photos, instead of a
    # commit-per-album inside the delete loop.
    update_album_photo_counts(db, affected_album_ids)

    if user_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, user_id, [])

    return deleted_count


def get_on_this_day_photos(db: Session, user_id: UUID, month: int, day: int, year: int, limit: int = 10):
    """
    获取“那年今日”的照片：
    1. 过滤：同月同日，排除截图，排除当年
    2. 排序：AI 评分 (memory_score + quality_score) -> 当前模型的美好瞬间文本相似度 -> 时间倒序
    3. 去重：去除相似度高的照片，相似照片只返回一张
    """
    import numpy as np

    # 排序 1: AI 评分 (memory_score + quality_score)
    ai_score = func.coalesce(ImageDescription.memory_score, 0) + func.coalesce(ImageDescription.quality_score, 0)
    
    # 在 SQLAlchemy 中查询多列并且包含 list/numpy.ndarray 类型时，.all() 会尝试对结果去重（如果是 tuple 的话）
    # 但如果包含 numpy.ndarray 就会报 unhashable type 错误，所以不能直接 select 两列
    # 这里我们只查询 Photo 对象，然后遍历时通过 photo.image_vector (或手动 join 出来的字段) 获取 embedding
    
    if isinstance(db, Session):
        from datetime import timedelta
        from sqlalchemy import and_, or_
        from app.db.sql import is_sqlite_session

        if is_sqlite_session(db):
            # Two-phase lookup on SQLite: hit expression index ix_photos_visible_owner_month_day
            # (or covering scan on ix_photos_visible_owner_time) to collect matching photo IDs first,
            # avoiding 500+ OR branches from anomalous years and heavy joins over all 78k photos.
            month_day_str = f"{month:02d}-{day:02d}"
            year_str = f"{year:04d}"
            matched_ids = [
                row[0]
                for row in (
                    db.query(Photo.id)
                    .filter(
                        Photo.owner_id == user_id,
                        Photo.is_deleted == False,
                        visible_photo(),
                        Photo.photo_time.isnot(None),
                        func.strftime("%m-%d", Photo.photo_time) == month_day_str,
                        func.strftime("%Y", Photo.photo_time) != year_str,
                        Photo.image_type != ImageType.SCREENSHOT,
                        Photo.file_type != FileType.video,
                    )
                    .all()
                )
            ]
            if not matched_ids:
                return []
            date_filter = [Photo.id.in_(matched_ids)]
        else:
            existing_years = [
                int(row[0])
                for row in (
                    db.query(func.distinct(func.extract("year", Photo.photo_time)))
                    .filter(
                        Photo.owner_id == user_id,
                        Photo.is_deleted == False,
                        visible_photo(),
                        Photo.photo_time.isnot(None),
                    )
                    .all()
                )
                if row[0] is not None and int(row[0]) != year
            ]
            day_ranges = []
            for y_val in sorted(existing_years):
                try:
                    day_start = datetime(y_val, month, day)
                except ValueError:
                    # Skip Feb 29 on non-leap years.
                    continue
                day_ranges.append(
                    and_(
                        Photo.photo_time >= day_start,
                        Photo.photo_time < day_start + timedelta(days=1),
                    )
                )
            if not day_ranges:
                return []
            date_filter = [day_ranges[0] if len(day_ranges) == 1 else or_(*day_ranges)]
    else:
        date_filter = [
            func.extract('month', Photo.photo_time) == month,
            func.extract('day', Photo.photo_time) == day,
            func.extract('year', Photo.photo_time) != year,
        ]

    is_sqlite_matched = isinstance(db, Session) and db.bind is not None and db.bind.dialect.name == "sqlite"
    if is_sqlite_matched:
        # Phase 1 already filtered owner_id, is_deleted, visibility, and media types;
        # querying strictly by primary key IN list prevents SQLite from falling back to a 78k timeline scan.
        photo_query = (
            db.query(Photo)
            .options(
                joinedload(Photo.metadata_info).selectinload(PhotoMetadata.exif_record),
                joinedload(Photo.image_description),
            )
            .outerjoin(ImageDescription)
            .filter(*date_filter)
        )
    else:
        photo_query = db.query(Photo).options(
            joinedload(Photo.metadata_info).selectinload(PhotoMetadata.exif_record),
            joinedload(Photo.image_description),
            # 不能用 joinedload ImageVector，因为我们只想要 embedding 并且上面外连接了，
            # 为了避免 hash 问题，我们直接用外连接然后在后面查询中只选 Photo。
            # 实际上在 Photo 对象上没有直接映射 image_vector，如果有，可以直接加载。
            # 我们修改查询：只选择 Photo 对象，但是保留 outerjoin 以便排序
        ).outerjoin(ImageDescription).outerjoin(ImageVector).filter(
            Photo.owner_id == user_id,
            Photo.is_deleted == False, visible_photo(),
            *date_filter,
            Photo.image_type != ImageType.SCREENSHOT,
            Photo.file_type != FileType.video
        )
    
    # 重新应用排序
    positive_vector = get_search_vectors(db, user_id, keys=('positive_sentiment',)).get('positive_sentiment')
    sqlite_vector_sort = bool(positive_vector and db.bind.dialect.name == "sqlite")
    if positive_vector and not sqlite_vector_sort:
        distance = ImageVector.embedding.cosine_distance(positive_vector)
        photo_query = photo_query.order_by(ai_score.desc(), distance.asc(), Photo.photo_time.desc())
    else:
        photo_query = photo_query.order_by(ai_score.desc(), Photo.photo_time.desc())

    # 获取更多候选照片
    candidates = photo_query.limit(limit * 5).all()

    # 如果需要用到 embedding 进行去重，我们需要额外查询这批照片的 embeddings
    candidate_ids = [photo.id for photo in candidates]
    
    embeddings_map = {}
    if candidate_ids:
        # 只取 photo_id + embedding 两列，避免拉回整行 ORM 对象（含其他大列）
        vector_rows = db.query(
            ImageVector.photo_id, ImageVector.embedding
        ).filter(ImageVector.photo_id.in_(candidate_ids)).all()
        embeddings_map = {pid: emb for pid, emb in vector_rows}

    def cosine_similarity(vec1, vec2):
        v1 = np.array(vec1)
        v2 = np.array(vec2)
        norm1 = np.linalg.norm(v1)
        norm2 = np.linalg.norm(v2)
        if norm1 == 0 or norm2 == 0:
            return 0.0
        return np.dot(v1, v2) / (norm1 * norm2)

    if sqlite_vector_sort:
        # Preserve the PostgreSQL ordering semantics without emitting pgvector's
        # unsupported <=> operator. AI score remains the primary key, followed
        # by positive-sentiment cosine distance and capture time.
        target = positive_vector
        candidates.sort(
            key=lambda photo: (
                -float(
                    (photo.image_description.memory_score or 0)
                    + (photo.image_description.quality_score or 0)
                ) if photo.image_description else 0.0,
                1.0 - cosine_similarity(embeddings_map.get(photo.id), target)
                if embeddings_map.get(photo.id) is not None else 1.0,
                -(photo.photo_time.timestamp() if photo.photo_time else 0.0),
            )
        )

    result_photos = []
    selected_embeddings = []

    for photo in candidates:
        if len(result_photos) >= limit:
            break
            
        embedding = embeddings_map.get(photo.id)
        is_similar = False
        
        if embedding is not None:
            for sel_emb in selected_embeddings:
                if sel_emb is not None:
                    sim = cosine_similarity(embedding, sel_emb)
                    if sim > 0.90:  # 相似度大于0.9认为是相似照片
                        is_similar = True
                        break
        
        if not is_similar:
            result_photos.append(photo)
            selected_embeddings.append(embedding)

    return result_photos

def get_random_photos(db: Session, user_id: UUID, limit: int = 10):
    query = db.query(Photo).options(
        joinedload(Photo.metadata_info).selectinload(PhotoMetadata.exif_record),
        joinedload(Photo.image_description)
    ).filter(Photo.owner_id == user_id, Photo.is_deleted == False, visible_photo())
    query = query.order_by(func.random())
    return query.limit(limit).all()
