from operator import rshift
from typing import Dict, List, Optional
from uuid import UUID
from sqlalchemy.orm import Session, load_only
from sqlalchemy import func, desc
import sqlalchemy as sa

from app.crud.photo_visibility import covering_visible_photo, visible_photo
from app.db.sql import in_uuid_values, is_sqlite_session
from app.db.models.face import Face, FaceIdentity
from app.db.models.person_timeline import PersonTimelineHide
from app.db.models.photo import Photo
from app.schemas import face as schemas
from app.core.config_manager import config_manager
import logging

from app.schemas.face import FaceIdentitySchema

logger = logging.getLogger(__name__)


def _identity_photo_counts(db, owner_id=None, photo_id=None, active_only=False):
    """Count narrow face relations via covering indexes without touching feature vectors."""
    faces_tbl = Face.__table__
    photos_tbl = Photo.__table__
    use_sqlite = is_sqlite_session(db)
    query = db.query(
        faces_tbl.c.face_identity_id.label("face_identity_id"),
        func.count(sa.distinct(faces_tbl.c.photo_id)).label("count"),
    ).filter(faces_tbl.c.face_identity_id.isnot(None))
    if use_sqlite and active_only and photo_id is None:
        query = query.with_hint(faces_tbl, "INDEXED BY ix_faces_identity_alive", dialect_name="sqlite")
    if photo_id:
        query = query.filter(faces_tbl.c.photo_id == photo_id)
    if active_only:
        # Match ix_faces_identity_alive's partial predicate and columns for a covering scan.
        query = query.filter(faces_tbl.c.is_deleted == sa.literal_column("false"))
    if owner_id:
        if use_sqlite and photo_id is None:
            # On single-user / desktop SQLite libraries 99%+ of photos are visible.
            # Scanning the tiny complement set (other-owner / deleted / hidden / vaulted)
            # inside ix_photos_owner_visible_id avoids materializing and indexing 80k+
            # visible UUIDs on cold queries and prevents non-covering index hijacking.
            def _cov_select(cond):
                return (
                    sa.select(photos_tbl.c.id)
                    .with_hint(photos_tbl, "INDEXED BY ix_photos_owner_visible_id", dialect_name="sqlite")
                    .where(cond)
                )

            excluded_branches = [
                _cov_select(photos_tbl.c.owner_id.is_(None)),
                _cov_select(photos_tbl.c.owner_id < owner_id),
                _cov_select(photos_tbl.c.owner_id > owner_id),
            ]
            if active_only:
                excluded_branches.extend([
                    _cov_select(sa.and_(photos_tbl.c.owner_id == owner_id, photos_tbl.c.is_deleted == sa.true())),
                    _cov_select(sa.and_(
                        photos_tbl.c.owner_id == owner_id,
                        photos_tbl.c.is_deleted == sa.false(),
                        photos_tbl.c.is_hidden == sa.true(),
                    )),
                    _cov_select(sa.and_(
                        photos_tbl.c.owner_id == owner_id,
                        photos_tbl.c.is_deleted == sa.false(),
                        photos_tbl.c.is_hidden == sa.false(),
                        photos_tbl.c.vault_id.isnot(None),
                    )),
                ])
            excluded = (
                sa.union_all(*excluded_branches)
                .cte("identity_excluded_photos")
                .prefix_with("MATERIALIZED", dialect="sqlite")
            )
            query = query.filter(~sa.exists(sa.select(1).where(excluded.c.id == faces_tbl.c.photo_id)))
        elif use_sqlite and photo_id is not None:
            single_conds = [
                photos_tbl.c.owner_id == owner_id,
                photos_tbl.c.id == photo_id,
            ]
            if active_only:
                single_conds.extend([
                    photos_tbl.c.is_deleted == sa.false(),
                    covering_visible_photo(photos_tbl.c),
                ])
            single_photo = (
                sa.select(1)
                .select_from(photos_tbl)
                .with_hint(photos_tbl, "INDEXED BY ix_photos_owner_visible_id", dialect_name="sqlite")
                .where(*single_conds)
            )
            query = query.filter(sa.exists(single_photo))
        else:
            photos = sa.select(photos_tbl.c.id).where(photos_tbl.c.owner_id == owner_id)
            if active_only:
                photos = photos.where(
                    photos_tbl.c.is_deleted == sa.false(),
                    covering_visible_photo(photos_tbl.c),
                )
            visible = photos.cte("identity_owner_photos").prefix_with("MATERIALIZED", dialect="sqlite")
            query = query.filter(sa.exists(sa.select(1).where(visible.c.id == faces_tbl.c.photo_id)))
    return query.group_by(faces_tbl.c.face_identity_id).subquery()

