from pydantic import BaseModel, ValidationError
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, UploadFile, File, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import text, or_
import os
import tempfile
import json
import re
import logging
import requests
import time
import threading
from datetime import timedelta
from urllib.parse import quote, urlparse
from uuid import UUID
from app.dependencies import get_db, BaseResponse
from app.api.deps import get_current_user
from app.db.models.user import User
from app.core.config_manager import AnalysisRequestSettings, config_manager
from app.core import security
from app.db.models.photo import Photo
from app.db.models.task import Task, TaskType, TaskStatus, DEFAULT_PRIORITIES
from app.schemas.llm_usage import LLMUsageReport
from app.service.storage import delete_thumbnails, update_storage_root_cache, _get_storage_root
from app.service.indexer import rebuild_index as service_rebuild_index, status as index_status
from app.db.models.index_log import IndexLog
from app.service.task_manager import TaskManager
from app.service import gallery_service, map_providers
from app.db.session import SessionLocal
from app.core.paths import RG_DATA_DIR, COUNTRIES_JSON_FILE

# reverse_geocoder 顶层导入 scipy.spatial（~0.3s），只有下载国家数据的接口
# 需要它；延迟导入避免拖慢 API 启动。
def _download_country_data(code: str, data_dir: str):
    from reverse_geocoder import download_country_data
    download_country_data(code, data_dir)

router = APIRouter()
_embedding_switch_lock = threading.Lock()


class MapKeyTestRequest(BaseModel):
    api_key: str
    provider: str = "tianditu"


class ScanAllDirectoriesRequest(BaseModel):
    user_id: UUID | None = None


class GalleryRemovalStatus(BaseModel):
    id: UUID
    path: str
    status: TaskStatus
    processed_items: int
    total_items: int

    @classmethod
    def from_task(cls, task: Task):
        return cls(id=task.id, path=task.payload['path'], status=task.status,
                   processed_items=task.processed_items or 0, total_items=task.total_items or 0)


class GalleryRemovalResponse(BaseModel):
    primary: str
    external: list[str]
    task_id: UUID


