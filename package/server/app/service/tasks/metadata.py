from app.service.task_strategy import BaseTaskStrategy, TaskStrategyFactory
from app.db.models.task import TaskType, DEFAULT_PRIORITIES
from typing import List, Dict
import math
import asyncio
import logging
import os
import json
from datetime import datetime
from uuid import UUID
from sqlalchemy.orm import Session
from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.photo import Photo, ImageType, FileType
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.scene import Scene
from app.utils import exif
from app.service import storage
from app.db.models.photo_color import PhotoColor
from app.utils.color import extract_color_info, CURRENT_COLOR_ANALYSIS_VERSION
from app.utils.image_loading import Image
from app.service.disk_budget import budgeted_open
from app.service.tasks.photo_generator import generate_photo_tasks

def determine_image_type(filename: str, width: int, height: int, exif_data: dict,
                         file_type: 'FileType | None' = None) -> ImageType:
    """
    Determine image type based on filename, dimensions, and EXIF data.

    file_type 为视频时直接返回 OTHER：屏录视频的分辨率会命中下面的手机分辨率白名单
    被误判成 SCREENSHOT，而视频元数据里的 Make/Model 也不代表"相机拍摄"这一图片语义。
    """
    if file_type == FileType.video:
        return ImageType.OTHER

    filename_lower = filename.lower()

    # 1. Check for Screenshot
    # Keywords
    screenshot_keywords = ['screenshot', 'qq截图', '屏幕截图']
    if any(keyword in filename_lower for keyword in screenshot_keywords):
        return ImageType.SCREENSHOT

    # Common screen dimensions (width, height) - covering both landscape and portrait
    common_resolutions = {
        # (1920, 1080), (1080, 1920),
        # (2560, 1440), (1440, 2560),
        (1366, 768), (768, 1366),
        # (1280, 720), (720, 1280),
        # (3840, 2160), (2160, 3840), # 4K
        (1440, 900), (900, 1440),
        (1600, 900), (900, 1600),
        (1680, 1050), (1050, 1680),
        (1536, 864), (864, 1536),
        # Mobile common resolutions
        (1170, 2532), (2532, 1170), # iPhone 12/13/14
        (1284, 2778), (2778, 1284), # iPhone 12/13/14 Pro Max
        (1290, 2796), (2796, 1290), # iPhone 14 Pro Max
        (1179, 2556), (2556, 1179), # iPhone 14 Pro
        (1080, 2340), (2340, 1080), # Common Android
        (1080, 2400), (2400, 1080), # Common Android
        (1440, 3088), (3088, 1440), # Samsung Ultra
        (1440, 3200), (3200, 1440),
        (1260, 2800), (2800, 1260),
        (1600, 2560), (2560, 1600)
    }

    if width and height:
        if (width, height) in common_resolutions:
             return ImageType.SCREENSHOT
    # 2. Check for Camera
    if exif_data:
        make = exif_data.get('Make')
        model = exif_data.get('Model')
        if make or model:
            return ImageType.CAMERA
    # 3. Default
    return ImageType.OTHER

def haversine_distance(lat1, lon1, lat2, lon2):
    R = 6371000  # radius of Earth in meters
    phi1, phi2 = math.radians(lat1), math.radians(lat2) 
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    c = 2*math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c

def is_point_in_polygon(lat, lng, polygon):
    """
    Ray casting algorithm. 
    Polygon is list of [lat, lng].
    """
    if not polygon or len(polygon) < 3:
        return False
        
    n = len(polygon)
    inside = False
    p1_lat, p1_lng = polygon[0]
    
    for i in range(n + 1):
        p2_lat, p2_lng = polygon[i % n]
        if lng > min(p1_lng, p2_lng):
            if lng <= max(p1_lng, p2_lng):
                if lat <= max(p1_lat, p2_lat):
                    if p1_lng != p2_lng:
                        xinters = (lng - p1_lng) * (p2_lat - p1_lat) / (p2_lng - p1_lng) + p1_lat
                    if p1_lat == p2_lat or lat <= xinters:
                        inside = not inside
        p1_lat, p1_lng = p2_lat, p2_lng
    return inside