# Face Operations
def create_face(db: Session, obj_in: schemas.FaceCreate) -> Face:
    db_obj = Face(
        photo_id=obj_in.photo_id,
        face_identity_id=obj_in.face_identity_id,
        face_rect=obj_in.face_rect,
        face_confidence=obj_in.face_confidence,
        recognize_confidence=obj_in.recognize_confidence,
        face_feature=obj_in.face_feature
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj

def get_face(db: Session, face_id: int, owner_id: Optional[UUID] = None) -> Optional[Face]:
    query = db.query(Face).filter(Face.id == face_id, Face.is_deleted == False)
    if owner_id:
        query = query.join(Photo).filter(Photo.owner_id == owner_id)
    return query.first()

def get_faces(db: Session, skip: int = 0, limit: int = 100, owner_id: Optional[UUID] = None) -> List[Face]:
    query = db.query(Face).filter(Face.is_deleted == False)
    if owner_id:
        query = query.join(Photo).filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo())
    return query.offset(skip).limit(limit).all()

def update_face(db: Session, face_id: int, obj_in: schemas.FaceUpdate, owner_id: Optional[UUID] = None, *, commit: bool = True) -> Optional[Face]:
    db_obj = get_face(db, face_id, owner_id)
    if not db_obj:
        return None

    update_data = obj_in.model_dump(exclude_unset=True)
    membership_changed = any(key in update_data for key in ("face_identity_id", "face_feature", "is_deleted"))
    resolved_owner = owner_id
    if membership_changed:
        from app.service.face_appearance_clusters import lock_owner, set_identity, detach, changed
        resolved_owner = owner_id or db.query(Photo.owner_id).filter(Photo.id == db_obj.photo_id).scalar()
        lock_owner(db, resolved_owner)
        if "face_feature" in update_data or "is_deleted" in update_data:
            detach(db, db_obj)
    identity_id = update_data.pop("face_identity_id", db_obj.face_identity_id)
    for field, value in update_data.items():
        setattr(db_obj, field, value)
    if membership_changed:
        if not db_obj.is_deleted:
            set_identity(db, db_obj, identity_id, resolved_owner)
        else:
            changed(db, resolved_owner)
        if "face_feature" in update_data:
            from app.service.face_vector_cache import face_vector_cache
            face_vector_cache.invalidate(resolved_owner)

    db.add(db_obj)
    identity = db.query(FaceIdentity).get(db_obj.face_identity_id)
    if identity and not identity.default_face_id:
        identity.default_face_id = db_obj.id
    if commit:
        db.commit()
        db.refresh(db_obj)
    else:
        db.flush()
    return db_obj

def delete_face(db: Session, face_id: int, owner_id: Optional[UUID] = None) -> Optional[Face]:
    """
    Delete a face record.
    Fix: When deleting a face, check if it is the default face for its identity.
    If so, try to find another face to set as default.
    """
    face = get_face(db, face_id, owner_id)
    if not face:
        return None
    
    handle_face_deletion_dependency(db, face)
    
    db.delete(face)
    db.commit()
    return face

def delete_faces(db: Session, face_ids: List[int], owner_id: Optional[UUID] = None):
    """
    Delete multiple face records.
    """
    for face_id in face_ids:
        delete_face(db, face_id, owner_id)

def handle_face_deletion_dependency(db: Session, face: Face):
    """
    Check if the face is the default face for its identity.
    If so, update the identity's default_face_id to another face.
    """
    if face.face_cluster_id:
        from app.service.face_appearance_clusters import detach, changed, lock_owner
        owner = db.query(Photo.owner_id).filter(Photo.id == face.photo_id).scalar()
        lock_owner(db, owner)
        detach(db, face)
        changed(db, owner)
    if face.face_identity_id:
        identity = db.query(FaceIdentity).get(face.face_identity_id)
        if identity and identity.default_face_id == face.id:
            # Find another face for this identity
            # Exclude the current face and deleted faces
            next_face = db.query(Face).filter(
                Face.face_identity_id == identity.id,
                Face.id != face.id,
                Face.is_deleted == False
            ).order_by(Face.create_time.desc()).first()
            
            if next_face:
                identity.default_face_id = next_face.id
                logger.info(f"Updated default_face_id for identity {identity.id} to {next_face.id} (was {face.id})")
            else:
                # No other faces, set to None
                identity.default_face_id = None
                logger.info(f"Set default_face_id for identity {identity.id} to None (was {face.id})")
            
            db.add(identity)
            # Commit is handled by caller or we can flush here
            db.flush()

