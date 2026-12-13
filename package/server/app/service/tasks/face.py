from app.service.ai_model_state import ai_response_error, inference_timeout_error, iter_b64_batch_slices
from app.service.disk_budget import disk_budget
from app.service.task_strategy import BaseTaskStrategy, TaskStrategyFactory
from app.db.models.task import TaskType
from typing import List, Dict
import logging
import math
import aiohttp
from aiohttp import FormData
from sqlalchemy.orm import Session
from app.db.models.task import Task, TaskType
from app.db.models.photo import Photo, FileType
from app.db.models.face import Face
from app.service.face_cluster import FaceClusterService, crud_face
from app.service.tasks.face_cluster import enqueue_cluster_faces
from typing import Dict, Any, List
from app.core.config_manager import config_manager
from app.service import storage
from app.service.tasks.photo_generator import generate_photo_tasks

logger = logging.getLogger(__name__)


def _validate_face_embeddings(faces, threshold):
    """Validate accepted detections before replacing any existing faces."""
    for face in faces:
        if face.get('det_score') < threshold:
            continue
        embedding = face.get('embedding')
        if embedding is None:
            continue
        try:
            valid = (len(embedding) == 512
                     and all(math.isfinite(float(value)) for value in embedding)
                     and any(float(value) != 0 for value in embedding))
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            raise ValueError('AI 返回了无效的人脸特征，请检查人脸模型或推理后端后重试')