def identify_scene(db: Session, lat: float, lng: float, *, scenes=None):
    # Optimisation: Filter by rough bounding box first?
    # For now, fetch all scenes. If thousands, it's okay-ish for a background task.
    # To optimize, we can select only scenes where lat/lng is within a certain range (e.g. +/- 0.5 deg)
    # But some scenes might be huge.
    
    # Let's try to fetch all scenes with basic info.
    if scenes is None:
        scenes = db.query(Scene).all()
    
    for scene in scenes:
        # Check polygon first
        if scene.polygon:
            try:
                poly = json.loads(scene.polygon) if isinstance(scene.polygon, str) else scene.polygon
                if is_point_in_polygon(lat, lng, poly):
                    return scene.id
            except Exception as e:
                logging.error(f"Error parsing polygon for scene {scene.id}: {e}")
                
        # Check radius if polygon is empty (or as fallback? User said "If polygon empty, check radius")
        elif scene.radius and scene.latitude is not None and scene.longitude is not None:
            dist = haversine_distance(lat, lng, float(scene.latitude), float(scene.longitude))
            if dist <= scene.radius:
                return scene.id
                
    return None

def rebuild_metadata_cpu_job(file_path: str, file_id: UUID):
    try:
        file_name = os.path.basename(file_path)
        # Defaults to extract_location_details=True
        meta = exif.extract_metadata(file_path, file_name)
        return {"success": True, "meta": meta}
    except Exception as e:
        return {"success": False, "error": str(e)}

async def sync_rebuild_metadata_cpu_job(file_path: str, file_id: UUID):
    return await asyncio.to_thread(rebuild_metadata_cpu_job, file_path, file_id)


def extract_task_metadata(data: dict, photo: Photo) -> dict:
    """Reuse the durable basic extraction; legacy/rebuild tasks read the source."""
    raw = data.get('raw_metadata')
    from app.service.storage_paths import portable_enabled
    source = photo.file_path if portable_enabled() else (data.get('file_path') or photo.file_path)
    if data.get('force') or data.get('raw_metadata_version') != 1 or not isinstance(raw, dict):
        return rebuild_metadata_cpu_job(source, photo.id)
    try:
        meta = dict(raw)
        if isinstance(meta.get('exif_info'), str):
            meta['exif_info'] = json.loads(meta['exif_info'])
        if isinstance(meta.get('photo_time'), str):
            meta['photo_time'] = datetime.fromisoformat(meta['photo_time'])
        exif._attach_location_details(meta, meta.get('location'), True)
        return {'success': True, 'meta': meta}
    except (ValueError, TypeError):
        # Incompatible cached values must not make existing tasks unusable.
        return rebuild_metadata_cpu_job(source, photo.id)


_UNSET_COLOR = object()


def _extract_photo_color_info(photo: Photo) -> dict | None:
    """Read thumbnail/preview from disk and compute color palette outside DB write locks."""
    if photo.file_type == FileType.video or not photo.owner_id:
        return None
    try:
        preview = storage.get_available_photo_path(photo.owner_id, photo.id, photo.file_path)
        if preview is None:
            return None
        base, ext = os.path.splitext(preview)
        thumbnail = base + '-thumb' + ext
        if not os.path.exists(thumbnail):
            thumbnail = preview
        with budgeted_open(thumbnail) as source, Image.open(source) as image:
            info = extract_color_info(image)
        if not info.get('dominant_colors'):
            return None
        return info
    except Exception:
        logging.getLogger(__name__).warning('Thumbnail color analysis failed for %s', photo.id, exc_info=True)
        return None


def update_photo_color_from_thumbnail(db: Session, photo: Photo, *, colors=None, force=False, precomputed_color=_UNSET_COLOR) -> None:
    """Prefer the small thumbnail, then preview, then source if generation failed."""
    if photo.file_type == FileType.video or not photo.owner_id:
        return
    record = colors.get(photo.id) if colors is not None else db.query(PhotoColor).filter(PhotoColor.photo_id == photo.id).first()
    if not force and record is not None and record.analysis_version == CURRENT_COLOR_ANALYSIS_VERSION:
        return
    info = _extract_photo_color_info(photo) if precomputed_color is _UNSET_COLOR else precomputed_color
    if not info or not info.get('dominant_colors'):
        return
    if record is None:
        record = PhotoColor(photo_id=photo.id)
        db.add(record)
        if colors is not None:
            colors[photo.id] = record
    for field in ('dominant_colors', 'brightness', 'saturation', 'emotion_hint'):
        setattr(record, field, info.get(field))
    record.analysis_version = CURRENT_COLOR_ANALYSIS_VERSION


_DEFAULT_UPDATE_PHOTO_COLOR = update_photo_color_from_thumbnail