# FaceIdentity Operations
def create_identity(db: Session, obj_in: schemas.FaceIdentityCreate, owner_id: UUID) -> FaceIdentity:
    from app.service.face_appearance_clusters import lock_owner
    if owner_id:
        lock_owner(db, owner_id)
    db_obj = FaceIdentity(
        identity_name=obj_in.identity_name,
        owner_id=owner_id
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj

def get_identity(db: Session, identity_id: UUID, owner_id: Optional[UUID] = None) -> Optional[FaceIdentity]:
    query = db.query(FaceIdentity).filter(FaceIdentity.id == identity_id, FaceIdentity.is_deleted == False)
    if owner_id:
        query = query.filter(FaceIdentity.owner_id == owner_id)
    return query.first()

def get_identities(db: Session, skip: int = 0, limit: int = 100, owner_id: Optional[UUID] = None) -> List[FaceIdentity]:
    query = db.query(FaceIdentity).filter(FaceIdentity.is_deleted == False)
    if owner_id:
        query = query.filter(FaceIdentity.owner_id == owner_id)
    return query.offset(skip).limit(limit).all()

def update_identity(db: Session, identity_id: UUID, obj_in: schemas.FaceIdentityUpdate, owner_id: Optional[UUID] = None) -> Optional[FaceIdentity]:
    from app.service.face_appearance_clusters import lock_owner
    if owner_id:
        lock_owner(db, owner_id)
    db_obj = get_identity(db, identity_id, owner_id)
    if not db_obj:
        return None

    update_data = obj_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_obj, field, value)
    print(update_data)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj

def delete_identity(db: Session, identity_id: UUID, owner_id: Optional[UUID] = None) -> bool:
    from app.service.face_appearance_clusters import lock_owner, changed
    from app.db.models.face import FaceCluster
    if owner_id:
        lock_owner(db, owner_id)
    identity = get_identity(db, identity_id, owner_id)
    if not identity:
        return False

    db.query(FaceCluster).filter(
        FaceCluster.owner_id == identity.owner_id, FaceCluster.identity_id == identity_id,
    ).update({FaceCluster.identity_id: None, FaceCluster.status: "pending",
              FaceCluster.revision: FaceCluster.revision + 1}, synchronize_session="fetch")
    changed(db, identity.owner_id)
    for model in (PersonTimelineHide,):
        db.query(model).filter(
            model.owner_id == identity.owner_id,
            sa.or_(model.person_a_id == identity_id, model.person_b_id == identity_id),
        ).delete(synchronize_session=False)
    db.delete(identity)
    db.commit()
    return True