@router.get('/map/runtime', response_model=BaseResponse)
def get_map_runtime(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Issue a scoped token for loading map resources without exposing the map key."""
    config = config_manager.get_user_config(current_user.id, db)
    provider = map_providers.normalize_provider(config.map.provider)
    if provider not in map_providers.SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail="暂不支持该地图提供商")
    if map_providers.provider_requires_key(provider) and not map_providers.provider_keys(config.map, provider):
        raise HTTPException(status_code=400, detail="Map API Key is missing")
    token = security.create_access_token(
        {"sub": str(current_user.id), "scope": "map_proxy"},
        expires_delta=timedelta(hours=12),
    )
    data = {"provider": provider, "access_token": token}
    if provider == "maptiler":
        # Display options only; the key itself never leaves the server.
        data["mode"] = map_providers.maptiler_mode(config.map)
        data["map_id"] = map_providers.maptiler_map_id(config.map)
    return BaseResponse.success(data=data)


def _test_maptiler_key(key: str) -> BaseResponse:
    try:
        response = requests.get(
            "https://api.maptiler.com/geocoding/116.397,39.908.json",
            params={"key": key, "limit": 1},
            headers={"User-Agent": map_providers.PROXY_USER_AGENT},
            timeout=10,
        )
        if response.status_code in (401, 403):
            return BaseResponse.success(data={"valid": False, "reason": "MapTiler Key 无效或无权访问"})
        data = response.json()
        if response.ok and isinstance(data.get("features"), list):
            return BaseResponse.success(data={"valid": True})
        reason = data.get("message") if isinstance(data, dict) else None
        return BaseResponse.success(data={
            "valid": False,
            "reason": reason or f"MapTiler 返回 HTTP {response.status_code}",
        })
    except requests.RequestException:
        return BaseResponse.success(data={"valid": False, "reason": "服务端无法访问 MapTiler，请检查网络"})
    except ValueError:
        return BaseResponse.success(data={"valid": False, "reason": "MapTiler 返回了无效响应"})


@router.post('/map/test-key', response_model=BaseResponse)
def test_map_key(
    req: MapKeyTestRequest,
    current_user: User = Depends(get_current_user),
):
    """Test a draft map key from the Server so browser origin rules do not apply."""
    key = req.api_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="请先输入 API Key")
    provider = map_providers.normalize_provider(req.provider)
    if provider == "maptiler":
        return _test_maptiler_key(key)
    if provider != "tianditu":
        raise HTTPException(status_code=400, detail="该地图服务不需要 API Key")
    try:
        response = requests.get(
            "https://api.tianditu.gov.cn/geocoder",
            params={
                "postStr": json.dumps({"lon": 116.397, "lat": 39.908, "ver": 1}, separators=(",", ":")),
                "type": "geocode",
                "tk": key,
            },
            headers={"User-Agent": "TrailSnap-Map-Proxy/1.0"},
            timeout=10,
        )
        data = response.json()
        address = data.get("result", {}).get("formatted_address")
        if response.ok and str(data.get("status")) == "0" and isinstance(address, str) and address.strip():
            return BaseResponse.success(data={"valid": True})
        reason = data.get("msg") or data.get("message") or data.get("resolve")
        return BaseResponse.success(data={
            "valid": False,
            "reason": reason or f"天地图返回 HTTP {response.status_code}",
        })
    except requests.RequestException:
        return BaseResponse.success(data={"valid": False, "reason": "服务端无法访问天地图，请检查网络"})
    except ValueError:
        return BaseResponse.success(data={"valid": False, "reason": "天地图返回了无效响应"})

def get_storage_root(user_id: str, db: Session = Depends(get_db)) -> str:
    try:
        config = config_manager.get_user_config(user_id, db)
        root = config.storage.photo_storage_path
        if not root:
             root = 'uploads'
        return root
    finally:
        db.close()

class PathValidator:
    @staticmethod
    def validate(path: str) -> str:
        path = path.strip()
        if not path:
            raise HTTPException(status_code=400, detail='Invalid path')
        
        # Prevent directory traversal
        if '..' in path:
             raise HTTPException(status_code=400, detail='Invalid path: traversal detected')
             
        if not os.path.exists(path):
             raise HTTPException(status_code=400, detail='Path does not exist')
             
        if not os.path.isdir(path):
            raise HTTPException(status_code=400, detail='Path is not a directory')
            
        return os.path.abspath(path)

@router.get('/models')
def get_available_models(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    config = config_manager.get_user_config(current_user.id, db)
    ai_config = config.ai
    
    connections = []
    for conn in ai_config.connections:
        if not conn.enable:
            continue
        
        # The chat UI must expose only models explicitly saved by the user.
        # Provider discovery belongs to the connection editor and is never
        # performed while opening a conversation.
        models = conn.model_names
        model_configs = [model.model_dump() for model in getattr(conn, 'models', [])]
        connections.append({
            "id": conn.id,
            "provider": getattr(conn, "provider", "OpenAI"),
            "api_base": conn.api_base,
            "models": models,
            "model_configs": model_configs
        })
        
    return {
        "connections": connections,
        "analysis_connection_id": ai_config.analysis_connection_id,
        "analysis_model_name": ai_config.analysis_model_name,
        "analysis_reasoning_effort": getattr(ai_config, "analysis_reasoning_effort", "none"),
        "chat_connection_id": getattr(ai_config, "chat_connection_id", ""),
        "chat_model_name": getattr(ai_config, "chat_model_name", ""),
        "chat_reasoning_effort": getattr(ai_config, "chat_reasoning_effort", "none")
    }

class VerifyConnectionRequest(BaseModel):
    api_base: str
    api_key: str = ""

@router.post('/verify-connection')
def verify_connection(
    req: VerifyConnectionRequest,
    current_user: User = Depends(get_current_user)
):
    try:
        base_url = req.api_base.rstrip('/')
        headers = {}
        if req.api_key:
            headers['Authorization'] = f"Bearer {req.api_key}"
        
        resp = requests.get(f"{base_url}/models", headers=headers, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            if 'data' in data:
                models = [m.get('id') for m in data['data'] if m.get('id')]
                return {"success": True, "models": models}
        return {"success": False, "message": f"HTTP {resp.status_code}: {resp.text}"}
    except Exception as e:
        return {"success": False, "message": "无效的连接" + str(e)}


class VerifyAIServiceRequest(BaseModel):
    api_url: str


@router.post('/verify-ai-service', response_model=BaseResponse)
def verify_ai_service(
    req: VerifyAIServiceRequest,
    current_user: User = Depends(get_current_user),
):
    """从 Server 进程检查 AI 微服务健康状态，匹配真实调用网络。"""
    api_url = req.api_url.strip().rstrip('/')
    parsed = urlparse(api_url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return BaseResponse.fail(code=400, msg="AI API 地址格式无效，请使用 http:// 或 https://")

    started_at = time.monotonic()
    try:
        response = requests.get(f"{api_url}/health-check", timeout=5)
        elapsed_ms = round((time.monotonic() - started_at) * 1000)
        if response.status_code != 200:
            return BaseResponse.success(data={
                "success": False,
                "message": f"AI 服务返回 HTTP {response.status_code}",
                "elapsed_ms": elapsed_ms,
            })

        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict) or body.get("status") != "ok":
            return BaseResponse.success(data={
                "success": False,
                "message": "目标地址可访问，但不是可识别的 TrailSnap AI 服务",
                "elapsed_ms": elapsed_ms,
            })
        return BaseResponse.success(data={
            "success": True,
            "service": body.get("service", "TrailSnap AI"),
            "elapsed_ms": elapsed_ms,
        })
    except requests.Timeout:
        return BaseResponse.success(data={
            "success": False,
            "message": "连接超时，请检查地址、端口和容器网络",
        })
    except requests.RequestException:
        logging.exception("Failed to connect to AI service at %s", api_url)
        return BaseResponse.success(data={
            "success": False,
            "message": "无法连接 AI 服务，请检查服务是否启动及网络配置",
        })


def _ai_model_request(method: str, path: str, current_user: User, db: Session, json_body=None):
    config = config_manager.get_user_config(current_user.id, db)
    api_url = config.ai.ai_api_url.rstrip('/')
    try:
        request_kwargs = {"timeout": 120}
        if json_body is not None:
            request_kwargs["json"] = json_body
        response = requests.request(method, f"{api_url}{path}", **request_kwargs)
        try:
            body = response.json()
        except ValueError:
            body = {"detail": response.text or f"HTTP {response.status_code}"}
        if response.status_code >= 400:
            message = body.get("detail") if isinstance(body, dict) else None
            return BaseResponse.fail(code=response.status_code, msg=message or "AI 模型服务请求失败")
        return BaseResponse.success(data=body)
    except requests.Timeout:
        return BaseResponse.fail(code=504, msg="AI 模型服务响应超时")
    except requests.RequestException:
        logging.exception("Failed to access AI model service at %s", api_url)
        return BaseResponse.fail(code=503, msg="暂时无法准备 AI 模型，请稍后重试或重启行影集")


class LlamaRuntimeStatus(BaseModel):
    configured: str
    active: str | None


class AIInferenceRuntime(BaseModel):
    onnx_provider: str
    onnx_device: str | None = None
    sessions: dict[str, list[str]]
    llm: LlamaRuntimeStatus


@router.get('/ai-runtime', response_model=BaseResponse[AIInferenceRuntime])
def get_ai_runtime(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    config = config_manager.get_user_config(current_user.id, db)
    api_url = config.ai.ai_api_url.rstrip('/')
    try:
        response = requests.get(f"{api_url}/runtime", timeout=5)
        if response.status_code == 404:
            return BaseResponse.fail(code=404, msg="当前 AI 服务版本未提供推理后端状态")
        response.raise_for_status()
    except requests.RequestException:
        return BaseResponse.fail(code=503, msg="无法读取 AI 服务状态，请检查服务连接")
    try:
        body = response.json()
        if not isinstance(body, dict) or body.get("code") != 0:
            raise ValueError("Invalid AI runtime response envelope")
        return BaseResponse.success(data=AIInferenceRuntime.model_validate(body.get("data")))
    except ValueError:
        return BaseResponse.fail(code=502, msg="AI 服务返回了无法识别的后端状态")


@router.get('/ai-models', response_model=BaseResponse)
def get_ai_models(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """通过 Server 查询当前 AI 微服务管理的模型；桌面与 Docker 共用。"""
    return _ai_model_request('GET', '/ai/models', current_user, db)


@router.post('/ai-models/{model_id}/download', response_model=BaseResponse)
def download_ai_model(
    model_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _ai_model_request('POST', f"/ai/models/{quote(model_id, safe='')}/download", current_user, db)


@router.delete('/ai-models/{model_id}', response_model=BaseResponse)
def delete_ai_model(
    model_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    snapshot = _ai_model_request('GET', '/ai/models', current_user, db)
    if snapshot.code != 0:
        return snapshot
    if (snapshot.data or {}).get('tasks', {}).get('embedding', {}).get('selected') == model_id:
        return BaseResponse.fail(code=409, msg='请先切换图片特征模型，再删除原模型')
    return _ai_model_request('DELETE', f"/ai/models/{quote(model_id, safe='')}", current_user, db)


class AIModelSelectionRequest(BaseModel):
    task: str
    model: str


@router.put('/ai-models/selection', response_model=BaseResponse)
def select_ai_model(
    req: AIModelSelectionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """切换当前 AI 微服务使用的模型；桌面与 Docker 共用。"""
    if req.task == 'embedding':
        return _select_embedding_model(req, db, current_user)
    return _ai_model_request(
        'POST',
        '/ai/config/model',
        current_user,
        db,
        json_body=req.model_dump(),
    )


def _select_embedding_model(req, db, current_user):
    # One shared AI service selection affects all libraries using that endpoint.
    with _embedding_switch_lock:
        snapshot = _ai_model_request('GET', '/ai/models', current_user, db)
        if snapshot.code != 0:
            return snapshot
        data = snapshot.data
        previous = data.get('tasks', {}).get('embedding', {}).get('selected')
        if previous == req.model:
            return BaseResponse.success(data={'changed': False, 'status': 'active'})
        model = next((m for m in data.get('models', []) if m['id'] == req.model), None)
        if not model or 'embedding' not in model.get('tasks', []) or model.get('available') is False:
            return BaseResponse.fail(code=400, msg='请选择可用的图片特征模型')
        if model.get('status') != 'ready':
            return BaseResponse.fail(code=409, msg='请先下载目标模型，下载完成后再切换')
        active = db.query(Task.id).filter(
            Task.type == TaskType.IMAGE_EMBEDDING,
            Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING, TaskStatus.FAILED]),
        ).first()
        if active:
            return BaseResponse.fail(code=409, msg='图片特征提取任务尚未结束，请完成或清理任务后再切换模型')
        task = Task(type=TaskType.IMAGE_EMBEDDING, status=TaskStatus.PENDING,
                    priority=DEFAULT_PRIORITIES[TaskType.IMAGE_EMBEDDING],
                    payload={'force': True, 'source': 'embedding_model_switch',
                             'model': model['runtimeName'],
                             'ai_api_url': config_manager.get_user_config(current_user.id, db).ai.ai_api_url.rstrip('/')})
        attempted = False
        try:
            db.add(task)
            db.flush()  # Detect queue insertion errors before changing the AI service.
            attempted = True
            selected = _ai_model_request('POST', '/ai/config/model', current_user, db,
                                         json_body=req.model_dump())
            if selected.code != 0 or (selected.data or {}).get('status') != 'active':
                raise RuntimeError(selected.msg if selected.code else '目标模型尚未激活，请下载完成后重试')
            db.commit()
            task_id = str(task.id)
        except Exception as error:
            db.rollback()
            rollback_failed = False
            if attempted and previous:
                restored = _ai_model_request('POST', '/ai/config/model', current_user, db,
                                            json_body={'task': 'embedding', 'model': previous})
                rollback_failed = restored.code != 0 or (restored.data or {}).get('status') != 'active'
            logging.exception('Embedding model switch or rebuild queue insertion failed')
            suffix = '；原模型恢复失败，请检查 AI 服务后重新选择' if rollback_failed else ''
            return BaseResponse.fail(msg=f'模型切换失败：{error}{suffix}')
        try:
            manager = TaskManager.get_instance()
            manager.start_worker_if_needed()
            manager.publish_task_update(task, event='task.created')
        except Exception:
            # The durable row is committed; the existing watchdog can pick it up.
            logging.exception('Embedding rebuild queued; worker wakeup will be retried')
        return BaseResponse.success(data={'changed': True, 'status': 'active',
                                          'rebuildTaskId': task_id})

@router.get('/directories')
def get_directories(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    user_id: str = None
):
    target_user = current_user
    if user_id:
        if not current_user.is_superuser:
            # Non-admin cannot see other's directories
            # But maybe we should just ignore user_id? 
            # Spec says: "If provided and current_user is superuser, return that user's directories. Otherwise return current_user's."
            # So we just ignore it if not superuser.
            pass
        else:
            target_user = db.query(User).filter(User.id == user_id).first()
            if not target_user:
                raise HTTPException(status_code=404, detail="User not found")

    primary = get_storage_root(target_user.id, db)
    external = target_user.settings.get('storage',{}).get('external_directories', []) if target_user.settings else []
    return {'primary': primary, 'external': external}

@router.get('/directories/tree')
def get_directories_tree(
    path: str = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    primary = os.path.join(_get_storage_root(current_user.id, db), "uploads")
    config = config_manager.get_user_config(current_user.id, db)
    external = config.storage.external_directories or []
    
    primary_abs = os.path.abspath(primary)
    external_abs = [os.path.abspath(p) for p in external]
    allowed_roots = [primary_abs] + external_abs
    
    if not path:
        roots = []
        if os.path.exists(primary_abs):
            roots.append({"name": "主存储 (" + os.path.basename(primary_abs) + ")", "path": primary_abs, "is_leaf": False})
        for ext in external_abs:
            if os.path.exists(ext):
                roots.append({"name": os.path.basename(ext) or ext, "path": ext, "is_leaf": False})
        return {"directories": roots}
    
    abs_path = os.path.abspath(path)
    is_allowed = any(abs_path == r or abs_path.startswith(r + os.sep) for r in allowed_roots)
    if not is_allowed:
        raise HTTPException(status_code=403, detail="Directory not allowed")
        
    if not os.path.exists(abs_path) or not os.path.isdir(abs_path):
        raise HTTPException(status_code=404, detail="Directory not found")
        
    dirs = []
    try:
        for item in os.listdir(abs_path):
            item_path = os.path.join(abs_path, item)
            if os.path.isdir(item_path):
                try:
                    has_subdirs = any(os.path.isdir(os.path.join(item_path, sub)) for sub in os.listdir(item_path))
                except Exception:
                    has_subdirs = False
                dirs.append({
                    "name": item,
                    "path": item_path,
                    "is_leaf": not has_subdirs
                })
    except Exception:
        pass
        
    dirs.sort(key=lambda x: x['name'].lower())
    return {"directories": dirs}

@router.post('/directories')
def add_directory(
    payload: dict, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")

    user_id = payload.get('user_id')
    target_user = current_user
    if user_id:
        target_user = db.query(User).filter(User.id == user_id).first()
        if not target_user:
            raise HTTPException(status_code=404, detail="User not found")

    raw_path = payload.get('path')
    if not raw_path or not isinstance(raw_path, str):
         raise HTTPException(status_code=400, detail='invalid path')

    path = PathValidator.validate(raw_path)

    # Update target user settings via ConfigManager to ensure cache update
    if not target_user.settings:
        target_user.settings = {}

    settings = dict(target_user.settings)
    # Ensure storage dict exists
    if 'storage' not in settings:
        settings['storage'] = {}
        
    external = settings.get('storage',{}).get('external_directories', [])

    if path in external:
        return {'primary': get_storage_root(target_user.id, db), 'external': external}

    external.append(path)
    settings['storage']['external_directories'] = external
    
    # Update via manager
    config_manager.update_user_config(target_user.id, settings, db)

    # Trigger scan to update index — 只扫描本次新增目录，而非全部 external
    TaskManager.get_instance().add_task(db, TaskType.SCAN_FOLDER, {'scan_roots': [path], 'user_id': str(target_user.id)})
    return {'primary': get_storage_root(target_user.id, db), 'external': external}

@router.delete('/directories', response_model=BaseResponse[GalleryRemovalResponse])
def remove_directory(
    payload: dict, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")

    path = payload.get('path')
    if not path:
        raise HTTPException(status_code=400, detail='path required')

    user_id = payload.get('user_id')
    target_user = current_user
    if user_id:
        target_user = db.query(User).filter(User.id == user_id).first()
        if not target_user:
            raise HTTPException(status_code=404, detail="User not found")
    
    from app.service.gallery_sync import queue_gallery_removal
    try:
        remaining, task = queue_gallery_removal(db, target_user.id, path)
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error
    if task.status == TaskStatus.PENDING:
        TaskManager.get_instance().start_worker_if_needed()
    return BaseResponse.success(data=GalleryRemovalResponse(
        primary=get_storage_root(target_user.id, db), external=remaining, task_id=task.id,
    ))


@router.get('/directories/removals', response_model=BaseResponse[list[GalleryRemovalStatus]])
def get_gallery_removals(
    user_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")
    from app.service.gallery_sync import removal_tasks
    tasks = removal_tasks(db, user_id or current_user.id)
    active = tasks.filter(Task.status != TaskStatus.COMPLETED).order_by(Task.updated_at.desc()).all()
    completed = tasks.filter(Task.status == TaskStatus.COMPLETED).order_by(Task.updated_at.desc()).first()
    return BaseResponse.success(data=[GalleryRemovalStatus.from_task(task)
                                     for task in active + ([completed] if completed else [])])


@router.post('/directories/scan-all', response_model=BaseResponse[dict])
def scan_all_directories(
    payload: ScanAllDirectoriesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Reconcile all configured galleries, including orphaned external records."""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail='Not authorized')
    user_id = payload.user_id or current_user.id
    target_user = db.query(User).filter(User.id == user_id).first()
    if target_user is None:
        raise HTTPException(status_code=404, detail='User not found')
    task = TaskManager.get_instance().add_task(
        db, TaskType.SCAN_FOLDER,
        {'user_id': str(target_user.id), 'reconcile': True}, owner_id=target_user.id,
    )
    return BaseResponse.success(data={'task_id': str(task.id), 'message': '已创建全部文件夹扫描任务'})

