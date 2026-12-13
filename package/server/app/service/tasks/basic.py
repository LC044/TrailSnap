from app.service.task_strategy import BaseTaskStrategy, TaskStrategyFactory
from app.db.models.task import TaskType, DEFAULT_PRIORITIES
from typing import List, Dict, Any
import asyncio
import logging
import os
import json
import math
import hashlib
import tempfile
from uuid import UUID, uuid4
from app.utils.image_loading import open_image, Image, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from pillow_heif import register_heif_opener

from app.core.config_manager import config_manager

# Register HEIF opener to enable HEIC/HEIF support in Pillow
register_heif_opener()
from sqlalchemy.orm import Session

from app.db.models.task import Task, TaskStatus, TaskType
from app.db.models.photo import FileType, Photo
from app.db.models.index_log import IndexLog
import app.crud.photo
from app.schemas.metadata import PhotoMetadataCreate
from app.service import storage
from app.utils import exif
from app.utils.hash import calculate_file_md5
from app.schemas import photo as photo_schemas
from app.utils import motion_photo
from app.service.disk_budget import budgeted_open
from contextlib import ExitStack
from app.service.task_runtime import await_owned
from app.service.tasks.photo_generator import generate_photo_tasks


def _json_safe_metadata(metadata):
    """Keep metadata JSON portable to PostgreSQL, including nested floats."""
    def clean(value):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(item) for item in value]
        return value

    result = clean(metadata)
    if "location" in result:
        result["location"] = exif.valid_gps_location(result["location"])
    return json.loads(json.dumps(result, default=str, ensure_ascii=False, allow_nan=False))


def process_basic_cpu_job(file_path: str, file_id: UUID, storage_root: str, user_id: str, image_config=None):
    """
    CPU-intensive task running in a separate process.
    Generates thumbnails and extracts BASIC metadata (no heavy geolocation).

    image_config: 预取的 ImageSettings，用于 _save_thumbnails 时避免再开 DB
    session（原实现会为批中每张图 SessionLocal() 一次，撑爆连接池）。
    """
    image_obj = None
    image_files = ExitStack()
    image_source = None
    md5_hash = None
    try:
        # Initialize storage root cache in this process
        storage.update_storage_root_cache(user_id, storage_root)
        # print(file_path)
        # Open image once if possible to reduce IO
        image_obj = None
        ext = os.path.splitext(file_path)[1].lower()
        if ext in IMAGE_EXTENSIONS:
             # Read the original once, hashing as it is copied. Large images
             # spill to local temporary storage instead of growing RAM unbounded.
             image_source = image_files.enter_context(tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024))
             digest = hashlib.md5()
             with budgeted_open(file_path) as source:
                 for chunk in iter(lambda: source.read(1024 * 1024), b''):
                     digest.update(chunk)
                     image_source.write(chunk)
             md5_hash = digest.hexdigest()
             image_source.seek(0)
             try:
                 image_obj = open_image(image_source, file_path)
             except Exception:
                 # Do not reopen an unsupported/corrupt image repeatedly.
                 raise

        # 2. Extract metadata (BASIC ONLY)
        file_name = os.path.basename(file_path)
        meta = exif.extract_metadata(file_path, file_name, image_obj=image_obj, extract_location_details=False)
        # 视频的宽高/时长已由容器解析（moov/tkhd + mdhd）拿到，直接复用可省掉
        # get_image_dimensions 里那次额外的 cv2.VideoCapture 打开。
        meta_width = meta.get("width")
        meta_height = meta.get("height")
        meta_duration = meta.get("duration")
        if meta.get("exif_info"):
            # Serialize for storage
            # Convert non-serializable objects to string
            def default_serializer(obj):
                if isinstance(obj, (bytes, bytearray)):
                    return str(obj)
                return str(obj)
            meta['exif_info'] = json.dumps(meta["exif_info"], default=default_serializer, ensure_ascii=False)
        # 3. Get dimensions/size
        size = storage.get_file_size(file_path)
        if meta_width and meta_height and meta_duration:
            width, height, duration = meta_width, meta_height, meta_duration
        else:
            width, height, duration = storage.get_image_dimensions(file_path, image_obj=image_obj)
            # cv2 读不到时（未装 opencv / 容器异常）用容器解析结果兜底
            width = width or meta_width
            height = height or meta_height
            duration = duration or meta_duration

        # Metadata and dimensions are captured before JPEG draft mutates size.
        thumb_path = storage.generate_thumbnail(user_id, file_path, file_id, image_obj=image_obj,
                                                config=image_config, allow_source_draft=True)

        # 5. Calculate MD5
        if md5_hash is None:
            md5_hash = calculate_file_md5(file_path)

        # Check for Google Motion Photo and extract video
        # 注意：generate_thumbnail 失败会返回 None，此时不能拿 thumb_path 拼 .mp4 路径
        # （os.path.splitext(None) 会抛 "expected str, bytes or os.PathLike"）。
        is_motion_photo = False
        if ext in ('.jpg', '.jpeg') and thumb_path:
            video_path = motion_photo.extract_video_from_stream(image_source, os.path.splitext(thumb_path)[0] + '.mp4')
            if video_path:
                is_motion_photo = True

        return {
            "success": True,
            "thumb_path": thumb_path,
            "meta": meta,
            "size": size,
            "width": width,
            "height": height,
            "duration": duration,
            "file_name": file_name,
            "photo_create_data": None, # Placeholder
            "is_motion_photo": is_motion_photo,
            "md5_hash": md5_hash,
            "raw_metadata": _json_safe_metadata(meta)
        }
    except Exception as e:
        import traceback
        logging.getLogger(__name__).error(
            f"process_basic_cpu_job failed for {file_path}: {e}\n{traceback.format_exc()}"
        )
        return {
            "success": False,
            "error": str(e)
        }
    finally:
        try:
            if image_obj is not None:
                image_obj.close()
        finally:
            image_files.close()