def get_identities_with_details(
    db: Session,
    skip: int = 0,
    limit: int = 20,
    min_photos: int = 0,
    photo_id: Optional[UUID] = None,
    visibility_types: Optional[List[str]] = None,
    owner_id: Optional[UUID] = None,
    include_named_below_threshold: bool = False,
) -> List[FaceIdentitySchema]:
    # 1. 子查询：统计每个人脸身份的人脸数（按photo_id筛选并去重）。
    # active_only：与详情页照片列表/合影相册同口径，排除软删除照片与软删除人脸，
    # 否则删除进回收站的照片仍计入列表数量，与详情页不一致（REQ-266）。
    face_counts_subq = _identity_photo_counts(db, owner_id, photo_id, active_only=True)

    # 2. 主查询：先在窄索引与聚合计数上完成过滤、排序与 LIMIT 分页，
    #    仅对命中的 Top-N 人物回填默认人脸与封面照片，避免全量关联触发 SQLite 4KB 向量溢出页追读。
    if isinstance(db, Session):
        ident_tbl = FaceIdentity.__table__
        use_sqlite = is_sqlite_session(db)
        top_count_cond = func.coalesce(face_counts_subq.c.count, 0) >= min_photos
        if include_named_below_threshold:
            top_count_cond = sa.or_(top_count_cond, sa.and_(
                func.length(func.trim(ident_tbl.c.identity_name)) > 0,
                ident_tbl.c.identity_name != '未命名',
            ))
        if visibility_types and "hidden" in visibility_types:
            top_count_cond = sa.or_(top_count_cond, ident_tbl.c.is_hidden.is_(True))

        top_stmt = sa.select(
            ident_tbl.c.id.label("identity_id"),
            ident_tbl.c.is_hidden.label("sort_hidden"),
            func.coalesce(face_counts_subq.c.count, 0).label("count"),
            face_counts_subq.c.count.label("raw_count"),
        ).select_from(
            ident_tbl.outerjoin(face_counts_subq, ident_tbl.c.id == face_counts_subq.c.face_identity_id)
        ).where(top_count_cond)

        if owner_id:
            if use_sqlite:
                top_stmt = top_stmt.with_hint(
                    ident_tbl, "INDEXED BY ix_face_identities_owner_list", dialect_name="sqlite"
                )
            top_stmt = top_stmt.where(ident_tbl.c.owner_id == owner_id)
        top_stmt = top_stmt.where(ident_tbl.c.is_deleted == sa.false())

        if visibility_types:
            conditions = []
            if 'named' in visibility_types:
                conditions.append(sa.and_(ident_tbl.c.is_hidden == sa.false(), ident_tbl.c.identity_name != '未命名'))
            if 'unnamed' in visibility_types:
                conditions.append(sa.and_(ident_tbl.c.is_hidden == sa.false(), ident_tbl.c.identity_name == '未命名'))
            if 'hidden' in visibility_types:
                conditions.append(ident_tbl.c.is_hidden == sa.true())
            top_stmt = top_stmt.where(sa.or_(*conditions) if conditions else sa.false())

        if photo_id:
            top_stmt = top_stmt.where(face_counts_subq.c.count.isnot(None))

        top_subq = (
            top_stmt.order_by(
                ident_tbl.c.is_hidden.asc(),
                face_counts_subq.c.count.desc().nullslast(),
                ident_tbl.c.id.asc(),
            )
            .offset(skip)
            .limit(limit)
            .subquery("top_identities")
        )

        query = (
            db.query(
                FaceIdentity,
                top_subq.c.count.label("count"),
                Face,
                Photo,
            )
            .select_from(top_subq)
            .join(FaceIdentity, FaceIdentity.id == top_subq.c.identity_id)
            .outerjoin(Face, FaceIdentity.default_face_id == Face.id)
            .outerjoin(Photo, sa.and_(Face.photo_id == Photo.id, visible_photo()))
            .order_by(
                top_subq.c.sort_hidden.asc(),
                top_subq.c.raw_count.desc().nullslast(),
                FaceIdentity.id.asc(),
            )
            .options(
                load_only(
                    Face.id,
                    Face.photo_id,
                    Face.face_rect,
                    Face.face_confidence,
                    Face.recognize_confidence,
                )
            )
        )
        if use_sqlite:
            query = query.with_hint(Face, "INDEXED BY ix_faces_cover_sqlite", dialect_name="sqlite")
    else:
        count_condition = func.coalesce(face_counts_subq.c.count, 0) >= min_photos
        if include_named_below_threshold:
            count_condition = sa.or_(count_condition, sa.and_(
                func.length(func.trim(FaceIdentity.identity_name)) > 0,
                FaceIdentity.identity_name != '未命名',
            ))
        if visibility_types and "hidden" in visibility_types:
            # The explicit hidden filter is also the recovery entry for empty identities.
            count_condition = sa.or_(count_condition, FaceIdentity.is_hidden.is_(True))
        query = db.query(
            FaceIdentity,
            func.coalesce(face_counts_subq.c.count, 0).label("count"),  # 空值转0
            Face,
            Photo
        ).outerjoin(
            face_counts_subq, FaceIdentity.id == face_counts_subq.c.face_identity_id
        ).outerjoin(
            Face, FaceIdentity.default_face_id == Face.id
        ).outerjoin(
            Photo, sa.and_(Face.photo_id == Photo.id, visible_photo())
        ).filter(
            count_condition
        )

        if owner_id:
            query = query.filter(FaceIdentity.owner_id == owner_id)
        query = query.filter(FaceIdentity.is_deleted == False)

        if visibility_types:
            conditions = []
            if 'named' in visibility_types:
                conditions.append(sa.and_(FaceIdentity.is_hidden == False, FaceIdentity.identity_name != '未命名'))
            if 'unnamed' in visibility_types:
                conditions.append(sa.and_(FaceIdentity.is_hidden == False, FaceIdentity.identity_name == '未命名'))
            if 'hidden' in visibility_types:
                conditions.append(FaceIdentity.is_hidden == True)
            query = query.filter(sa.or_(*conditions) if conditions else sa.false())

        if photo_id:
            query = query.filter(face_counts_subq.c.count.isnot(None))

        query = query.order_by(FaceIdentity.is_hidden.asc(), face_counts_subq.c.count.desc().nullslast()).offset(skip).limit(limit)
        query = query.options(load_only(Face.id, Face.photo_id, Face.face_rect,
                                       Face.face_confidence, Face.recognize_confidence))

    results = []

    for identity, count, default_face, photo in query.all():
        # 无需再过滤min_photos（已在SQL层处理）
        cover = None
        if default_face and photo:
            cover = schemas.CoverPhotoInfo(
                photo_id=default_face.photo_id,
                face_rect=default_face.face_rect,
                face_confidence=default_face.face_confidence,
                recognize_confidence=default_face.recognize_confidence
            )

        results.append(FaceIdentitySchema(
            id=identity.id,
            identity_name=identity.identity_name,
            default_face_id=identity.default_face_id,
            description=identity.description,
            tags=identity.tags,
            face_count=count,
            cover_photo=cover,
            cover=photo,
            is_hidden=identity.is_hidden,
            create_time=identity.create_time,
            update_time=identity.update_time
        ))
    return results

