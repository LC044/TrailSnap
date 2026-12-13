#!/usr/bin/env python
# -*- coding: utf-8 -*-

from sqlalchemy import Column, String, ForeignKey, DateTime, Boolean, DECIMAL, JSON, Integer, Index, text
from app.db.types import UUID
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid
from app.db.types import VECTOR

from app.db.base import Base

class FaceIdentity(Base):
    __tablename__ = "face_identities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    identity_name = Column(String(500), index=True)
    description = Column(String(500), nullable=True)
    tags = Column(JSON, nullable=True)
    # use_alter=True to handle circular dependency during creation
    default_face_id = Column(Integer, ForeignKey("faces.id", use_alter=True, ondelete="SET NULL"), nullable=True, index=True)
    create_time = Column(DateTime, default=datetime.now)
    update_time = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    is_deleted = Column(Boolean, default=False)
    is_hidden = Column(Boolean, default=False)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)

    # Relationships
    faces = relationship("Face", back_populates="identity", foreign_keys="Face.face_identity_id")

    __table_args__ = (
        Index(
            "ix_face_identities_owner_list",
            "owner_id",
            "is_deleted",
            "is_hidden",
            "identity_name",
            "default_face_id",
            "id",
        ),
    )

class Face(Base):
    __tablename__ = "faces"

    id = Column(Integer, primary_key=True, autoincrement=True)
    photo_id = Column(UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), nullable=False)
    face_identity_id = Column(UUID(as_uuid=True), ForeignKey("face_identities.id", ondelete="SET NULL"), nullable=True)
    face_cluster_id = Column(UUID(as_uuid=True), ForeignKey("face_clusters.id", ondelete="SET NULL", name="fk_faces_cluster", use_alter=True), nullable=True)
    face_feature = Column(VECTOR(512))  # Human face feature vector
    face_rect = Column(JSON)     # 人脸检测框 [x1, y1, x2, y2]
    face_confidence = Column(DECIMAL(5, 4))
    recognize_confidence = Column(DECIMAL(5, 4))
    create_time = Column(DateTime, default=datetime.now)
    update_time = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    is_deleted = Column(Boolean, default=False)

    # Relationships
    photo = relationship("Photo", back_populates="faces")
    identity = relationship("FaceIdentity", back_populates="faces", foreign_keys=[face_identity_id])

    # 索引定义（核心新增）
    __table_args__ = (
        Index("ix_faces_cluster_photo", "face_cluster_id", "photo_id"),
        Index("ix_faces_unclustered", "id", "photo_id",
              sqlite_where=text("face_cluster_id IS NULL AND is_deleted = false AND face_feature IS NOT NULL"),
              postgresql_where=text("face_cluster_id IS NULL AND is_deleted = false AND face_feature IS NOT NULL")),
        Index("ix_faces_photo_identity", "photo_id", "face_identity_id", "is_deleted"),
        # 为face_identity_id加索引
        Index("idx_face_identity_id", "face_identity_id"),
        Index(
            "ix_faces_identity_alive",
            "face_identity_id",
            "photo_id",
            "is_deleted",
            postgresql_where=text("is_deleted = false"),
            sqlite_where=text("is_deleted = false"),
        ),
        Index(
            "ix_faces_cover_sqlite",
            "id",
            "photo_id",
            "face_rect",
            "face_confidence",
            "recognize_confidence",
            "is_deleted",
        ).ddl_if(dialect="sqlite"),
        # 向量索引
        Index(
            "idx_face_feature",
            "face_feature",
            postgresql_using="hnsw",
            postgresql_ops={"face_feature": "vector_cosine_ops"},
        ).ddl_if(dialect="postgresql"),
    )


class FaceCluster(Base):
    __tablename__ = "face_clusters"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    identity_id = Column(UUID(as_uuid=True), ForeignKey("face_identities.id", ondelete="SET NULL"), nullable=True)
    center = Column(VECTOR(512), nullable=False)
    vector_sum = Column(VECTOR(512), nullable=False)
    anchor_face_id = Column(Integer, ForeignKey("faces.id", ondelete="SET NULL"), nullable=True, index=True)
    face_count = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="pending")
    revision = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        Index("ix_face_clusters_owner_identity", "owner_id", "identity_id", "id"),
        Index("ix_face_clusters_owner_status", "owner_id", "status", "id"),
    )