def process_basic_cpu_batch_job(tasks_data: List[Dict]) -> List[Dict]:
    """
    CPU-intensive task running in a separate process/thread to process a batch of tasks.
    Avoids frequent thread pool switching overhead.
    """
    results = []
    for data in tasks_data:
        file_path = data['file_path']
        file_id = data['file_id']
        storage_root = data['storage_root']
        user_id = data['user_id']
        image_config = data.get('image_config')

        res = process_basic_cpu_job(file_path, file_id, storage_root, user_id, image_config=image_config)
        res['task_id'] = data['task_id']
        results.append(res)
    return results

@TaskStrategyFactory.register(TaskType.PROCESS_BASIC)
class BasicTaskStrategy(BaseTaskStrategy):
    @property
    def task_category(self) -> str:
        return 'CPU'

    async def process(self, worker, task: Task, db: Session) -> Any:
        generated = generate_photo_tasks(
            db, worker, task, task_type=TaskType.PROCESS_BASIC,
            status_key='basic', priority=DEFAULT_PRIORITIES[TaskType.PROCESS_BASIC],
            include_videos=True,
            payload_for_photo=lambda photo: {'is_live_photo': photo.file_type == FileType.live_photo},
        )
        return {'generated_tasks': generated}

    async def process_batch(self, worker, tasks: List[Task], db: Session) -> List[Dict]:
        from app.db.models.photo import Photo

        results = []
        photo_tasks = []
        for task in tasks:
            if (task.payload or {}).get('scope') == 'all' and not task.payload.get('file_path') and not task.payload.get('photo_id'):
                result = await self.process(worker, task, db)
                results.append({'task_id': task.id, 'task_type': task.type,
                                'status': 'completed', 'result': result})
            else:
                photo_tasks.append(task)
        tasks = photo_tasks
        if not tasks:
            return results
        batch_jobs_data = []
        # 按 user_id 预取一次 image_config，避免 _save_thumbnails 在 CPU worker 中
        # 为批内每张图各开一次 SessionLocal 拉 DB（config_manager 内部有 5s LRU
        # 缓存，同一 user_id 实际只查一次 DB）。
        image_config_cache: Dict[str, Any] = {}
        filter_config_cache: Dict[str, Any] = {}
        storage_roots: Dict[str, str] = {}
        paths_by_owner: Dict[str, set] = {}
        for task in tasks:
            owner = task.payload.get('user_id') or (str(task.owner_id) if task.owner_id else None)
            path = task.payload.get('file_path')
            if owner and path:
                paths_by_owner.setdefault(owner, set()).add(path)
        existing_ids = {}
        for owner, paths in paths_by_owner.items():
            rows = db.query(Photo.id, Photo.file_path).filter(
                Photo.owner_id == owner, Photo.file_path.in_(paths)
            ).all()
            existing_ids.update({(owner, path): pid for pid, path in rows})

        for task in tasks:
            file_path = task.payload.get('file_path')
            live_photo_video_path = task.payload.get('live_photo_video_path')
            is_live_photo = task.payload.get('is_live_photo', False)
            user_id = task.payload.get('user_id')
            if not user_id and task.owner_id:
                user_id = str(task.owner_id)
            
            if not file_path or not os.path.exists(file_path):
                results.append({
                    'task_id': task.id,
                    'task_type': task.type,
                    'status': 'completed',
                    'result': {'status': 'skipped', 'reason': 'file not found'}
                })
                continue

            # 若 Photo 已由上传接口预建（payload 带 photo_id）或 DB 已存在同 file_path，
            # 则复用旧 id 并标记 pre_created，跳过 batch_create_photos 避免外键冲突。
            payload_photo_id = task.payload.get('photo_id')
            pre_created_photo_id = None
            if payload_photo_id:
                try:
                    pre_created_photo_id = UUID(payload_photo_id) if not isinstance(payload_photo_id, UUID) else payload_photo_id
                except Exception:
                    pre_created_photo_id = None

            if pre_created_photo_id is None and user_id:
                pre_created_photo_id = existing_ids.get((user_id, file_path))

            photo_id = pre_created_photo_id if pre_created_photo_id else uuid4()
            if user_id not in storage_roots:
                storage_roots[user_id] = storage._get_storage_root(user_id, db)
            storage_root = storage_roots[user_id]

            # 每个 user_id 预取一次 image_config（本批复用），跨线程传纯 pydantic 对象安全
            if user_id not in image_config_cache:
                try:
                    config = config_manager.get_user_config(user_id, db)
                    image_config_cache[user_id] = config.image
                    filter_config_cache[user_id] = config.filter
                except Exception as e:
                    logging.getLogger(__name__).warning(
                        f"BasicTaskStrategy: prefetch image_config failed for user={user_id}: {e}"
                    )
                    image_config_cache[user_id] = None

            batch_jobs_data.append({
                'task_id': task.id,
                'task_type': task.type,
                'file_path': file_path,
                'file_id': photo_id,
                'storage_root': storage_root,
                'user_id': user_id,
                'live_photo_video_path': live_photo_video_path,
                'is_live_photo': is_live_photo,
                'is_pre_created': pre_created_photo_id is not None,
                'image_config': image_config_cache.get(user_id),
            })
            
        if not batch_jobs_data:
            return results

        loop = asyncio.get_running_loop()
        batch_results = await await_owned(loop.run_in_executor(
            worker.thread_pool,
            # worker.process_pool,
            process_basic_cpu_batch_job,
            batch_jobs_data
        ))

        for data, res in zip(batch_jobs_data, batch_results):
            if not res['success']:
                results.append({
                    'task_id': data['task_id'],
                    'task_type': data['task_type'],
                    'status': 'failed',
                    'error': res.get('error', 'Unknown error')
                })
                continue
                
            user_id = data['user_id']
            filter_config = filter_config_cache.get(user_id)
            if filter_config is None:
                filter_config = config_manager.get_user_config(user_id, db).filter
            # Apply the resolution filter when indexing new external files.
            # Uploads already have a photo row, as do photos being rebuilt.
            if not data['is_pre_created'] and filter_config.enable:
                # get_image_dimensions 对损坏图片 / 未装 cv2 的视频 / 不支持的扩展名
                # 会返回 (None, None, None)，且异常被底层裸 except 吞掉。
                # 这里若不守卫，None < int 会抛 TypeError 并拖垮整批任务。
                if res['width'] is None or res['height'] is None:
                    logging.getLogger(__name__).warning(
                        f"BasicTaskStrategy: dimensions unknown for {data['file_path']} "
                        f"(width={res['width']}, height={res['height']}), skip resolution filter"
                    )
                else:
                    if filter_config.min_width > 0 and res['width'] < filter_config.min_width:
                         results.append({'task_id': data['task_id'], 'task_type': data['task_type'], 'status': 'completed', 'result': {'status': 'skipped', 'reason': 'filtered_by_width'}})
                         continue
                    if filter_config.min_height > 0 and res['height'] < filter_config.min_height:
                         results.append({'task_id': data['task_id'], 'task_type': data['task_type'], 'status': 'completed', 'result': {'status': 'skipped', 'reason': 'filtered_by_height'}})
                         continue

            # Construct PhotoCreate data
            meta = res['meta']
            ext = os.path.splitext(res['file_name'])[1]
            file_type = FileType.image
            if ext.lower() in VIDEO_EXTENSIONS:
                file_type = FileType.video
            if data['is_live_photo'] or res.get('is_motion_photo'):
                file_type = FileType.live_photo
                
            photo_create = photo_schemas.PhotoCreate(
                file_type=file_type,
                size=res['size'],
                width=res['width'],
                height=res['height'],
                duration=res['duration'],
                filename=res['file_name'],
                photo_time=meta["photo_time"],
                md5=res.get('md5_hash')
            )

            metadata_create = PhotoMetadataCreate(
                exif_info=meta["exif_info"]
            )

            results.append({
                'task_id': data['task_id'],
                'task_type': data['task_type'],
                'status': 'completed',
                'result': {
                    'photo_create_data': {
                        'photo': photo_create,
                        'metadata': metadata_create,
                        'photo_id': data['file_id'],
                        'file_path': data['file_path'],
                        'user_id': user_id,
                        'raw_metadata': res.get('raw_metadata'),
                        'is_pre_created': data.get('is_pre_created', False),
                    }
                }
            })

        return results

    async def handle_completion(self, worker, items: List[Dict], db: Session) -> None:
        from app.db.models.photo_metadata import PhotoMetadata

        photos_to_create = {}
        pre_created_items = []
        index_logs = []
        processed_photos = {}

        from app.service import gallery_sync
        from app.service.gallery_sync import (
            _DEFAULT_IMPORT_ALLOWED,
            contains_key,
            external_roots,
            lock_user,
            managed_roots,
            path_key,
        )

        use_fast_path_check = gallery_sync.import_allowed is _DEFAULT_IMPORT_ALLOWED
        candidate_paths = {
            item['result']['photo_create_data']['file_path']
            for item in items
            if item['status'] == TaskStatus.COMPLETED
            and 'photo_create_data' in (item.get('result') or {})
            and not item['result']['photo_create_data'].get('is_pre_created')
            and item['result']['photo_create_data'].get('file_path')
        }
        existing_on_disk = {fp: os.path.isfile(fp) for fp in candidate_paths}
        resolved_paths = {fp: path_key(fp) for fp in candidate_paths} if use_fast_path_check else {}

        owners = sorted({str(item['result']['photo_create_data']['user_id']) for item in items
                         if item['status'] == TaskStatus.COMPLETED
                         and 'photo_create_data' in (item.get('result') or {})})
        users = {owner: lock_user(db, owner) for owner in owners}
        allowed_roots_by_owner = (
            {
                owner: [path_key(root) for root in external_roots(user) + managed_roots(user) if root]
                for owner, user in users.items()
            }
            if use_fast_path_check else {}
        )
        task_ids = [item['task_id'] for item in items if item.get('task_id')]
        cancelled = set()
        for offset in range(0, len(task_ids), 500):
            cancelled.update(row[0] for row in db.query(Task.id).filter(
                Task.id.in_(task_ids[offset:offset + 500]), Task.status == TaskStatus.CANCELLED,
            ).all())

        for item in items:
            status = item['status']
            if status == TaskStatus.COMPLETED:
                res = item['result']
                if 'photo_create_data' in res:
                    data = res['photo_create_data']
                    user_id = data.get('user_id')
                    # Removal and import completion share a DB lock. Re-read
                    # current settings after CPU work, never the worker's cache.
                    user = users[str(user_id)]
                    fp = data.get('file_path')
                    is_pre_created = bool(data.get('is_pre_created'))
                    path_allowed = True
                    if not is_pre_created:
                        if use_fast_path_check:
                            resolved_fp = resolved_paths.get(fp) if fp else None
                            path_allowed = bool(resolved_fp) and any(
                                contains_key(root_key, resolved_fp)
                                for root_key in allowed_roots_by_owner[str(user_id)]
                            )
                        else:
                            path_allowed = gallery_sync.import_allowed(user, fp)
                    if (item.get('task_id') in cancelled
                            or (not is_pre_created and
                                (not path_allowed or not existing_on_disk.get(fp, False)))):
                        storage.delete_thumbnails(user_id, data['photo_id'])
                        item['result'] = {'status': 'skipped', 'reason': 'source removed or unavailable'}
                        continue
                    if data.get('is_pre_created'):
                        pre_created_items.append(data)
                    else:
                        if user_id not in photos_to_create:
                            photos_to_create[user_id] = []
                        photos_to_create[user_id].append(data)
                        index_logs.append(IndexLog(action='added', file_path=data['file_path'], photo_id=data['photo_id'], owner_id=user_id))
                        worker.scan_status['added'] += 1
                        worker.scan_status['processed_files'] += 1
                    processed_photos[str(data['photo_id'])] = {
                        'path': data['file_path'],
                        'owner_id': user_id,
                        'file_type': getattr(data.get('photo'), 'file_type', None),
                        'raw_metadata': data.get('raw_metadata'),
                        'metadata': data.get('metadata'),
                        'is_pre_created': data.get('is_pre_created', False),
                    }

        # 分支 A：新增 Photo。batch_create_photos 会按 file_path 去重，
        # 被去重丢弃的 photo_id 不会入 photos 表，后续引用它们写 PhotoColor
        # 或派发下游任务会触发外键违反并连坐回滚，故必须限定在 inserted_ids 内。
        inserted_ids = set()
        if photos_to_create:
            for uid, photos in photos_to_create.items():
                inserted_ids.update(
                    str(pid) for pid in app.crud.photo.batch_create_photos(db, photos, user_id=uid, commit=False)
                )
            db.add_all(index_logs)

        # 分支 B：Photo 已存在，走 "先查再插/更新" 幂等补齐 PhotoMetadata。
        pre_created_ids = [data['photo_id'] for data in pre_created_items]
        existing_photos = {p.id: p for p in db.query(Photo).filter(Photo.id.in_(pre_created_ids)).all()} if pre_created_ids else {}
        existing_metadata = {m.photo_id: m for m in db.query(PhotoMetadata).filter(PhotoMetadata.photo_id.in_(pre_created_ids)).all()} if pre_created_ids else {}
        for data in pre_created_items:
            photo_id = str(data['photo_id'])
            photo_schema = data.get('photo')
            meta_schema = data.get('metadata')
            if data['photo_id'] not in existing_photos:
                continue
            # 手机上传会先创建 Photo，再异步执行 PROCESS_BASIC。Motion Photo
            # 的内嵌视频是在这个阶段才被识别和提取，因此必须把检测结果
            # 回写到预创建记录，否则前端永远只会把它当普通图片。
            try:
                db_photo = existing_photos.get(data['photo_id'])
                if db_photo is not None and photo_schema is not None:
                    if photo_schema.file_type == FileType.live_photo:
                        db_photo.file_type = FileType.live_photo
                    if photo_schema.md5 and not db_photo.md5:
                        db_photo.md5 = photo_schema.md5
                    for field in ('size', 'width', 'height', 'duration'):
                        value = getattr(photo_schema, field, None)
                        if value is not None:
                            setattr(db_photo, field, value)
                    # Uploads are acknowledged before EXIF extraction. Replace
                    # the provisional upload timestamp with the capture time.
                    if photo_schema.photo_time and not (db_photo.processed_tasks or {}).get('metadata'):
                        db_photo.photo_time = photo_schema.photo_time
                    db.add(db_photo)
            except Exception as e:
                logging.getLogger(__name__).warning(
                    f"Failed to refresh pre-created photo {photo_id}: {e}"
                )
            if not meta_schema:
                continue
            try:
                db_meta = existing_metadata.get(data['photo_id'])
                if db_meta is None:
                    db_meta = PhotoMetadata(
                        photo_id=data['photo_id'],
                        exif_info=meta_schema.exif_info,
                    )
                    db.add(db_meta)
                    existing_metadata[data['photo_id']] = db_meta
                elif not db_meta.exif_info and meta_schema.exif_info:
                    # 仅在原为空时补齐，避免覆盖 EXTRACT_METADATA 精修结果
                    db_meta.exif_info = meta_schema.exif_info
                    db.add(db_meta)
            except Exception as e:
                logging.getLogger(__name__).warning(
                    f"Failed to upsert PhotoMetadata for pre-created photo {photo_id}: {e}"
                )

        eligible_ids = set(inserted_ids)
        for data in pre_created_items:
            if data['photo_id'] in existing_photos:
                eligible_ids.add(str(data['photo_id']))

        if not eligible_ids:
            return

        for photo_id, info in processed_photos.items():
            if photo_id not in eligible_ids:
                continue
            file_path = info['path']
            owner_id = info['owner_id']

            db_photo = db.get(Photo, UUID(photo_id))
            if db_photo is not None:
                db_photo.processed_tasks = dict(db_photo.processed_tasks or {}, basic=True)
            if info.get("raw_metadata") is not None and "panorama" in info["raw_metadata"]:
                from app.utils.panorama import apply_detection
                if db_photo is not None:
                    apply_detection(db_photo, info["raw_metadata"]["panorama"])

            # 1. Metadata Task
            payload = {'file_path': file_path, 'photo_id': photo_id}
            if info.get('raw_metadata') is not None:
                # Persist the complete extraction across restarts and retries.
                payload['raw_metadata_version'] = 1
                payload['raw_metadata'] = _json_safe_metadata(info['raw_metadata'])
            db.add(Task(type=TaskType.EXTRACT_METADATA, payload=payload, priority=DEFAULT_PRIORITIES[TaskType.EXTRACT_METADATA], status=TaskStatus.PENDING, owner_id=owner_id))
            effective_file_type = getattr(db_photo, 'file_type', None)
            if not isinstance(effective_file_type, FileType):
                effective_file_type = info.get('file_type')
            if effective_file_type == FileType.video:
                continue
            # 2. Face Recognition Task
            db.add(Task(type=TaskType.RECOGNIZE_FACE, payload={'file_path': file_path, 'photo_id': photo_id}, priority=DEFAULT_PRIORITIES[TaskType.RECOGNIZE_FACE], status=TaskStatus.PENDING, owner_id=owner_id))
            # 3. OCR Task
            db.add(Task(type=TaskType.OCR, payload={'file_path': file_path, 'photo_id': photo_id}, priority=DEFAULT_PRIORITIES[TaskType.OCR], status=TaskStatus.PENDING, owner_id=owner_id))
            # 4. Classification Task
            db.add(Task(type=TaskType.CLASSIFY_IMAGE, payload={'file_path': file_path, 'photo_id': photo_id}, priority=DEFAULT_PRIORITIES[TaskType.CLASSIFY_IMAGE], status=TaskStatus.PENDING, owner_id=owner_id))
            # 5. Ticket Recognition Task
            # db.add(Task(type=TaskType.RECOGNIZE_TICKET, payload={'file_path': file_path, 'photo_id': photo_id}, priority=DEFAULT_PRIORITIES.get(TaskType.RECOGNIZE_TICKET, 2), status=TaskStatus.PENDING, owner_id=owner_id))
            # 6. Visual Description Task
            db.add(Task(type=TaskType.VISUAL_DESCRIPTION, payload={'file_path': file_path, 'photo_id': photo_id}, priority=DEFAULT_PRIORITIES[TaskType.VISUAL_DESCRIPTION], status=TaskStatus.PENDING, owner_id=owner_id))
            # 7. Embedding Generation Task
            db.add(Task(type=TaskType.IMAGE_EMBEDDING, payload={'file_path': file_path, 'photo_id': photo_id}, priority=DEFAULT_PRIORITIES[TaskType.IMAGE_EMBEDDING], status=TaskStatus.PENDING, owner_id=owner_id))

def release_resources():
    pass