def _extract_metadata_batch(bind, task_data):
    """Own the session in this thread; commit metadata and album changes once."""
    from app.crud.album import trigger_conditional_albums_update
    from app.service.tasks.ai_runtime import AIBatchSession
    # Source reads, geolocation and thumbnail color decoding may touch disk.
    # Finish them before reserving the SQLite writer, and reload current ORM
    # rows in a separate write transaction.
    prepared = {}
    prepared_colors = {}
    can_precompute_color = update_photo_color_from_thumbnail is _DEFAULT_UPDATE_PHOTO_COLOR
    ids = [data['photo_id'] for data in task_data if data.get('photo_id')]
    with Session(bind=bind, expire_on_commit=False, autoflush=False) as db:
        photos = {photo.id: photo for photo in db.query(Photo).filter(Photo.id.in_(ids)).all()}
        existing_colors = (
            {color.photo_id: color for color in db.query(PhotoColor).filter(PhotoColor.photo_id.in_(ids)).all()}
            if can_precompute_color and ids else {}
        )
        for data in task_data:
            photo = photos.get(data.get('photo_id'))
            if not data.get('error') and photo is not None:
                extracted = extract_task_metadata(data, photo)
                prepared[data['task_id']] = extracted
                if can_precompute_color and extracted.get('success'):
                    existing_color = existing_colors.get(photo.id)
                    if data.get('force', False) or existing_color is None or existing_color.analysis_version != CURRENT_COLOR_ANALYSIS_VERSION:
                        prepared_colors[data['task_id']] = _extract_photo_color_info(photo)
    results = []
    with AIBatchSession(bind=bind, expire_on_commit=False, autoflush=False) as db:
        db.begin_write()
        photos = {photo.id: photo for photo in db.query(Photo).filter(Photo.id.in_(ids)).all()}
        metadata = {meta.photo_id: meta for meta in db.query(PhotoMetadata).filter(PhotoMetadata.photo_id.in_(ids)).all()}
        colors = {color.photo_id: color for color in db.query(PhotoColor).filter(PhotoColor.photo_id.in_(ids)).all()}
        scenes = db.query(Scene).all()
        updated_by_owner = {}
        for data in task_data:
            result = {'task_id': data['task_id'], 'task_type': data['task_type'], 'status': 'completed'}
            if data.get('error'):
                result.update(status='failed', error=data['error'])
            elif data.get('photo_id') not in photos:
                result['result'] = {'status': 'skipped', 'reason': 'photo not found' if data.get('photo_id') else 'missing photo_id'}
            else:
                photo = photos[data['photo_id']]
                extracted = prepared.get(data['task_id'])
                if extracted is None:
                    result['result'] = {'status': 'skipped', 'reason': 'photo not found during preparation'}
                    results.append(result)
                    continue
                if not extracted['success']:
                    result.update(status='failed', error=extracted.get('error', 'Metadata extraction failed'))
                else:
                    update_photo_metadata_from_extract(db, photo, extracted['meta'], commit=False,
                                                       metadata_cache=metadata, scenes=scenes)
                    color_kwargs = {'colors': colors, 'force': data.get('force', False)}
                    if data['task_id'] in prepared_colors and update_photo_color_from_thumbnail is _DEFAULT_UPDATE_PHOTO_COLOR:
                        color_kwargs['precomputed_color'] = prepared_colors[data['task_id']]
                    update_photo_color_from_thumbnail(db, photo, **color_kwargs)
                    if photo.owner_id:
                        updated_by_owner.setdefault(photo.owner_id, []).append(photo.id)
                    result['result'] = {'status': 'success'}
            results.append(result)
        db.flush()
        for owner, photo_ids in updated_by_owner.items():
            trigger_conditional_albums_update(db, owner, photo_ids, commit=False)
        db.commit()
    return results