def get_identity_with_details(
    db: Session,
    identity_id: UUID,
    owner_id: Optional[UUID] = None,
) -> Optional[FaceIdentitySchema]:
    """Fetch a single identity (including hidden or low-photo ones) with active count and cover."""
    faces_tbl = Face.__table__
    photos_tbl = Photo.__table__

    photo_filter = [
        photos_tbl.c.id == faces_tbl.c.photo_id,
        photos_tbl.c.is_deleted == sa.false(),
        covering_visible_photo(photos_tbl.c),
    ]
    if owner_id:
        photo_filter.append(photos_tbl.c.owner_id == owner_id)

    use_sqlite = is_sqlite_session(db)
    photo_subq = sa.select(1).select_from(photos_tbl).where(*photo_filter)
    if use_sqlite and owner_id:
        photo_subq = photo_subq.with_hint(photos_tbl, "INDEXED BY ix_photos_owner_visible_id", dialect_name="sqlite")

    count_stmt = sa.select(func.count(sa.distinct(faces_tbl.c.photo_id))).select_from(
        faces_tbl
    ).where(
        faces_tbl.c.face_identity_id == identity_id,
        faces_tbl.c.is_deleted == sa.literal_column("false"),
        sa.exists(photo_subq),
    )

    query = db.query(
        FaceIdentity,
        count_stmt.scalar_subquery().label("count"),
        Face,
        Photo,
    ).outerjoin(
        Face, sa.and_(FaceIdentity.default_face_id == Face.id, Face.is_deleted == False)
    ).outerjoin(
        Photo, sa.and_(Face.photo_id == Photo.id, Photo.is_deleted == False, visible_photo())
    ).filter(
        FaceIdentity.id == identity_id,
        FaceIdentity.is_deleted == False,
    )
    if owner_id:
        query = query.filter(FaceIdentity.owner_id == owner_id)

    query = query.options(load_only(
        Face.id, Face.photo_id, Face.face_rect,
        Face.face_confidence, Face.recognize_confidence,
    ))
    if use_sqlite:
        query = query.with_hint(Face, "INDEXED BY ix_faces_cover_sqlite", dialect_name="sqlite")
    row = query.first()
    if not row:
        return None

    identity, count, default_face, photo = row
    cover = None
    if default_face and photo:
        cover = schemas.CoverPhotoInfo(
            photo_id=default_face.photo_id,
            face_rect=default_face.face_rect,
            face_confidence=default_face.face_confidence,
            recognize_confidence=default_face.recognize_confidence,
        )

    return FaceIdentitySchema(
        id=identity.id,
        identity_name=identity.identity_name,
        default_face_id=identity.default_face_id,
        description=identity.description,
        tags=identity.tags,
        face_count=count or 0,
        cover_photo=cover,
        cover=photo,
        is_hidden=identity.is_hidden,
        create_time=identity.create_time,
        update_time=identity.update_time,
    )


