"""PhotoScore writes and a read-only description/score projection."""
from sqlalchemy import Column, DateTime, Float, ForeignKey, String, func, select, case, and_, or_
from sqlalchemy.orm import relationship, foreign

from app.db.base import Base
from app.db.types import UUID
from .image_description import ImageDescription
from .photo import Photo
from .image_vector import ImageVector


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


ENCODER = "chinese-clip-ViT-B-16"
VERSION = "v1.0.0"


def valid_score(score):
    # Correlate explicitly: callers may already join ImageVector for semantic search.
    vector = ImageVector.__table__.alias("score_vector")
    return and_(
        score.model_version == VERSION, score.embedding_model == ENCODER,
        select(1).select_from(vector).where(
            vector.c.photo_id == score.photo_id,
            vector.c.model_name == ENCODER,
            vector.c.content_revision == score.vector_revision,
            vector.c.embedding.is_not(None),
        ).correlate_except(vector).exists(),
    )


def join_scores(query):
    """Direct indexed joins for list ordering, without loading caption text."""
    return query.outerjoin(ImageScore, and_(ImageScore.photo_id == Photo.id, valid_score(ImageScore))).outerjoin(
        ImageDescription, ImageDescription.id == latest_description(Photo.id))


def latest_description(photo_id):
    d = ImageDescription.__table__.alias("latest_description")
    return select(d.c.id).where(d.c.photo_id == photo_id).order_by(d.c.id.desc()).limit(1).correlate_except(d).scalar_subquery()


# Keep a single FROM source so SQLite can flatten this projection even on
# the right of a LEFT JOIN. Index probes only run for requested columns.
_p = Photo.__table__.alias("analysis_photo")
_d = ImageDescription.__table__
_s = ImageScore.__table__
_valid = and_(_s.c.photo_id == _p.c.id, valid_score(_s.c))
_described = _d.c.photo_id == _p.c.id


def _caption(column):
    return select(column).where(_described).order_by(_d.c.id.desc()).limit(1).correlate(_p).scalar_subquery()


def _score(column):
    return select(column).where(_valid).correlate(_p).scalar_subquery()


_has_score = select(1).select_from(_s).where(_valid).correlate(_p).exists()


class PhotoAnalysis(Base):
    __table__ = select(
        _p.c.id.label("photo_id"),
        *(_caption(_d.c[name]).label(name) for name in ("id", "description", "tags", "narrative")),
        case((~_has_score, _caption(_d.c.reason))).label("reason"),
        *(func.coalesce(_score(_s.c[name]), _caption(_d.c[name])).label(name)
          for name in ("quality_score", "memory_score")),
        *(_score(_s.c[name]).label(name) for name in ("pass_prob", "reject_prob", "rank_score")),
        func.coalesce(_caption(_d.c.created_at), _score(_s.c.updated_at)).label("created_at"),
    ).where(or_(select(1).select_from(_d).where(_described).correlate(_p).exists(),
                _has_score)).subquery("photo_analysis")
    __mapper_args__ = {"primary_key": [__table__.c.photo_id]}


Photo.analysis = relationship(PhotoAnalysis, primaryjoin=Photo.id == foreign(PhotoAnalysis.photo_id),
                              viewonly=True, uselist=False)