@TaskStrategyFactory.register(TaskType.EXTRACT_METADATA)
class ExtractMetadataStrategy(BaseTaskStrategy):
    @property
    def task_category(self) -> str:
        return 'IO'

    async def process_batch(self, worker, tasks: List[Task], db: Session) -> List[Dict]:
        task_data = []
        results = []
        for task in tasks:
            if (task.payload or {}).get('scope') == 'all' and not task.payload.get('photo_id'):
                result = await RebuildMetadataStrategy().process(worker, task, db)
                results.append({'task_id': task.id, 'task_type': task.type,
                                'status': 'completed', 'result': result})
                continue
            data = {'task_id': task.id, 'task_type': task.type, 'file_path': task.payload.get('file_path'),
                    'force': task.payload.get('force', False),
                    'raw_metadata_version': task.payload.get('raw_metadata_version'),
                    'raw_metadata': task.payload.get('raw_metadata')}
            value = task.payload.get('photo_id')
            try:
                data['photo_id'] = UUID(str(value)) if value else None
            except (ValueError, TypeError):
                data['error'] = 'invalid uuid'
            task_data.append(data)
        if task_data:
            results.extend(await asyncio.to_thread(_extract_metadata_batch, db.get_bind(), task_data))
        return results

    async def process(self, worker, task: Task, db: Session):
        """
        Handle single file metadata extraction (Heavy task: Geolocation etc.)
        """
        if (task.payload or {}).get('scope') == 'all' and not task.payload.get('photo_id'):
            return await RebuildMetadataStrategy().process(worker, task, db)
        photo_id_str = task.payload.get('photo_id')
        if not photo_id_str:
            return {'status': 'skipped', 'reason': 'missing photo_id'}

        # Check if photo still exists
        try:
            photo_id = UUID(photo_id_str)
        except:
            return {'status': 'failed', 'reason': 'invalid uuid'}

        photo = db.query(Photo).filter(Photo.id == photo_id).first()
        if not photo:
             return {'status': 'skipped', 'reason': 'photo not found'}

        file_path = task.payload.get('file_path')
        if not file_path:
            file_path = photo.file_path

        # loop = asyncio.get_running_loop()
        # res = await loop.run_in_executor(
        #     worker.thread_pool,
        #     rebuild_metadata_cpu_job,
        #     file_path,
        #     photo_id
        # )
        # res = rebuild_metadata_cpu_job(file_path,photo_id)
        res = await asyncio.to_thread(extract_task_metadata, dict(task.payload, file_path=file_path), photo)
        if res['success']:
            meta = res['meta']
            update_photo_color_from_thumbnail(db, photo, force=task.payload.get('force', False))
            update_photo_metadata_from_extract(db, photo, meta)
            return {'status': 'success'}
        else:
            raise Exception(res.get('error'))