@TaskStrategyFactory.register(TaskType.RECOGNIZE_FACE)
class RecognizeFaceStrategy(BaseTaskStrategy):
    @property
    def task_category(self) -> str:
        return 'AI'

    @property
    def resource_key(self) -> str:
        return 'face'

    async def process(self, worker, task: Task, db: Session) -> Dict[str, Any]:
        try:
            force = (task.payload or {}).get('force', False)
            
            if task.payload and 'photo_id' in task.payload:
                photo_id = task.payload['photo_id']
                photo = db.query(Photo).filter(Photo.id == photo_id).first()
                if not photo:
                    return {'status': 'skipped', 'reason': 'photo not found'}
                
                if not force:
                    tasks_status = photo.processed_tasks or {}
                    if tasks_status.get('face'):
                         return {'status': 'skipped', 'reason': 'already processed'}

                return await self.process_single_photo(worker, photo, db)

            # Generator Mode
            generated_count = generate_photo_tasks(
                db, worker, task, task_type=TaskType.RECOGNIZE_FACE,
                status_key="face", priority=2,
            )

            return {
                'processed': 0,
                'generated_tasks': generated_count,
                'message': f'Generated {generated_count} face recognition tasks'
            }

        except Exception as e:
            logger.error(f"Face task failed: {e}")
            raise e


    async def process_batch(self, worker, tasks: List[Task], db: Session) -> List[Dict]:
        results = []
        generator_tasks = []
        photo_tasks = []

        for task in tasks:
            if task.payload and 'photo_id' in task.payload:
                photo_tasks.append(task)
            else:
                generator_tasks.append(task)

        # Process generator tasks normally
        for task in generator_tasks:
            try:
                res = await self.process(worker, task, db)
                results.append({
                    'task_id': task.id,
                    'task_type': task.type,
                    'status': 'failed' if res and isinstance(res, dict) and res.get('status') == 'failed' else 'completed',
                    'result': res,
                    'error': res.get('error') if res and isinstance(res, dict) else None
                })
            except Exception as e:
                db.rollback()
                logger.error(f"Error processing generator task {task.id}: {e}")
                results.append({
                    'task_id': task.id,
                    'task_type': task.type,
                    'status': 'failed',
                    'error': str(e)
                })

        if not photo_tasks:
            return results

        # Group photo tasks by owner_id
        tasks_by_owner = {}
        for task in photo_tasks:
            owner_id = task.owner_id
            if owner_id not in tasks_by_owner:
                tasks_by_owner[owner_id] = []
            tasks_by_owner[owner_id].append(task)

        import base64
        for owner_id, owner_tasks in tasks_by_owner.items():
            try:
                photo_ids = [t.payload['photo_id'] for t in owner_tasks]
                photos = db.query(Photo).filter(Photo.id.in_(photo_ids)).all()
                photo_map = {str(p.id): p for p in photos}
                
                # Filter out already processed if not force
                valid_tasks = []
                b64_images = []
                valid_photos = []

                for task in owner_tasks:
                    photo_id = str(task.payload['photo_id'])
                    photo = photo_map.get(photo_id)
                    force = task.payload.get('force', False)

                    if not photo:
                        results.append({'task_id': task.id, 'task_type': task.type, 'status': 'completed', 'result': {'status': 'skipped', 'reason': 'photo not found'}})
                        continue

                    if not force:
                        tasks_status = photo.processed_tasks or {}
                        if tasks_status.get('face'):
                            results.append({'task_id': task.id, 'task_type': task.type, 'status': 'completed', 'result': {'status': 'skipped', 'reason': 'already processed'}})
                            continue

                    target_path = storage.get_available_photo_path(photo.owner_id, photo.id, photo.file_path)
                    if not target_path:
                        results.append({'task_id': task.id, 'task_type': task.type, 'status': 'failed', 'error': 'file not found'})
                        continue

                    try:
                        with disk_budget.slot(target_path), open(target_path, 'rb') as f_img:
                            b64_data = base64.b64encode(f_img.read()).decode('utf-8')
                        b64_images.append(b64_data)
                        valid_tasks.append(task)
                        valid_photos.append(photo)
                    except Exception as e:
                        results.append({'task_id': task.id, 'task_type': task.type, 'status': 'failed', 'error': f'read file error: {e}'})

                if not valid_tasks:
                    continue

                # Batch AI request
                api_url = f"{config_manager.get_user_config(owner_id, db).ai.ai_api_url}/face/face-recognition"
                async with aiohttp.ClientSession() as session:
                    for start, end in iter_b64_batch_slices(b64_images):
                        sub_tasks = valid_tasks[start:end]
                        sub_photos = valid_photos[start:end]
                        async with session.post(api_url, json={"images": b64_images[start:end]}) as resp:
                            if resp.status == 200:
                                result_data = await resp.json()
                                ai_results = result_data.get('results', [])

                                cluster_service = FaceClusterService(db, owner_id)
                                threshold = config_manager.get_user_config(owner_id, db).ai.face_recognition_threshold
                                batch_has_unassigned = False
                                completed_ids = []

                                for idx, task in enumerate(sub_tasks):
                                    photo = sub_photos[idx]
                                    ai_result = ai_results[idx] if idx < len(ai_results) else {}

                                    # 单张图片在 AI 服务侧处理失败：标记任务失败，跳过该照片
                                    if ai_result.get('error'):
                                        results.append({
                                            'task_id': task.id,
                                            'task_type': task.type,
                                            'status': 'failed',
                                            'error': ai_result.get('error')
                                        })
                                        continue

                                    faces_data = ai_result.get('faces', [])
                                    try:
                                        _validate_face_embeddings(faces_data, threshold)
                                    except ValueError as error:
                                        results.append({
                                            'task_id': task.id, 'task_type': task.type,
                                            'status': 'failed', 'error': str(error),
                                        })
                                        continue
                                    crud_face.delete_faces_by_photo(db, photo.id, commit=False)

                                    count = 0
                                    has_unassigned = False

                                    for face_data in faces_data:
                                        if face_data.get('det_score') < threshold:
                                            continue

                                        bbox = face_data.get('bbox')
                                        face = Face(
                                            photo_id=photo.id,
                                            face_feature=face_data.get('embedding'),
                                            face_rect=bbox,
                                            face_confidence=face_data.get('det_score'),
                                            recognize_confidence=0.0
                                        )
                                        db.add(face)
                                        db.flush()
                                        count += 1
                                        if face.face_feature:
                                            try:
                                                # owner_id must be passed: without
                                                # it the pgvector nearest-neighbour
                                                # query scans every user's faces.
                                                assigned_id = cluster_service.assign_face_to_identity(
                                                    face.id, face.face_feature, owner_id, commit=False
                                                )
                                                if not assigned_id:
                                                    has_unassigned = True
                                            except Exception as ce:
                                                logger.error(f"Clustering failed for face {face.id}: {ce}")
                                                raise
                                    if has_unassigned:
                                        # Commit the faces so the clustering task
                                        # can see them. Clustering itself is now a
                                        # separate CLUSTER_FACES task registered in
                                        # handle_completion.
                                        batch_has_unassigned = True

                                    tasks_status = dict(photo.processed_tasks or {})
                                    tasks_status['face'] = True
                                    photo.processed_tasks = tasks_status
                                    db.add(photo)
                                    db.flush()
                                    completed_ids.append(photo.id)
                                    
                                        
                                    results.append({
                                        'task_id': task.id,
                                        'task_type': task.type,
                                        'status': 'completed',
                                        'result': {
                                            'status': 'success',
                                            'faces_found': count,
                                            'has_unassigned': has_unassigned,
                                            'owner_id': str(owner_id) if owner_id else None,
                                        }
                                    })

                                from app.crud.album import trigger_conditional_albums_update
                                if owner_id and completed_ids:
                                    trigger_conditional_albums_update(db, owner_id, completed_ids, commit=False)
                                db.commit()
                                if batch_has_unassigned:
                                    logger.info(
                                        "Owner %s has unassigned faces; clustering deferred to a CLUSTER_FACES task",
                                        owner_id,
                                    )
                            else:
                                err_msg = await ai_response_error(resp)
                                for task in sub_tasks:
                                    results.append({'task_id': task.id, 'task_type': task.type, 'status': 'failed', 'error': err_msg})
                                
            except Exception as e:
                db.rollback()
                owner_ids = {t.id for t in owner_tasks}
                results = [r for r in results if r["task_id"] not in owner_ids]
                logger.error(f"Error in Face Recognition processing batch for owner {owner_id}: {e}")
                error = inference_timeout_error(e) or str(e)
                for task in owner_tasks:
                    if not any(r['task_id'] == task.id for r in results):
                        results.append({'task_id': task.id, 'task_type': task.type, 'status': 'failed', 'error': error})

        return results
    async def process_single_photo(self, worker, photo: Photo, db: Session) -> Dict[str, Any]:
        try:
            cluster_service = FaceClusterService(db, photo.owner_id)
            target_path = storage.get_available_photo_path(photo.owner_id, photo.id, photo.file_path)
            if not target_path:
                return {'status': 'failed', 'error': 'file not found'}

            async with aiohttp.ClientSession() as session:
                with disk_budget.slot(target_path), open(target_path, 'rb') as f:
                    file_data = f.read()
                width, height, _ = storage.get_image_dimensions(target_path)

                import base64
                b64_data = base64.b64encode(file_data).decode('utf-8')
                json_data = {"images": [b64_data]}

                api_url = f"{config_manager.get_user_config(photo.owner_id, db).ai.ai_api_url}/face/face-recognition"
                async with session.post(api_url, json=json_data) as resp:
                    if resp.status == 200:
                        result = await resp.json()
                        results = result.get('results', [])
                        ai_result = results[0] if results else {}

                        # 单张图片在 AI 服务侧处理失败：直接返回失败，避免被当成 0 人脸成功
                        if ai_result.get('error'):
                            return {'status': 'failed', 'error': ai_result.get('error')}

                        faces = ai_result.get('faces', [])
                        try:
                            _validate_face_embeddings(
                                faces, config_manager.get_user_config(photo.owner_id, db).ai.face_recognition_threshold,
                            )
                        except ValueError as error:
                            return {'status': 'failed', 'error': str(error)}

                        # Clean up old faces
                        crud_face.delete_faces_by_photo(db, photo.id)

                        count = 0
                        has_unassigned = False
                        for face_data in faces:
                            if face_data.get('det_score') < config_manager.get_user_config(photo.owner_id, db).ai.face_recognition_threshold:
                                continue

                            # Normalize face_rect (bbox) to 0-1 relative coordinates
                            bbox = face_data.get('bbox')
                            face = Face(
                                photo_id=photo.id,
                                face_feature=face_data.get('embedding'),
                                face_rect=bbox,
                                face_confidence=face_data.get('det_score'),
                                recognize_confidence=0.0 # Placeholder
                            )
                            db.add(face)
                            # Flush to get ID
                            db.flush()

                            count += 1
                            if face.face_feature:
                                try:
                                    assigned_id = cluster_service.assign_face_to_identity(
                                        face.id, face.face_feature, photo.owner_id
                                    )
                                    if not assigned_id:
                                        has_unassigned = True
                                except Exception as ce:
                                    logging.error(f"Clustering failed for face {face.id}: {ce}")

                        if has_unassigned:
                             # Commit faces first so the clustering task can see
                             # them. Clustering itself runs as a separate
                             # CLUSTER_FACES task, not inline: doing it here
                             # held the single 'face' resource slot and blocked
                             # all further recognition.
                             db.commit()

                        tasks_status = dict(photo.processed_tasks or {})
                        tasks_status['face'] = True
                        photo.processed_tasks = tasks_status
                        db.add(photo)
                        db.commit()
                        
                        if photo.owner_id:
                            from app.crud.album import trigger_conditional_albums_update
                            trigger_conditional_albums_update(db, photo.owner_id, [photo.id])
                            
                        return {
                            'status': 'success',
                            'faces_found': count,
                            'has_unassigned': has_unassigned,
                            'owner_id': str(photo.owner_id) if photo.owner_id else None,
                        }
                    else:
                        return {'status': 'failed', 'error': await ai_response_error(resp)}
        except Exception as e:
            logger.error(f"Error processing Face for photo {photo.id}: {e}")
            error = inference_timeout_error(e)
            if error:
                return {'status': 'failed', 'error': error}
            tasks_status = dict(photo.processed_tasks or {})
            tasks_status['face'] = False
            photo.processed_tasks = tasks_status
            db.add(photo)
            db.commit()
            raise e

    async def handle_completion(self, worker, items: List[Dict], db: Session) -> None:
        """Register one clustering task per owner that produced unassigned faces.

        ``enqueue_cluster_faces`` reuses an outstanding PENDING/PROCESSING row,
        so a large import round collapses into a single clustering pass instead
        of one per batch.
        """
        owner_ids = set()
        for item in items:
            if item.get('status') != 'completed':
                continue
            result = item.get('result')
            if not isinstance(result, dict) or not result.get('has_unassigned'):
                continue
            owner_id = result.get('owner_id')
            if owner_id:
                owner_ids.add(owner_id)

        for owner_id in owner_ids:
            # Completion cleanup owns the transaction. An enqueue failure must
            # roll back the whole flush and leave the results available to retry.
            enqueue_cluster_faces(db, owner_id, commit=False)

    def release_resources(self) -> None:
        pass