def get_identities_by_photo_id(db: Session, photo_id: UUID, owner_id: Optional[UUID] = None) -> List[FaceIdentitySchema]:
    from sqlalchemy.orm import load_only
    from app.crud.photo_visibility import covering_visible_photo
    from app.db.sql import is_sqlite_session

    # 1. 主查询：单次拿所有 Face + Identity + Photo（排除 512 维向量 BLOB）
    query = db.query(Face, FaceIdentity, Photo).join(
        FaceIdentity, Face.face_identity_id == FaceIdentity.id
    ).join(
        Photo, Face.photo_id == Photo.id
    ).filter(
        Face.photo_id == photo_id,
        Face.is_deleted == False,
        FaceIdentity.is_deleted == False
    )
    if isinstance(db, Session):
        query = query.options(
            load_only(
                Face.id,
                Face.photo_id,
                Face.face_identity_id,
                Face.face_rect,
                Face.face_confidence,
                Face.recognize_confidence,
            ),
            load_only(Photo.id, Photo.owner_id, Photo.is_deleted, Photo.is_hidden, Photo.vault_id),
        )
    if owner_id:
        query = query.filter(Photo.owner_id == owner_id)

    rows = query.all()
    if not rows:
        return []

    # 2. 单次聚合：取所有相关 identity 的总 face 数（替代原 N+1 循环 count）。
    # 与主查询同口径：排除软删除照片上的人脸（REQ-266）；SQLite 下直接走覆盖索引。
    identity_ids = {identity.id for _, identity, _ in rows}
    if isinstance(db, Session) and is_sqlite_session(db):
        f_table = Face.__table__
        p_table = Photo.__table__
        f_tbl = f_table.c
        p_tbl = p_table.c
        count_stmt = (
            sa.select(f_tbl.face_identity_id, func.count(f_tbl.id))
            .select_from(f_table.join(p_table, f_tbl.photo_id == p_tbl.id))
            .where(
                f_tbl.face_identity_id.in_(identity_ids),
                f_tbl.is_deleted == sa.false(),
                p_tbl.is_deleted == sa.false(),
                covering_visible_photo(p_tbl),
            )
        )
        if owner_id:
            count_stmt = count_stmt.where(p_tbl.owner_id == owner_id)
        count_rows = db.execute(count_stmt.group_by(f_tbl.face_identity_id)).all()
    else:
        count_rows = db.query(
            Face.face_identity_id, func.count(Face.id)
        ).join(
            Photo, Face.photo_id == Photo.id
        ).filter(
            Face.face_identity_id.in_(identity_ids),
            Face.is_deleted == False,
            Photo.is_deleted == False, visible_photo()
        ).group_by(Face.face_identity_id).all()
    face_counts = {fid: cnt for fid, cnt in count_rows}

    # 3. 构结果（O(N) 内存组装，无额外查询）
    results = []
    for face, identity, photo in rows:
        cover_photo_info = schemas.CoverPhotoInfo(
            photo_id=photo.id,
            face_rect=face.face_rect,
            face_confidence=face.face_confidence,
            recognize_confidence=face.recognize_confidence
        )
        results.append(FaceIdentitySchema(
            id=identity.id,
            identity_name=identity.identity_name,
            default_face_id=identity.default_face_id,
            description=identity.description,
            tags=identity.tags,
            face_count=face_counts.get(identity.id, 0),
            cover_photo=cover_photo_info,
            cover=None,
            is_hidden=identity.is_hidden,
            create_time=identity.create_time,
            update_time=identity.update_time
        ))
    return results

def get_identity_photos(db: Session, identity_id: UUID, skip: int = 0, limit: int = 50, owner_id: Optional[UUID] = None) -> List[Photo]:
    faces_tbl = Face.__table__
    matched_photo_ids = sa.select(faces_tbl.c.photo_id).where(
        faces_tbl.c.face_identity_id == identity_id,
        faces_tbl.c.is_deleted == sa.literal_column("false"),
    )
    query = db.query(Photo).filter(Photo.id.in_(matched_photo_ids))
    if owner_id:
        query = query.filter(Photo.owner_id == owner_id, Photo.is_deleted == False, visible_photo())
    return query.order_by(Photo.photo_time.desc().nullslast(), desc(Photo.id)).offset(skip).limit(limit).all()

def group_album_identities(db: Session, min_photos: int, owner_id: Optional[UUID]) -> Dict[UUID, str]:
    """Shared membership for the people album and the annual report."""
    # 1. 可展示人物（与 get_identities_with_details 的统计口径一致：
    #    distinct photo 数 >= min_photos，未隐藏、未软删）
    photo_counts_subq = _identity_photo_counts(db, owner_id, active_only=True)

    displayable_query = db.query(
        FaceIdentity.id,
        FaceIdentity.identity_name,
    ).join(
        photo_counts_subq, FaceIdentity.id == photo_counts_subq.c.face_identity_id
    ).filter(
        FaceIdentity.is_deleted == False,
        FaceIdentity.is_hidden == False,
        photo_counts_subq.c.count >= min_photos
    )
    if owner_id:
        displayable_query = displayable_query.filter(FaceIdentity.owner_id == owner_id)
    return {row.id: row.identity_name for row in displayable_query.all()}


