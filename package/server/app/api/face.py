from fastapi import APIRouter, Depends, HTTPException, Body, Query, Path, Request
from sqlalchemy.orm import Session

import app.schemas.photo
from app.api import deps
from app.dependencies import get_db, BaseResponse
from app.schemas import face as schemas
from app.crud import face as crud_face
from app.core.config_manager import config_manager
from typing import List, Optional, Dict, Any, Annotated
from pydantic import BaseModel
from uuid import UUID

from app.schemas.face import FaceIdentitySchema, RemovePhotosRequest, SetCoverRequest, MergeRequest, FaceIdentityCreate, AddPhotosToIdentityRequest

from app.db.models.photo import Photo
from app.db.models.face import Face
from app.db.models.user import User
from app.db.models.person_timeline import PersonTimelineHide
from app.service import person_timeline
from datetime import datetime, timedelta
import uuid

import logging

logger = logging.getLogger(__name__)

def _guard_clustering(request: Request, db: Session = Depends(get_db),
                      current_user: User = Depends(deps.get_current_user)):
    if request.url.path.endswith(("/clustering/status", "/clustering/reset", "/clustering/retry")):
        return
    from app.service.face_appearance_clusters import get_state
    if get_state(db, current_user.id).get("phase") in ("resetting", "failed"):
        raise HTTPException(409, "人物正在重新整理，请稍后重试")


router = APIRouter(dependencies=[Depends(_guard_clustering)])


