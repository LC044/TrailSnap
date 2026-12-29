"""PhotoScore writes and a read-only description/score projection."""
from sqlalchemy import Column, DateTime, Float, ForeignKey, String, func, select, case
from sqlalchemy.orm import relationship, foreign

from app.db.base import Base
from app.db.types import UUID
from .image_description import ImageDescription
from .photo import Photo


class ImageScore(Base):
    __tablename__ = "image_scores"

    photo_id = Column(UUID(as_uuid=True), ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True)
    quality_score = Column(Float, nullable=False, index=True)
    memory_score = Column(Float, nullable=False, index=True)
    pass_prob = Column(Float, nullable=False)
    reject_prob = Column(Float, nullable=False)
    rank_score = Column(Float, nullable=False)
    model_version = Column(String(64), nullable=False)
    embedding_model = Column(String(80), nullable=False)
    vector_revision = Column(String(32), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


# Read scores even for photos that have never been captioned. Do not create
# placeholder ImageDescription records: caption repair relies on their absence.
_dt, _st = ImageDescription.__table__, ImageScore.__table__
_d, _s = _dt.c, _st.c

# Join only the description and score tables so queries that order/filter
# photos by score do not duplicate the whole photos table inside the subquery.
class PhotoAnalysis(Base):
    __table__ = select(
        func.coalesce(_d.photo_id, _s.photo_id).label("photo_id"), _d.id, _d.description, _d.tags, _d.narrative,
        case((_s.photo_id.is_(None), _d.reason)).label("reason"),
        func.coalesce(_s.quality_score, _d.quality_score).label("quality_score"),
        func.coalesce(_s.memory_score, _d.memory_score).label("memory_score"),
        func.coalesce(_d.created_at, _s.updated_at).label("created_at"),
    ).select_from(
        _dt.outerjoin(_st, _d.photo_id == _s.photo_id, full=True)
    ).subquery("photo_analysis")
    __mapper_args__ = {"primary_key": [__table__.c.photo_id]}


Photo.analysis = relationship(PhotoAnalysis, primaryjoin=Photo.id == foreign(PhotoAnalysis.photo_id),
                              viewonly=True, uselist=False)