def get_group_albums(
    db: Session,
    min_photos: int = 0,
    owner_id: Optional[UUID] = None
) -> List[schemas.GroupAlbumItem]:
    """合影组合相册列表。

    语义：与“个人”栏同口径——只有照片数达到展示阈值（min_photos）的“可展示人物”
    才参与组合；每张照片里出现的可展示人物集合构成一个组合；组合的照片数 =
    同时包含该组全部成员的照片数。返回组合列表（成员 + 照片数 + 封面），
    按组合照片数倒序、成员 id 排序保证稳定输出。
    """
    identity_names = group_album_identities(db, min_photos, owner_id)
    displayable_ids = set(identity_names.keys())
    if len(displayable_ids) < 2:
        return []

    # 2. 通过窄覆盖索引一次性读取可见活跃照片上的人脸归属与拍摄时间，
    #    避免在 SQLite 上对每张照片做 IN (displayable_ids) 的千万次 B-Tree 探测。
    faces_tbl = Face.__table__
    photos_tbl = Photo.__table__
    if owner_id:
        vis_stmt = sa.select(
            photos_tbl.c.id,
            photos_tbl.c.photo_time,
        ).where(
            photos_tbl.c.owner_id == owner_id,
            photos_tbl.c.is_deleted == sa.false(),
            covering_visible_photo(photos_tbl.c),
        )
        if is_sqlite_session(db):
            vis_stmt = vis_stmt.with_hint(photos_tbl, "INDEXED BY ix_photos_owner_visible_id", dialect_name="sqlite")
        visible_photos = vis_stmt.cte("group_visible_photos").prefix_with("MATERIALIZED", dialect="sqlite")
        rel_stmt = sa.select(
            faces_tbl.c.photo_id,
            faces_tbl.c.face_identity_id,
            visible_photos.c.photo_time,
        ).select_from(
            faces_tbl.join(visible_photos, visible_photos.c.id == faces_tbl.c.photo_id)
        ).where(
            faces_tbl.c.face_identity_id.isnot(None),
            faces_tbl.c.is_deleted == sa.literal_column("false"),
        )
    else:
        rel_stmt = sa.select(
            faces_tbl.c.photo_id,
            faces_tbl.c.face_identity_id,
            photos_tbl.c.photo_time,
        ).select_from(
            faces_tbl.join(photos_tbl, photos_tbl.c.id == faces_tbl.c.photo_id)
        ).where(
            faces_tbl.c.face_identity_id.isnot(None),
            faces_tbl.c.is_deleted == sa.literal_column("false"),
            photos_tbl.c.is_deleted == sa.false(),
            covering_visible_photo(photos_tbl.c),
        )

    members_by_photo: Dict[UUID, set] = {}
    photo_times: Dict[UUID, object] = {}
    for photo_id, identity_id, photo_time in db.execute(rel_stmt):
        if identity_id in displayable_ids:
            members_by_photo.setdefault(photo_id, set()).add(identity_id)
            photo_times[photo_id] = photo_time

    # 3. 按“可展示人物组合”聚合照片。每张照片只贡献给它实际包含的组合，
    #    不做超集归并（“张三+李四”相册不含三人照；三人照属于“张三+李四+王五”）
    photos_by_group: Dict[frozenset, List[UUID]] = {}
    for photo_id, members in members_by_photo.items():
        if len(members) >= 2:
            photos_by_group.setdefault(frozenset(members), []).append(photo_id)

    if not photos_by_group:
        return []

    # Rank narrow timestamps first; only hydrate the selected cover per group.
    cover_ids = {
        members: max(pids, key=lambda pid: (photo_times.get(pid) is not None, photo_times.get(pid)), default=None)
        for members, pids in photos_by_group.items()
    }
    selected_cover_ids = {pid for pid in cover_ids.values() if pid is not None}
    photos_by_id = {
        photo.id: photo
        for photo in db.query(Photo).filter(in_uuid_values(db, Photo.id, selected_cover_ids)).all()
    } if selected_cover_ids else {}

    # 5. 组装：按成员 id 排序保证组合内顺序稳定，按 photo_count 倒序
    results = []
    for members, pids in photos_by_group.items():
        cover = photos_by_id.get(cover_ids[members])
        if cover is None:
            continue
        results.append(schemas.GroupAlbumItem(
            identities=[
                schemas.GroupAlbumIdentity(identity_id=iid, identity_name=identity_names.get(iid))
                for iid in sorted(members)
            ],
            photo_count=len(pids),
            cover=cover
        ))
    results.sort(key=lambda item: (-item.photo_count, tuple(str(i.identity_id) for i in item.identities)))
    return results


