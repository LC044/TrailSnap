from app.service.tasks.photo_generator import generate_photo_tasks
from app.service.ai_model_state import ai_response_error, inference_timeout_error, iter_b64_batch_slices
from app.service.disk_budget import disk_budget
from app.service.task_strategy import BaseTaskStrategy, TaskStrategyFactory
from app.db.models.task import TaskType, DEFAULT_PRIORITIES
from typing import List, Dict
import logging
import aiohttp
from sqlalchemy.orm import Session
from app.db.models.task import Task, TaskType
from app.db.models.photo import Photo, FileType
from app.db.models.image_vector import ImageVector
from typing import Dict, Any, List
from app.core.config_manager import config_manager
from app.service import storage
from app.service.tasks.image_score import unpack, persist_inline

logger = logging.getLogger(__name__)

@TaskStrategyFactory.register(TaskType.IMAGE_EMBEDDING)
class ImageEmbeddingStrategy(BaseTaskStrategy):
    @property
    def task_category(self) -> str:
        return 'AI'

    @property
    def resource_key(self) -> str:
        return 'embedding'

    async def process(self, worker, task: Task, db: Session) -> Dict[str, Any]:
        try:
            force = task.payload.get('force', False)
            
            if task.payload and 'photo_id' in task.payload:
                photo_id = task.payload['photo_id']
                photo = db.query(Photo).filter(Photo.id == photo_id).first()
                if not photo:
                    return {'status': 'skipped', 'reason': 'photo not found'}
                
                if not force:
                    tasks_status = photo.processed_tasks or {}
                    if tasks_status.get('image_embedding'):
                         return {'status': 'skipped', 'reason': 'already processed'}

                return await self.process_single_photo(worker, photo, db, model=task.payload.get('model'))

            generated_count = generate_photo_tasks(
                db, worker, task, task_type=TaskType.IMAGE_EMBEDDING,
                status_key='image_embedding', priority=DEFAULT_PRIORITIES[TaskType.IMAGE_EMBEDDING],
                payload_for_photo=lambda photo: {
                    key: task.payload[key] for key in ('model', 'source') if key in (task.payload or {})
                },
                eligible=lambda photo: not (task.payload or {}).get('ai_api_url') or (
                    config_manager.get_user_config(photo.owner_id, db).ai.ai_api_url.rstrip('/')
                    == task.payload['ai_api_url'].rstrip('/')
                ),
            )

            return {
                'processed': 0,
                'generated_tasks': generated_count,
                'message': f'Generated {generated_count} image embedding tasks'
            }

        except Exception as e:
            logger.error(f"Image embedding task failed: {e}")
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
                photo_map = {str(p.id): p for p in photos if owner_id is None or p.owner_id == owner_id}
                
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

                api_url = f"{config_manager.get_user_config(owner_id, db).ai.ai_api_url}/embedding/image"
                async with aiohttp.ClientSession() as session:
                    expected_models = {t.payload.get('model') for t in valid_tasks if t.payload.get('model')}
                    if len(expected_models) > 1:
                        raise ValueError('Conflicting embedding models in one batch')
                    for start, end in iter_b64_batch_slices(b64_images):
                        sub_tasks = valid_tasks[start:end]
                        sub_photos = valid_photos[start:end]
                        payload = {"images": b64_images[start:end], "include_scores": True}
                        if expected_models:
                            payload['model'] = next(iter(expected_models))
                        async with session.post(api_url, json=payload) as resp:
                            if resp.status == 200:
                                ai_results, scores = unpack(await resp.json())
                                score_rows = {}
                                
                                vectors = db.query(ImageVector).filter(ImageVector.photo_id.in_([p.id for p in sub_photos])).all()
                                vector_map = {v.photo_id: v for v in vectors}
                                classified_photos = []
                                for idx, task in enumerate(sub_tasks):
                                    photo = sub_photos[idx]
                                    embedding = ai_results[idx] if idx < len(ai_results) else []
                                    
                                    if embedding:
                                        vector = vector_map.get(photo.id)
                                        if not vector:
                                            vector = ImageVector(photo_id=photo.id)
                                            db.add(vector)
                                            vector_map[photo.id] = vector
                                        vector.embedding = embedding
                                        vector.model_name = self._response_model(resp, payload.get('model'))
                                        
                                        tasks_status = dict(photo.processed_tasks or {})
                                        tasks_status['image_embedding'] = True
                                        photo.processed_tasks = tasks_status
                                        db.add(photo)
                                        classified_photos.append(photo)
                                        score_rows[photo.id] = (photo.owner_id, vector, scores[idx] if scores else None)
                                        
                                        results.append({
                                            'task_id': task.id,
                                            'task_type': task.type,
                                            'status': 'completed',
                                            'result': {'status': 'success', 'embedding_size': len(embedding)}
                                        })
                                    else:
                                        results.append({
                                            'task_id': task.id,
                                            'task_type': task.type,
                                            'status': 'failed',
                                            'error': 'No embedding returned'
                                        })
                                persist_inline(db, list(score_rows.values()))
                                from app.service.clip_classification import enqueue_photos
                                enqueue_photos(db, classified_photos, model=self._response_model(resp, payload.get('model')))
                                db.commit()
                            else:
                                err_msg = await ai_response_error(resp)
                                for task in sub_tasks:
                                    results.append({'task_id': task.id, 'task_type': task.type, 'status': 'failed', 'error': err_msg})
                                
            except Exception as e:
                db.rollback()
                owner_ids = {t.id for t in owner_tasks}
                results = [r for r in results if r["task_id"] not in owner_ids]
                logger.error(f"Error in Image Embedding processing batch for owner {owner_id}: {e}")
                error = inference_timeout_error(e)
                if error is None:
                    error = ("等待 AI 模型：AI 服务暂不可达，恢复后自动继续"
                             if isinstance(e, aiohttp.ClientConnectionError) else str(e))
                for task in owner_tasks:
                    if not any(r['task_id'] == task.id for r in results):
                        results.append({'task_id': task.id, 'task_type': task.type, 'status': 'failed', 'error': error})

        return results

    async def process_single_photo(self, worker, photo: Photo, db: Session, model=None) -> Dict[str, Any]:
        try:
            target_path = storage.get_available_photo_path(photo.owner_id, photo.id, photo.file_path)
            if not target_path:
                return {'status': 'failed', 'error': 'file not found'}

            async with aiohttp.ClientSession() as session:
                with disk_budget.slot(target_path), open(target_path, 'rb') as f:
                    file_data = f.read()

                import base64
                b64_data = base64.b64encode(file_data).decode('utf-8')
                json_data = {"images": [b64_data], "include_scores": True}
                if model:
                    json_data['model'] = model

                api_url = f"{config_manager.get_user_config(photo.owner_id, db).ai.ai_api_url}/embedding/image"
                async with session.post(api_url, json=json_data) as resp:
                    if resp.status == 200:
                        result, scores = unpack(await resp.json())
                        if result and result[0]:
                            embedding = result[0]
                            
                            # Save Embedding
                            vector = db.query(ImageVector).filter(ImageVector.photo_id == photo.id).first()
                            if not vector:
                                vector = ImageVector(photo_id=photo.id)
                                db.add(vector)
                            vector.embedding = embedding
                            vector.model_name = self._response_model(resp, model)
                            persist_inline(db, [(photo.owner_id, vector, scores[0] if scores else None)])

                            tasks_status = dict(photo.processed_tasks or {})
                            tasks_status['image_embedding'] = True
                            photo.processed_tasks = tasks_status
                            db.add(photo)
                            from app.service.clip_classification import enqueue_photo
                            enqueue_photo(db, photo)
                            db.commit()
                            return {'status': 'success', 'embedding_size': len(embedding)}
                        else:
                            return {'status': 'failed', 'error': 'No embedding returned'}
                    else:
                        text = await resp.text()
                        logger.error(f"AI Service error: {resp.status} {text}")
                        return {'status': 'failed', 'error': await ai_response_error(resp)}
        except Exception as e:
            logger.error(f"Error processing Image Embedding for photo {photo.id}: {e}")
            error = inference_timeout_error(e)
            if error:
                return {'status': 'failed', 'error': error}
            if isinstance(e, aiohttp.ClientConnectionError):
                raise RuntimeError("等待 AI 模型：AI 服务暂不可达，恢复后自动继续") from e
            tasks_status = dict(photo.processed_tasks or {})
            tasks_status['image_embedding'] = False
            photo.processed_tasks = tasks_status
            db.add(photo)
            db.commit()
            raise e

    def release_resources(self) -> None:
        pass

    @staticmethod
    def _response_model(response, expected=None):
        name = getattr(response, 'headers', {}).get('X-Embedding-Model')
        if not isinstance(name, str) or not name:
            if expected:
                raise ValueError('AI 服务未返回实际 embedding 模型，请升级 AI 服务')
            return 'clip-ViT-B-32'  # Older AI service compatibility.
        if expected and name != expected:
            raise ValueError('AI 服务返回的 embedding 模型与任务目标不一致')
        return name
