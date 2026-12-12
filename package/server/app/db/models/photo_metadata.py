#!/usr/bin/env python
# -*- coding: utf-8 -*-

from typing import Optional

from sqlalchemy import Column, String, ForeignKey, Text, JSON, DECIMAL, Index, event, select, text
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import object_session, relationship, validates
from app.db.types import UUID
from app.db.base import Base


class PhotoExif(Base):
    """Cold table holding large raw EXIF JSON text off the hot photo_metadata pages."""

    __tablename__ = "photo_exif"

    photo_id = Column(
        UUID(as_uuid=True),
        ForeignKey("photo_metadata.photo_id", ondelete="CASCADE"),
        primary_key=True,
    )
    exif_info = Column(Text, nullable=True)

    metadata_info = relationship("PhotoMetadata", back_populates="exif_record", uselist=False)


class PhotoMetadata(Base):
    __tablename__ = "photo_metadata"

    __table_args__ = (
        # Keep geography reads in a narrow covering index: even after EXIF moved
        # out to photo_exif, this covering index avoids touching the table at all.
        Index('ix_photo_metadata_location_summary', 'photo_id', 'province', 'city',
              'district', 'country', 'scene_id', 'latitude', 'longitude'),
        Index('idx_location_lat_lng', 'latitude', 'longitude'),
        Index(
            "ix_photo_metadata_city_photo",
            "city",
            "photo_id",
        ),
        Index(
            "ix_photo_metadata_scene_photo",
            "scene_id",
            "photo_id",
            postgresql_where=text("scene_id IS NOT NULL"),
            sqlite_where=text("scene_id IS NOT NULL"),
        ),
        Index(
            "ix_photo_metadata_make_model_photo",
            "make",
            "model",
            "photo_id",
            postgresql_where=text("make IS NOT NULL OR model IS NOT NULL"),
            sqlite_where=text("make IS NOT NULL OR model IS NOT NULL"),
        ),
    )

    photo_id = Column(UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True)
    # Enhanced location fields
    longitude = Column(DECIMAL(10, 7))
    latitude = Column(DECIMAL(10, 7))
    city = Column(String(100))
    district = Column(String(100), index=True)
    province = Column(String(100), index=True)
    country = Column(String(100), index=True)
    address = Column(Text)

    # Camera info
    make = Column(String(100))
    model = Column(String(100))
    shooting_params = Column(JSON)

    location_api = Column(String(255)) # API info for location

    scene_id = Column(UUID(as_uuid=True), ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True)
    scene = relationship("Scene")

    photo = relationship("Photo", back_populates="metadata_info")
    exif_record = relationship(
        "PhotoExif",
        uselist=False,
        back_populates="metadata_info",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="select",
    )

    @validates("photo_id")
    def _sync_exif_photo_id(self, _key, value):
        record = self.__dict__.get("exif_record")
        if record is not None:
            record.photo_id = value
        return value

    @hybrid_property
    def exif_info(self) -> Optional[str]:
        if "exif_record" not in self.__dict__ and object_session(self) is None:
            return None
        record = self.exif_record
        return record.exif_info if record is not None else None

    @exif_info.setter
    def exif_info(self, value: Optional[str]) -> None:
        if value is None:
            if "exif_record" in self.__dict__ or object_session(self) is not None:
                self.exif_record = None
            return
        record = None
        if "exif_record" in self.__dict__ or object_session(self) is not None:
            record = self.exif_record
        if record is None:
            self.exif_record = PhotoExif(photo_id=self.photo_id, exif_info=value)
        else:
            record.exif_info = value

    @exif_info.expression
    def exif_info(cls):
        return (
            select(PhotoExif.exif_info)
            .where(PhotoExif.photo_id == cls.photo_id)
            .correlate(cls)
            .scalar_subquery()
        )


@event.listens_for(PhotoMetadata.__table__, "after_create")
def _ensure_photo_exif_table(_target, connection, **kw):
    tables = kw.get("tables")
    if tables is not None and PhotoExif.__table__ not in tables:
        PhotoExif.__table__.create(connection, checkfirst=True)