def get_group_album_photos(
    db: Session,
    identity_ids: List[UUID],
    skip: int = 0,
    limit: int = 500,
    owner_id: Optional[UUID] = None
) -> List[Photo]:
    """指定人物组合的合影照片：同时包含全部成员的照片，按拍摄时间倒序。"""
    if not identity_ids:
        return []

    # 每张照片命中的成员数
    hits_subq = db.query(
        Face.photo_id.label("photo_id"),
        func.count(func.distinct(Face.face_identity_id)).label("hits")
    ).filter(
        Face.face_identity_id.in_(identity_ids),
        Face.is_deleted == False
    ).group_by(Face.photo_id).subquery()

    query = db.query(Photo).join(
        hits_subq, Photo.id == hits_subq.c.photo_id
    ).filter(
        hits_subq.c.hits == len(identity_ids),
        Photo.is_deleted == False, visible_photo()
    )
    if owner_id:
        query = query.filter(Photo.owner_id == owner_id)

    return query.order_by(Photo.photo_time.desc().nullslast(), desc(Photo.id)).offset(skip).limit(limit).all()

def remove_photos_from_identity(db: Session, identity_id: UUID, photo_ids: List[UUID], owner_id: Optional[UUID] = None) -> int:
    from app.service.face_appearance_clusters import lock_owner
    if owner_id:
        lock_owner(db, owner_id)
    identity = get_identity(db, identity_id, owner_id)
    if not identity:
        return 0
    
    query = db.query(Face).join(Photo).filter(
        Face.face_identity_id == identity_id,
        Face.photo_id.in_(photo_ids)
    )
    if owner_id:
        query = query.filter(Photo.owner_id == owner_id)
    faces = query.all()
    
    for face in faces:
        handle_face_deletion_dependency(db, face)
        from app.service.face_appearance_clusters import set_identity
        set_identity(db, face, None, identity.owner_id)
        db.add(face)
        
    db.commit()
    return len(faces)

def delete_faces_by_photo(db: Session, photo_id: UUID, confidence_threshold: float = 1.0, *, commit: bool = True) -> int:
    faces = db.query(Face).filter(
        Face.photo_id == photo_id,
        Face.face_confidence < confidence_threshold
    ).all()
    count = len(faces)
    for face in faces:
        handle_face_deletion_dependency(db, face)
        db.delete(face)
    if commit:
        db.commit()
    else:
        db.flush()
    return count

def set_identity_cover(db: Session, identity_id: UUID, photo_id: UUID, owner_id: Optional[UUID] = None) -> bool:
    from app.service.face_appearance_clusters import lock_owner
    if owner_id:
        lock_owner(db, owner_id)
    identity = get_identity(db, identity_id, owner_id)
    if not identity:
        return False
        
    query = db.query(Face).join(Photo).filter(
        Face.face_identity_id == identity_id,
        Face.photo_id == photo_id
    )
    if owner_id:
        query = query.filter(Photo.owner_id == owner_id)
    face = query.first()
    
    if not face:
        return False
        
    identity.default_face_id = face.id
    db.add(identity)
    db.commit()
    return True

def merge_identities(db: Session, target_id: UUID, source_ids: List[UUID], owner_id: Optional[UUID] = None,
                     *, commit: bool = True, identity_name: Optional[str] = None) -> bool:
    from app.service.face_appearance_clusters import lock_owner, changed
    from app.db.models.face import FaceCluster
    if owner_id:
        lock_owner(db, owner_id)
    target = get_identity(db, target_id, owner_id)
    if not target:
        return False
    if identity_name is not None:
        target.identity_name = identity_name

    for source_id in source_ids:
        if source_id == target_id:
            continue

        source = get_identity(db, source_id, owner_id)
        if not source:
            continue

        db.query(FaceCluster).filter(
            FaceCluster.owner_id == target.owner_id, FaceCluster.identity_id == source_id,
        ).update({FaceCluster.identity_id: target_id, FaceCluster.revision: FaceCluster.revision + 1}, synchronize_session="fetch")
        db.query(Face).filter(Face.face_identity_id == source_id).update(
            {Face.face_identity_id: target_id}, synchronize_session="fetch")
        changed(db, target.owner_id)

        # Keep user-authored story exclusions when a source identity is merged.
        for rule in db.query(PersonTimelineHide).filter(
            PersonTimelineHide.owner_id == target.owner_id,
            sa.or_(PersonTimelineHide.person_a_id == source_id, PersonTimelineHide.person_b_id == source_id),
        ).all():
            members = [target_id if value == source_id else value for value in (rule.person_a_id, rule.person_b_id)]
            if members[0] == members[1]:
                db.delete(rule)
            elif members[1] == UUID(int=0):
                rule.person_a_id, rule.person_b_id = members
            else:
                rule.person_a_id, rule.person_b_id = sorted(members, key=str)

        # Soft delete source
        source.is_deleted = True
        db.add(source)

    if commit:
        db.commit()
    else:
        db.flush()
    return True