# ------------------------- 外部图库一键接入 ------------------------- #

@router.get('/directories/browse')
def browse_external_directories(
    path: str = None,
    current_user: User = Depends(get_current_user),
):
    """Browse the server-visible external gallery root (superuser only)."""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        data = gallery_service.list_directory_tree(path)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Directory not allowed")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Directory not found")
    return BaseResponse.success(data=data)

@router.get('/directories/candidates')
def get_directory_candidates(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    user_id: str = None
):
    """枚举发现根目录（默认 /app/Photos）下的一级子目录作为候选图库。

    普通用户只能查看自己的；超级管理员可通过 user_id 查看任意用户。
    """
    target_user = current_user
    if user_id and current_user.is_superuser:
        target_user = db.query(User).filter(User.id == user_id).first()
        if not target_user:
            raise HTTPException(status_code=404, detail="User not found")
    data = gallery_service.list_candidates(str(target_user.id), db)
    return BaseResponse.success(data=data)

@router.post('/directories/validate')
def validate_directory(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """校验单个容器内路径是否可登记，返回结构化错误码。"""
    user_id = payload.get('user_id')
    target_user = current_user
    if user_id and current_user.is_superuser:
        target_user = db.query(User).filter(User.id == user_id).first()
        if not target_user:
            raise HTTPException(status_code=404, detail="User not found")
    path = payload.get('path') or ''
    data = gallery_service.validate_path(path, str(target_user.id), db)
    return BaseResponse.success(data=data)

@router.post('/directories/batch')
def batch_add_directories(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """批量登记外部图库并创建单个扫描任务（仅超级管理员）。"""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="Not authorized")

    user_id = payload.get('user_id') or str(current_user.id)
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    paths = payload.get('paths') or []
    if not isinstance(paths, list):
        raise HTTPException(status_code=400, detail='paths must be a list')

    try:
        data = gallery_service.batch_add(paths, str(target_user.id), db)
    except ValueError as e:
        return BaseResponse.fail(code=400, msg=str(e))
    if data.get('errors'):
        # 全有或全无：任一路径失败 → 不写入，返回逐项错误供前端展示
        return BaseResponse.fail(code=400, msg='部分路径校验未通过', data=data)
    return BaseResponse.success(data=data)

@router.get('/storage-root')
def read_storage_root(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return {'storage_root': get_storage_root(current_user.id, db)}

@router.put('/storage-root')
def update_storage_root(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    path = payload.get('storage_root')
    if not path or not isinstance(path, str):
        raise HTTPException(status_code=400, detail='invalid path')
    if not os.path.isdir(path):
        raise HTTPException(status_code=400, detail='not a directory')
    try:
        fd, tmp = tempfile.mkstemp(prefix='ts_test_', dir=path)
        os.close(fd)
        os.remove(tmp)
    except Exception:
        raise HTTPException(status_code=400, detail='rw check failed')
    
    # Update user config
    config = config_manager.get_user_config(current_user.id, db)
    settings = config.model_dump()
    if 'storage' not in settings:
        settings['storage'] = {}
    settings['storage']['photo_storage_path'] = path
    
    config_manager.update_user_config(current_user.id, settings, db)
    
    # Update global cache (Note: this cache might need to be user-aware too, or just removed)
    # update_storage_root_cache(path) 
    # For now, let's keep it but it might be misleading if multiple users have different roots.
    # Actually, we should probably remove the global cache or make it keyed by user.
    
    return {'storage_root': path}

@router.get('/')
def get_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    settings = config_manager.get_user_config(current_user.id, db).model_dump()
    settings["runtime"] = {"managedAI": os.getenv("TS_DESKTOP_BUNDLED_AI") == "1"}
    return settings

@router.get('/llm-usage', response_model=BaseResponse[LLMUsageReport])
def get_llm_usage(
    days: int = Query(default=30, ge=1, le=90),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.service.llm_usage import get_usage_report

    return BaseResponse[LLMUsageReport].success(get_usage_report(db, current_user.id, days))


@router.put('/')
def update_settings(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        AnalysisRequestSettings.model_validate(payload.get("ai", {}))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="智能分析并发度须为 2、4、8 或 16，每次请求图片数须为 1、2、4 或 8") from exc
    if os.getenv("TS_DESKTOP_BUNDLED_AI") == "1" and isinstance(payload.get("ai"), dict):
        payload["ai"].pop("ai_api_url", None)
    for connection in payload.get("ai", {}).get("connections", []):
        models = connection.get("models") or []
        model_names = connection.get("model_names") or []
        if not models and not model_names:
            raise HTTPException(status_code=400, detail="每个大模型连接必须至少添加一个模型")
    # Use config_manager to update settings and cache
    new_config = config_manager.update_user_config(current_user.id, payload, db)
    clustering_keys = {"face_cluster_threshold", "face_cluster_merge_threshold", "face_identity_match_threshold",
                       "face_identity_merge_threshold", "face_recognition_min_photos"}
    if clustering_keys.intersection(payload.get("ai") or {}):
        from app.service.tasks.face_cluster import enqueue_cluster_faces
        task = enqueue_cluster_faces(db, current_user.id, commit=False)
        task.payload = {**(task.payload or {}), "auto": False}
        db.commit()
        TaskManager.get_instance().start_worker_for_pending_tasks()

    # Check if storage root changed to update cache
    root = new_config.storage.photo_storage_path
    if root:
        update_storage_root_cache(current_user.id, root)
    
    # Update context for current request
    # config_manager.set_user_context(new_config.model_dump())
    return {"status": "success", "config": new_config.model_dump()}

def apply_filter_task_bg(user_id: str = None):
    db = SessionLocal()
    try:
        logging.info(f"Starting filter application task for user {user_id}...")
        
        user_settings = {}
        if user_id:
            user = db.query(User).filter(User.id == user_id).first()
            if user and user.settings:
                user_settings = user.settings
        
        merged_config = config_manager.merge_user_settings(user_settings)
        filter_config = merged_config.filter

        # Folder exclusion is structural (NAS @eaDir / #recycle etc.) and applies
        # independently of the file-filter enable flag, so we only skip when there
        # is genuinely nothing to do.
        if not filter_config.enable and not filter_config.exclude_folders:
            logging.info("Filter disabled and no folder exclusions, skipping.")
            return

        deleted_count = 0
        
        # 1. SQL-based filtering (Size and Dimensions)
        filters = []
        if filter_config.min_size_kb > 0:
            min_bytes = filter_config.min_size_kb * 1024
            filters.append(Photo.size < min_bytes)
            
        if filter_config.min_width > 0:
            filters.append(Photo.width < filter_config.min_width)
            
        if filter_config.min_height > 0:
            filters.append(Photo.height < filter_config.min_height)
            
        if filters:
             query = db.query(Photo)
             if user_id:
                 query = query.filter(Photo.owner_id == user_id)
             
             photos_to_delete = query.filter(or_(*filters)).all()
             
             photo_ids_to_delete = []
             for p in photos_to_delete:
                 photo_ids_to_delete.append(p.id)
                 db.add(IndexLog(action='deleted', file_path=p.file_path, photo_id=p.id, owner_id=p.owner_id))
                 deleted_count += 1
                 
             if photo_ids_to_delete:
                 from app.crud.photo import batch_delete_photos_db
                 batch_delete_photos_db(db, photo_ids_to_delete, is_delete_file=False, user_id=user_id)
             db.commit()
             
        # 2. Regex-based filtering (Filename)
        patterns = filter_config.filename_patterns
        if patterns:
            # Compile all valid patterns
            compiled_patterns = []
            for pattern in patterns:
                try:
                    if pattern:
                        compiled_patterns.append(re.compile(pattern))
                except re.error:
                    logging.error(f"Invalid regex pattern: {pattern}")
            
            if compiled_patterns:
                # Fetch all remaining photos to check filename
                query = db.query(Photo.id, Photo.file_path)
                if user_id:
                    query = query.filter(Photo.owner_id == user_id)
                
                all_photos = query.all()
                
                photo_ids_to_delete = []
                for pid, path in all_photos:
                    basename = os.path.basename(path)
                    matched = False
                    for cp in compiled_patterns:
                        if cp.search(basename):
                            matched = True
                            break
                    
                    if matched:
                        # Re-fetch to delete (ensure it still exists)
                        p = db.query(Photo).get(pid)
                        if p:
                            photo_ids_to_delete.append(p.id)
                            db.add(IndexLog(action='deleted', file_path=p.file_path, photo_id=p.id, owner_id=p.owner_id))
                            deleted_count += 1
                if photo_ids_to_delete:
                    from app.crud.photo import batch_delete_photos_db
                    batch_delete_photos_db(db, photo_ids_to_delete, is_delete_file=False, user_id=user_id)
                db.commit()

        # 3. Folder exclusion — remove already-indexed photos living under an
        # excluded folder (e.g. NAS @eaDir / #recycle) so existing duplicates are
        # cleaned up. Applies independently of the file-filter enable flag.
        folder_patterns = filter_config.exclude_folders
        if folder_patterns:
            compiled_folder_patterns = []
            for pattern in folder_patterns:
                try:
                    if pattern:
                        compiled_folder_patterns.append(re.compile(pattern))
                except re.error:
                    logging.error(f"Invalid folder exclusion pattern: {pattern}")

            if compiled_folder_patterns:
                query = db.query(Photo.id, Photo.file_path)
                if user_id:
                    query = query.filter(Photo.owner_id == user_id)

                all_photos = query.all()
                photo_ids_to_delete = []
                for pid, path in all_photos:
                    # Check every path component against the exclusion patterns
                    parts = [p for p in re.split(r'[\\/]+', path) if p]
                    matched = any(
                        cp.search(part)
                        for part in parts
                        for cp in compiled_folder_patterns
                    )
                    if matched:
                        p = db.query(Photo).get(pid)
                        if p:
                            photo_ids_to_delete.append(p.id)
                            db.add(IndexLog(action='deleted', file_path=p.file_path, photo_id=p.id, owner_id=p.owner_id))
                            deleted_count += 1
                if photo_ids_to_delete:
                    from app.crud.photo import batch_delete_photos_db
                    batch_delete_photos_db(db, photo_ids_to_delete, is_delete_file=False, user_id=user_id)
                db.commit()

        logging.info(f"Filter applied. Deleted {deleted_count} files.")
        
    except Exception as e:
        logging.error(f"Error applying filter: {e}")
        db.rollback()
    finally:
        db.close()

@router.post('/filter/apply')
def apply_filter(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user)
):
    background_tasks.add_task(apply_filter_task_bg, str(current_user.id))
    return {"status": "started", "message": "Filter application started in background"}

@router.get('/export')
def export_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return config_manager.get_user_config(current_user.id, db).model_dump()

@router.post('/import')
def import_settings(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Update current user settings in DB
    config_manager.update_user_config(current_user.id, payload, db)
    
    # Update cache if storage_root changed
    new_config = config_manager.get_user_config(current_user.id, db)
    root = new_config.storage.photo_storage_path
    if root:
        update_storage_root_cache(current_user.id, root)
        
    return {"status": "success", "config": new_config.model_dump()}

_COUNTRIES_CACHE: tuple[float, list] | None = None


@router.get('/map/countries')
def get_map_countries():
    global _COUNTRIES_CACHE
    if not os.path.exists(COUNTRIES_JSON_FILE):
        return []
    try:
        mtime = os.path.getmtime(COUNTRIES_JSON_FILE)
    except OSError:
        return []
    if _COUNTRIES_CACHE is not None and _COUNTRIES_CACHE[0] == mtime:
        return _COUNTRIES_CACHE[1]
    with open(COUNTRIES_JSON_FILE, 'r', encoding='utf-8') as f:
        countries = json.load(f)
    _COUNTRIES_CACHE = (mtime, countries)
    return countries

@router.get('/map/downloaded')
def get_downloaded_countries():
    if not os.path.exists(RG_DATA_DIR):
        return []
    files = os.listdir(RG_DATA_DIR)
    country_map = {c['code']: c['name'] for c in get_map_countries() if isinstance(c, dict) and 'code' in c}
    # Filter for .csv files and map to country codes if possible
    downloaded = []
    for f in files:
        if f.endswith('.csv'):
            code = f[:-4]
            downloaded.append({"code": code, "name": country_map.get(code, code), "filename": f})
    return downloaded

@router.post('/map/download')
def download_map_data(payload: dict, background_tasks: BackgroundTasks):
    code = payload.get('code')
    if not code:
         raise HTTPException(status_code=400, detail='Country code required')

    # We can run this in background
    background_tasks.add_task(_download_country_data, code, RG_DATA_DIR)
    return {"status": "downloading", "country_code": code}

def _safe_map_data_path(filename: str) -> str:
    """Resolve a client-supplied filename strictly inside ``RG_DATA_DIR``."""
    if (
        not filename
        or os.path.basename(filename) != filename
        or '/' in filename
        or '\\' in filename
        or '..' in filename
        or '\x00' in filename
    ):
        raise HTTPException(status_code=400, detail='Invalid filename')

    base_dir = os.path.realpath(RG_DATA_DIR)
    file_path = os.path.realpath(os.path.join(base_dir, filename))
    # Also rejects symlinks inside RG_DATA_DIR that point outside it.
    if os.path.dirname(file_path) != base_dir:
        raise HTTPException(status_code=400, detail='Invalid filename')
    return file_path


@router.post('/map/upload')
async def upload_map_data(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    filename = file.filename or ''
    _safe_map_data_path(filename)
    if not filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail='Only CSV files are allowed')

    # Validate headers
    content = await file.read()
    # Need to read first line
    try:
        text_content = content.decode('utf-8')
    except UnicodeDecodeError:
         raise HTTPException(status_code=400, detail='Invalid encoding')

    lines = text_content.splitlines()
    if not lines:
        raise HTTPException(status_code=400, detail='Empty file')

    header = lines[0].strip().split(',')
    required = ['longitude','latitude','country','admin_1','admin_2','admin_3','admin_4']

    # Check if all required columns are present.
    if not all(col in header for col in required):
         raise HTTPException(status_code=400, detail=f'Missing required columns: {required}')

    # Save file
    if not os.path.exists(RG_DATA_DIR):
        os.makedirs(RG_DATA_DIR)

    file_path = _safe_map_data_path(filename)
    with open(file_path, 'wb') as f:
        f.write(content)

    return {"status": "success", "filename": filename}

@router.get('/map/files/{filename}')
def download_map_file(filename: str):
    if not os.path.exists(RG_DATA_DIR):
        raise HTTPException(status_code=404, detail='Data directory not found')

    file_path = _safe_map_data_path(filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail='File not found')

    return FileResponse(file_path, filename=filename, media_type='text/csv')

@router.delete('/map/files/{filename}')
def delete_map_file(filename: str):
    if not os.path.exists(RG_DATA_DIR):
        raise HTTPException(status_code=404, detail='Data directory not found')

    file_path = _safe_map_data_path(filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail='File not found')

    try:
        os.remove(file_path)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f'Error deleting file: {e}')

    return {"status": "success", "filename": filename}