def update_photo_metadata_from_extract(db: Session, photo: Photo, meta: dict, *, commit=True, metadata_cache=None, scenes=None):
    # Update DB
    db_meta = metadata_cache.get(photo.id) if metadata_cache is not None else db.query(PhotoMetadata).filter(PhotoMetadata.photo_id == photo.id).first()
    if not db_meta:
        db_meta = PhotoMetadata(photo_id=photo.id)
        db.add(db_meta)
        if metadata_cache is not None:
            metadata_cache[photo.id] = db_meta

    if "panorama" in meta:
        from app.utils.panorama import apply_detection
        # Metadata processing is the supported way to refresh panorama detection.
        # Discard legacy manual overrides from the removed viewer controls.
        photo.panorama_override = None
        apply_detection(photo, meta["panorama"])

    # Update fields
    if meta.get("exif_info"):
        exif_dict = meta["exif_info"]
        # Serialize for storage
        # Convert non-serializable objects to string
        def default_serializer(obj):
            if isinstance(obj, (bytes, bytearray)):
                return str(obj)
            return str(obj)

        db_meta.exif_info = json.dumps(exif_dict, default=default_serializer, ensure_ascii=False)

        # Extract Camera Info
        if exif_dict.get('Make'):
            db_meta.make = str(exif_dict.get('Make')).strip().replace('\x00', '')
        if exif_dict.get('Model'):
            db_meta.model = str(exif_dict.get('Model')).strip().replace('\x00', '')
        
        sp = {}
        # FNumber often comes as a ratio, we store string representation
        if exif_dict.get('FNumber'):
            sp['f_number'] = str(exif_dict.get('FNumber'))
        if exif_dict.get('ExposureTime'):
            sp['exposure_time'] = str(exif_dict.get('ExposureTime'))
        if exif_dict.get('ISOSpeedRatings'):
            sp['iso'] = str(exif_dict.get('ISOSpeedRatings'))
        if exif_dict.get('FocalLength'):
            sp['focal_length'] = str(exif_dict.get('FocalLength'))
        if exif_dict.get('FocalLengthIn35mmFilm'):
            sp['focal_length_35mm'] = str(exif_dict.get('FocalLengthIn35mmFilm'))
        # 视频专属参数。shooting_params 是 JSON 列，无需 migration。
        for meta_key, sp_key in (('duration', 'duration'), ('fps', 'fps'),
                                 ('codec', 'codec'), ('rotation', 'rotation')):
            value = meta.get(meta_key)
            if value is not None:
                sp[sp_key] = value
        if sp:
            db_meta.shooting_params = sp

    loc_details = meta.get("location_details", {})
    if loc_details:
        if loc_details.get("longitude"): db_meta.longitude = loc_details.get("longitude")
        if loc_details.get("latitude"): db_meta.latitude = loc_details.get("latitude")
        if loc_details.get("city"): db_meta.city = loc_details.get("city")
        if loc_details.get("district"): db_meta.district = loc_details.get("district")
        if loc_details.get("province"): db_meta.province = loc_details.get("province")
        if loc_details.get("country"): db_meta.country = loc_details.get("country")
        if loc_details.get("address"): db_meta.address = loc_details.get("address")

        # Identify Scene
        if db_meta.latitude is not None and db_meta.longitude is not None:
            try:
                if scenes is None:
                    scene_id = identify_scene(db, float(db_meta.latitude), float(db_meta.longitude))
                else:
                    scene_id = identify_scene(db, float(db_meta.latitude), float(db_meta.longitude), scenes=scenes)
                if scene_id:
                    db_meta.scene_id = scene_id
            except Exception as e:
                logging.error(f"Error identifying scene: {e}")

    if meta.get("photo_time"):
        photo.photo_time = meta["photo_time"]

    # 视频的宽高交由容器解析补齐（含旋转矩阵校正），仅在原值为空时写入，
    # 避免覆盖 PROCESS_BASIC 阶段 cv2 已经拿到的正确尺寸。
    if getattr(photo, 'width', None) is None and meta.get("width"):
        photo.width = meta["width"]
    if getattr(photo, 'height', None) is None and meta.get("height"):
        photo.height = meta["height"]
    if not getattr(photo, 'duration', None) and meta.get("duration"):
        photo.duration = meta["duration"]

    photo.image_type = determine_image_type(
        photo.filename, photo.width, photo.height, meta.get("exif_info", {}),
        getattr(photo, 'file_type', None)
    )

    # Mark as processed
    tasks_status = dict(photo.processed_tasks or {})
    tasks_status['metadata'] = True
    photo.processed_tasks = tasks_status
    db.add(photo)
    from app.service.journey_queue import enqueue
    enqueue(db, photo.owner_id)
    if commit:
        db.commit()
    
    if commit and photo.owner_id:
        from app.crud.album import trigger_conditional_albums_update
        trigger_conditional_albums_update(db, photo.owner_id, [photo.id])

METADATA_REBUILD_FILTER_ALL = 'all'
METADATA_REBUILD_FILTER_EMPTY_ADDRESS = 'empty_address'
METADATA_REBUILD_FILTERS = frozenset({
    METADATA_REBUILD_FILTER_ALL,
    METADATA_REBUILD_FILTER_EMPTY_ADDRESS,
})


def _filter_empty_address(query):
    """只保留地址为空（或尚无元数据记录）的照片，供补充离线地图数据后定向重建。"""
    from sqlalchemy import func, or_

    return query.outerjoin(
        PhotoMetadata, PhotoMetadata.photo_id == Photo.id
    ).filter(
        or_(
            PhotoMetadata.photo_id.is_(None),
            PhotoMetadata.address.is_(None),
            func.trim(PhotoMetadata.address) == '',
        )
    )


@TaskStrategyFactory.register(TaskType.REBUILD_METADATA)
class RebuildMetadataStrategy(BaseTaskStrategy):
    @property
    def task_category(self) -> str:
        return 'IO'

    async def process(self, worker, task: Task, db: Session):
        payload = task.payload or {}
        filter_name = payload.get('filter') or METADATA_REBUILD_FILTER_ALL
        if filter_name not in METADATA_REBUILD_FILTERS:
            raise ValueError(f'Unsupported metadata rebuild filter: {filter_name}')
        generated_count = generate_photo_tasks(
            db, worker, task, task_type=TaskType.EXTRACT_METADATA,
            status_key='metadata', priority=DEFAULT_PRIORITIES[TaskType.EXTRACT_METADATA], include_videos=True,
            query_filter=_filter_empty_address if filter_name == METADATA_REBUILD_FILTER_EMPTY_ADDRESS else None,
        )

        return {
            'processed': 0,
            'generated_tasks': generated_count,
            'message': f'Generated {generated_count} metadata extraction tasks'
        }

def release_resources():
    import reverse_geocoder as rg
    rg.unload()
    logging.info("Reverse geocoder resources released")