@router.get("/clustering/status", response_model=BaseResponse[Dict[str, Any]])
def clustering_status(db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    from app.service.face_appearance_clusters import get_state
    return BaseResponse.success(get_state(db, current_user.id))


@router.post("/clustering/retry", response_model=BaseResponse[Dict[str, Any]])
def retry_clustering(db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    from app.service.face_appearance_clusters import retry_clustering as retry
    result = retry(db, current_user.id)
    from app.service.task_manager import TaskManager
    TaskManager.get_instance().start_worker_for_pending_tasks()
    return BaseResponse.success(result)


class ResetClusteringRequest(BaseModel):
    request_id: UUID


@router.post("/clustering/reset", response_model=BaseResponse[Dict[str, Any]])
def reset_clustering(payload: Optional[ResetClusteringRequest] = Body(None),
                     db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    from app.service.face_appearance_clusters import request_reset
    result = request_reset(db, current_user.id, payload.request_id if payload else None)
    from app.service.task_manager import TaskManager
    TaskManager.get_instance().start_worker_for_pending_tasks()
    return BaseResponse.success(result, msg="已开始重新整理人物")



@router.get("/photos/{photo_id}", response_model=BaseResponse[List[schemas.PhotoFace]])
def get_photo_faces(photo_id: UUID, db: Session = Depends(get_db),
                    current_user: User = Depends(deps.get_current_user)):
    from app.service.photo_faces import list_photo_faces
    return BaseResponse.success(list_photo_faces(db, photo_id, current_user.id))


@router.put("/photos/{photo_id}/{face_id}/identity", response_model=BaseResponse[dict])
def assign_photo_face(photo_id: UUID, face_id: int, payload: schemas.AssignPhotoFace,
                      db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    from app.service.photo_faces import assign_photo_face as assign
    assign(db, photo_id, face_id, payload.identity_id, current_user.id)
    return BaseResponse.success({"face_id": face_id})


@router.get("/photos/{photo_id}/{face_id}/similar", response_model=BaseResponse[schemas.SimilarFacesResult])
def search_similar_faces(
    photo_id: UUID, face_id: int,
    scope: schemas.SimilarFaceScope = "other", match: schemas.SimilarFaceMatch = "balanced",
    exclude_identity_id: Optional[UUID] = None,
    skip: int = Query(0, ge=0), limit: int = Query(60, ge=1, le=100),
    threshold: Annotated[Optional[float], Query(ge=0, le=1)] = None, include_confirmed: bool = False,
    db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user),
):
    from app.service.similar_faces import search_similar_faces as search
    return BaseResponse.success(search(
        db, photo_id, face_id, current_user.id, scope, match, exclude_identity_id, skip, limit,
        threshold=threshold, include_confirmed=include_confirmed,
    ))


@router.post("/photos/{photo_id}/{face_id}/similar/assign",
             response_model=BaseResponse[schemas.BatchFaceAssignmentResult])
def assign_similar_faces(
    photo_id: UUID, face_id: int, payload: schemas.AssignSimilarFaces,
    db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user),
):
    from app.service.similar_faces import assign_similar_faces as assign
    return BaseResponse.success(assign(db, photo_id, face_id, current_user.id, payload))


@router.post("/assignments/undo", response_model=BaseResponse[schemas.BatchFaceAssignmentResult])
def undo_face_assignment(
    payload: schemas.UndoFaceAssignment,
    db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user),
):
    from app.service.similar_faces import undo_face_assignment as undo
    return BaseResponse.success(undo(db, current_user.id, payload.undo_token))


class TimelineHideInput(BaseModel):
    start_at: datetime
    end_at: datetime


def _timeline_scope(db: Session, user: User, id: UUID, with_id: Optional[UUID]):
    return person_timeline.scope(db, user.id, id, with_id)


@router.get("/identities/{id}/timeline", response_model=BaseResponse[dict])
def get_person_timeline(id: UUID, with_id: Optional[UUID] = None,
                        db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    first, second, people = _timeline_scope(db, current_user, id, with_id)
    result = person_timeline.timeline(db, current_user.id, first, second, people)
    result["people"].sort(key=lambda person: person["id"] != str(id))
    return BaseResponse.success(result)


@router.get("/identities/{id}/timeline/years/{year}", response_model=BaseResponse[dict])
def get_person_timeline_year(id: UUID, year: int, with_id: Optional[UUID] = None,
                             skip: int = Query(0, ge=0), limit: int = Query(60, ge=1, le=200),
                             db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    first, second, _ = _timeline_scope(db, current_user, id, with_id)
    return BaseResponse.success(person_timeline.year_detail(db, current_user.id, first, second, year, skip, limit))


@router.get("/identities/{id}/timeline/hidden", response_model=BaseResponse[list[dict]])
def list_person_timeline_hides(id: UUID, with_id: Optional[UUID] = None,
                               db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    import bisect

    first, second, _ = _timeline_scope(db, current_user, id, with_id)
    rows = db.query(PersonTimelineHide).filter_by(owner_id=current_user.id, person_a_id=first, person_b_id=second).order_by(PersonTimelineHide.start_at.desc()).all()
    if not rows:
        return BaseResponse.success([])
    base_q = person_timeline.photo_query(db, current_user.id, first, second, include_hidden=True)
    if len(rows) == 1:
        row = rows[0]
        return BaseResponse.success([{
            "id": str(row.id),
            "start_at": row.start_at.isoformat(),
            "end_at": row.end_at.isoformat(),
            "photo_count": base_q.filter(Photo.photo_time >= row.start_at, Photo.photo_time < row.end_at).count(),
        }])
    photo_times = sorted(
        t
        for (t,) in base_q.with_entities(Photo.photo_time).all()
        if t is not None
    )
    return BaseResponse.success([{
        "id": str(row.id), "start_at": row.start_at.isoformat(), "end_at": row.end_at.isoformat(),
        "photo_count": bisect.bisect_left(photo_times, row.end_at) - bisect.bisect_left(photo_times, row.start_at),
    } for row in rows])


@router.post("/identities/{id}/timeline/hidden", response_model=BaseResponse[dict])
def hide_person_timeline_segment(id: UUID, payload: TimelineHideInput, with_id: Optional[UUID] = None,
                                 dry_run: bool = False, db: Session = Depends(get_db),
                                 current_user: User = Depends(deps.get_current_user)):
    first, second, _ = _timeline_scope(db, current_user, id, with_id)
    if payload.start_at >= payload.end_at or payload.end_at - payload.start_at > timedelta(days=31):
        raise HTTPException(status_code=400, detail="时间范围无效或超过 31 天")
    affected = person_timeline.photo_query(db, current_user.id, first, second, include_hidden=True).filter(
        Photo.photo_time >= payload.start_at, Photo.photo_time < payload.end_at)
    count = affected.count()
    if dry_run:
        return BaseResponse.success({"photo_count": count,
                                     "photos": [person_timeline.photo_dict(row) for row in affected.order_by(Photo.photo_time).limit(20).all()]})
    row = PersonTimelineHide(id=uuid.uuid4(), owner_id=current_user.id, person_a_id=first,
                             person_b_id=second, start_at=payload.start_at, end_at=payload.end_at)
    db.add(row)
    db.commit()
    return BaseResponse.success({"id": str(row.id), "photo_count": count})


@router.delete("/identities/{id}/timeline/hidden/{rule_id}", response_model=BaseResponse[dict])
def restore_person_timeline_segment(id: UUID, rule_id: UUID, with_id: Optional[UUID] = None,
                                    db: Session = Depends(get_db), current_user: User = Depends(deps.get_current_user)):
    first, second, _ = _timeline_scope(db, current_user, id, with_id)
    row = db.query(PersonTimelineHide).filter_by(id=rule_id, owner_id=current_user.id,
        person_a_id=first, person_b_id=second).first()
    if not row:
        raise HTTPException(status_code=404, detail="隐藏片段不存在")
    db.delete(row)
    db.commit()
    return BaseResponse.success({"restored": True})

def _face_cluster_service():
    """延迟导入 FaceClusterService：face_cluster 顶层导入 sklearn.cluster
    （~0.8s），只在真正需要重扫人物时才加载。"""
    from app.service.face_cluster import FaceClusterService
    return FaceClusterService

@router.post("/identities", response_model=BaseResponse[FaceIdentitySchema], summary="创建新人物", description="创建一个新的人物记录")
def create_identity(
    payload: FaceIdentityCreate = Body(..., description="人物信息"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    创建新人物。
    """
    data = crud_face.create_identity(db, payload, owner_id=current_user.id)
    return BaseResponse(code=200, msg="创建成功", data=data)

@router.post("/identities/{id}/add-photos", summary="添加照片到人物", description="将选中的照片添加到指定人物相册中")
async def add_photos_to_identity(
    id: UUID = Path(..., description="人物ID"),
    payload: AddPhotosToIdentityRequest = Body(..., description="要添加的照片列表"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    将选中的照片添加到人物相册中。
    1. 如果照片中包含人脸，则选择与人物相似度最高的人脸进行关联。
    2. 如果照片中不包含人脸，则触发AI识别人脸。
       - 如果识别到人脸，则添加到人物相册中。
       - 如果没有识别到人脸，则创建一个新的人脸记录并与人物关联（特征值为空，置信度为1）。
    """
    identity = crud_face.get_identity(db, id, owner_id=current_user.id)
    if not identity:
        raise HTTPException(status_code=404, detail="Identity not found")
    
    from app.service.face_appearance_clusters import lock_owner, set_identity
    lock_owner(db, current_user.id)
    count = 0
    
    # Use distinct appearance samples when choosing a face in a group photo.
    assigned_faces = db.query(Face).join(Photo).filter(
        Face.face_identity_id == id,
        Face.is_deleted == False,
        Face.face_feature.isnot(None),
        Photo.owner_id == current_user.id
    ).all()
    
    identity_centers = None
    if assigned_faces:
        import numpy as np

        embeddings = [np.array(f.face_feature) for f in assigned_faces]
        if embeddings:
            valid = [embedding / np.linalg.norm(embedding) for embedding in embeddings
                     if np.linalg.norm(embedding) > 0]
            if valid:
                identity_centers = np.stack(valid)
            
    for photo_id in payload.photo_ids:
        photo = db.query(Photo).get(photo_id)
        if not photo or photo.owner_id != current_user.id:
            continue
            
        # 2. 检查该照片是否已有人脸
        faces = db.query(Face).filter(Face.photo_id == photo_id, Face.is_deleted == False).all()
        
        if not faces:
            # 3. 如果没有人脸，触发AI识别
            try:
                # process_single_photo 是异步的，会更新数据库
                # 传入 None 作为 task_manager，因为这里不需要创建新任务
                # await process_single_photo(None, photo, db)
                
                # 重新查询人脸
                faces = db.query(Face).filter(Face.photo_id == photo_id, Face.is_deleted == False).all()
            except Exception as e:
                logger.error(f"Failed to process photo {photo_id}: {e}")
                # AI处理失败，视为无人脸，继续下面的逻辑创建默认人脸
                pass
        
        if faces:
            # 4. 如果有人脸（原有或AI识别出），选择最佳匹配
            best_face = None
            if identity_centers is not None:
                # 找余弦距离最近的
                min_dist = 2.0
                for face in faces:
                    if face.face_feature is None:
                        continue
                    # 确保向量维度一致
                    import numpy as np

                    feat = np.array(face.face_feature)
                    norm = np.linalg.norm(feat)
                    if norm > 0:
                        feat = feat / norm
                        dist = 1.0 - float(np.max(identity_centers @ feat))
                        if dist < min_dist:
                            min_dist = dist
                            best_face = face
            
            if not best_face:
                # 如果没有中心向量或无法计算距离，选择面积最大的人脸
                max_area = -1
                for face in faces:
                    area = 0
                    if face.face_rect and len(face.face_rect) == 4:
                        w = face.face_rect[2] - face.face_rect[0]
                        h = face.face_rect[3] - face.face_rect[1]
                        area = w * h
                    
                    if area > max_area:
                        max_area = area
                        best_face = face
                        
                # 如果还是没有（例如face_rect为空），选第一个
                if not best_face and faces:
                    best_face = faces[0]
            
            if best_face:
                # 关联到人物
                set_identity(db, best_face, id, current_user.id)
                # 可以选择设置 recognize_confidence，这里设为 1.0 表示手动确认
                best_face.recognize_confidence = 1.0
                db.add(best_face)
                count += 1
                
        else:
            # 5. 如果仍然没有人脸（AI未识别到），创建默认人脸
            dummy_face = Face(
                photo_id=photo_id,
                face_identity_id=id,
                face_feature=None,
                face_rect=None,
                face_confidence=1.0,
                recognize_confidence=1.0
            )
            db.add(dummy_face)
            count += 1
            
    db.commit()
    from app.crud.album import trigger_conditional_albums_update
    trigger_conditional_albums_update(db, current_user.id, payload.photo_ids)
    return BaseResponse(code=200, msg="添加成功", data={"status": "success", "count": count})

@router.put("/identities/{id}", response_model=BaseResponse[FaceIdentitySchema], summary="更新人物信息", description="修改人物的显示名称、描述和标签")
def update_identity(
    id: UUID = Path(..., description="人物ID"),
    payload: schemas.FaceIdentityUpdate = Body(..., description="人物更新信息"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    更新人物信息（名称、描述、标签）。
    """
    updated_identity = crud_face.update_identity(db, id, payload, owner_id=current_user.id)
    if not updated_identity:
        raise HTTPException(status_code=404, detail="Identity not found")

    return BaseResponse(code=200, msg="更新成功", data=updated_identity)

@router.get("/identities", response_model=BaseResponse[List[FaceIdentitySchema]],summary="获取人物列表", description="获取所有已识别的人物列表，支持分页，返回包含封面信息和照片数量的人物对象")
def list_identities(
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(20, ge=1, le=10000, description="每页数量"),
    types: List[str] = Query(["named", "unnamed"], alias="types" , description="人物类型筛选：named, unnamed, hidden"),
    min_photos: Optional[int] = Query(None, ge=0, description="显式指定时按数量筛选；不传时已命名人物全部显示，未命名人物使用聚类最低照片数配置"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    获取人物列表，包含每个人的封面照片和照片总数。
    """
    # 显式传入的 min_photos 优先（供测试/管理端绕过用户配置），否则回退到用户配置
    include_named_below_threshold = min_photos is None
    if min_photos is None:
        min_photos = config_manager.get_user_config(current_user.id, db).ai.face_recognition_min_photos
    from app.core.read_cache import cached_read

    types_key = tuple(sorted(types or []))
    data = cached_read(
        db,
        ("faces_identities", str(current_user.id), skip, limit, min_photos, include_named_below_threshold, types_key),
        lambda: crud_face.get_identities_with_details(
            db,
            skip=skip,
            limit=limit,
            min_photos=min_photos,
            visibility_types=types,
            owner_id=current_user.id,
            include_named_below_threshold=include_named_below_threshold,
        ),
        ttl_seconds=60.0,
        namespace="faces",
    )
    return BaseResponse(code=200, msg="获取成功", data=data)


@router.get("/identities/{id}", response_model=BaseResponse[FaceIdentitySchema], summary="获取单个人物详情", description="获取指定人物的名称、标签、活跃照片计数与封面信息（含隐藏人物）")
def get_identity_detail(
    id: UUID = Path(..., description="人物ID"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    """获取单个人物详情，避免详情页与编辑弹窗拉取全量人物列表。"""
    identity = crud_face.get_identity_with_details(db, id, owner_id=current_user.id)
    if not identity:
        raise HTTPException(status_code=404, detail="Identity not found")
    return BaseResponse.success(identity)


@router.get("/identities/{id}/photos",response_model=BaseResponse[List[app.schemas.photo.Photo]] ,summary="获取人物照片列表", description="获取指定人物下的所有照片")
def get_identity_photos(
    id: UUID = Path(..., description="人物ID"),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(50, ge=1, description="每页数量"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    获取指定人物关联的所有照片列表。
    """
    data = crud_face.get_identity_photos(db, id, skip=skip, limit=limit, owner_id=current_user.id)
    return BaseResponse(code=200, msg="获取成功", data=data)


@router.get("/group-albums", response_model=BaseResponse[List[schemas.GroupAlbumItem]], summary="获取合影组合相册列表", description="按同框人物组合聚合的合影相册：组合成员均为满足展示阈值的可展示人物，每张封面照片为该组合最新一张合影")
def list_group_albums(
    min_photos: Optional[int] = Query(None, ge=0, description="单人展示阈值（组合成员的照片数下限）；不传时取用户配置 ai.face_recognition_min_photos"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    获取合影组合相册列表。组合 = 一组经常同框出现的可展示人物；
    相册照片 = 同时包含该组全部成员的照片。
    """
    if min_photos is None:
        min_photos = config_manager.get_user_config(current_user.id, db).ai.face_recognition_min_photos
    from app.core.read_cache import cached_read

    data = cached_read(
        db,
        ("faces_group_albums", str(current_user.id), min_photos),
        lambda: crud_face.get_group_albums(db, min_photos=min_photos, owner_id=current_user.id),
        ttl_seconds=60.0,
        namespace="faces",
    )
    return BaseResponse(code=200, msg="获取成功", data=data)


@router.get("/group-albums/photos", response_model=BaseResponse[List[app.schemas.photo.Photo]], summary="获取合影组合相册的照片", description="返回同时包含指定全部人物的照片，按拍摄时间倒序")
def list_group_album_photos(
    identity_ids: List[UUID] = Query(..., alias="identity_ids", description="组合成员的人物ID列表（>= 2 个）"),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(50, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    获取指定人物组合的合影照片（同时包含全部成员）。
    """
    data = crud_face.get_group_album_photos(
        db,
        identity_ids=identity_ids,
        skip=skip,
        limit=limit,
        owner_id=current_user.id
    )
    return BaseResponse(code=200, msg="获取成功", data=data)

@router.delete("/identities/{id}", summary="删除人物", description="删除指定人物，但保留其关联的照片（解除关联）")
def delete_identity(
    id: UUID = Path(..., description="人物ID"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    删除人物。
    注意：这会直接删除人物记录，并将关联的人脸数据中的 identity_id 置为 NULL（解除关联）。
    """
    if not crud_face.delete_identity(db, id, owner_id=current_user.id):
        return BaseResponse(code=404, msg="Identity not found", data=None)
    
    from app.crud.album import trigger_conditional_albums_update
    # 删除人物影响的照片不好直接获取，传 None 触发全量扫描
    trigger_conditional_albums_update(db, current_user.id, None)
    return BaseResponse(code=200, msg="删除成功", data={"status": "success"})

@router.post("/identities/{id}/remove-photos", summary="从人物中移除照片", description="将指定照片从该人物中移除（解除人脸关联）")
def remove_photos_from_identity(
    id: UUID = Path(..., description="人物ID"),
    payload: RemovePhotosRequest = Body(..., description="要移除的照片列表"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    批量从人物中移除照片。
    """
    if not crud_face.get_identity(db, id, owner_id=current_user.id):
        return BaseResponse(code=404, msg="Identity not found", data=None)
    
    count = crud_face.remove_photos_from_identity(db, id, payload.photo_ids, owner_id=current_user.id)
    from app.crud.album import trigger_conditional_albums_update
    trigger_conditional_albums_update(db, current_user.id, payload.photo_ids)
    return BaseResponse(code=200, msg="移除成功", data={"status": "success", "count": count})

@router.put("/identities/{id}/cover", summary="设置人物封面", description="将指定照片设为该人物的封面照片")
def set_identity_cover(
    id: UUID = Path(..., description="人物ID"),
    payload: SetCoverRequest = Body(..., description="封面设置请求"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    设置人物的封面照片。
    系统会自动查找该照片中属于该人物的人脸，并将其ID设为默认人脸ID。
    """
    if not crud_face.get_identity(db, id, owner_id=current_user.id):
        return BaseResponse(code=404, msg="Identity not found", data=None)
    
    if not crud_face.set_identity_cover(db, id, payload.photo_id, owner_id=current_user.id):
        return BaseResponse(code=404, msg="Face not found in this photo for this identity", data=None)

    return BaseResponse(code=200, msg="设置成功", data={"status": "success"})

@router.post("/identities/merge", summary="合并人物", description="将多个源人物合并到一个目标人物中")
def merge_identities(
    payload: MergeRequest = Body(..., description="合并请求"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    合并人物。
    """
    if not crud_face.merge_identities(db, payload.target_id, payload.source_ids,
                                      owner_id=current_user.id, identity_name=payload.identity_name):
         raise HTTPException(status_code=400, detail="Merge failed")

    from app.crud.album import trigger_conditional_albums_update
    # 难以获取所有影响的 photo_ids，传 None 触发全量扫描
    trigger_conditional_albums_update(db, current_user.id, None)
    return BaseResponse(code=200, msg="合并成功", data={"status": "success"})

@router.post("/identities/{id}/rescan", summary="重新扫描人物人脸", description="根据当前人物的人脸中心，重新扫描未分配的人脸并尝试关联")
def rescan_identity(
    id: UUID = Path(..., description="人物ID"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user)
):
    """
    重新扫描人物人脸，将符合条件的人脸关联到该人物。
    """
    if not crud_face.get_identity(db, id, owner_id=current_user.id):
        raise HTTPException(status_code=404, detail="Identity not found")
        
    try:
        from app.service.face_cluster import FaceRescanError
        service = _face_cluster_service()(db, user_id=current_user.id)
        result = service.rescan_identity(id, owner_id=current_user.id)
    except FaceRescanError as exc:
        raise HTTPException(status_code=500, detail="Face identity rescan failed") from exc

    from app.crud.album import trigger_conditional_albums_update
    affected_photo_ids = [UUID(photo_id) for photo_id in result.pop("affected_photo_ids", [])]
    if affected_photo_ids:
        trigger_conditional_albums_update(db, current_user.id, affected_photo_ids)
    return BaseResponse(code=200, msg="扫描成功", data=result)


@router.post("/identities/{id}/rescan/preview", summary="预览人物重新扫描结果", description="扫描全部有效人脸并返回待新增、改归属和待移出候选，不修改数据")
def preview_identity_rescan(
    id: UUID = Path(..., description="人物ID"),
    threshold: Annotated[Optional[float], Query(ge=0, le=1, description="本次查找的最大余弦距离")] = None,
    removal_threshold: Annotated[Optional[float], Query(ge=0, le=1, description="本次查找的最小移出距离")] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    if not crud_face.get_identity(db, id, owner_id=current_user.id):
        raise HTTPException(status_code=404, detail="Identity not found")

    try:
        from app.service.face_cluster import FaceRescanError
        service = _face_cluster_service()(db, user_id=current_user.id)
        result = service.preview_identity_rescan(id, owner_id=current_user.id,
            **({"threshold": threshold} if threshold is not None else {}),
            **({"removal_threshold": removal_threshold} if removal_threshold is not None else {}))
    except FaceRescanError as exc:
        raise HTTPException(status_code=500, detail="Face identity rescan preview failed") from exc
    return BaseResponse(code=200, msg="扫描预览成功", data=result)


@router.post("/identities/{id}/rescan/apply", summary="应用人物重新扫描结果", description="重新校验候选项后，在一个事务中应用用户确认的新增和移出操作")
def apply_identity_rescan(
    payload: schemas.FaceRescanApplyRequest,
    id: UUID = Path(..., description="人物ID"),
    db: Session = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
):
    if not crud_face.get_identity(db, id, owner_id=current_user.id):
        raise HTTPException(status_code=404, detail="Identity not found")

    try:
        from app.service.face_cluster import FaceRescanConflictError, FaceRescanError
        service = _face_cluster_service()(db, user_id=current_user.id)
        result = service.apply_identity_rescan(
            id,
            owner_id=current_user.id,
            add_face_ids=payload.add_face_ids,
            remove_face_ids=payload.remove_face_ids,
            **({"threshold": payload.threshold} if payload.threshold is not None else {}),
            **({"removal_threshold": payload.removal_threshold} if payload.removal_threshold is not None else {}),
        )
    except FaceRescanConflictError as exc:
        raise HTTPException(status_code=409, detail="Face rescan candidates changed; preview again") from exc
    except FaceRescanError as exc:
        raise HTTPException(status_code=500, detail="Face identity rescan apply failed") from exc

    from app.crud.album import trigger_conditional_albums_update
    affected_photo_ids = [UUID(photo_id) for photo_id in result.pop("affected_photo_ids", [])]
    if affected_photo_ids:
        trigger_conditional_albums_update(db, current_user.id, affected_photo_ids)
    return BaseResponse(code=200, msg="重新扫描结果已应用", data=result)
