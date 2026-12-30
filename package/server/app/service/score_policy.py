"""Selection rules for PhotoScore. Legacy scores have no probability fields."""
from sqlalchemy import and_, or_

PASS_MIN = 0.70
REJECT_MAX = 0.10
REJECT_LIKELY = 0.50


def cleanup_detail(analysis, maximum):
    if analysis is None or analysis.quality_score is None or analysis.memory_score is None:
        return None
    total = analysis.quality_score + analysis.memory_score
    # A model prediction may protect a photo, never bypass the user's upper bound.
    reject = getattr(analysis, "reject_prob", None)
    if total > maximum or (reject is not None and reject < REJECT_LIKELY):
        return None
    return {"group": "quality", "label": f"评分 {total:g}",
            "quality_score": analysis.quality_score, "memory_score": analysis.memory_score}


def preferred(quality, memory, passed, rejected):
    legacy = (quality >= 75 and memory >= 60) or (quality >= 90 and memory >= 50)
    if passed is None or rejected is None:
        return legacy
    return rejected <= REJECT_MAX and (legacy or (quality >= 90 and passed >= PASS_MIN))


def preferred_sql(row):
    q, m = row.quality_score, row.memory_score
    legacy = or_(and_(q >= 75, m >= 60), and_(q >= 90, m >= 50))
    return or_(and_(or_(row.pass_prob.is_(None), row.reject_prob.is_(None)), legacy),
               and_(row.reject_prob <= REJECT_MAX, or_(legacy, and_(q >= 90, row.pass_prob >= PASS_MIN))))


def similar_key(row):
    """Prefer a confident keeper, then combined score, raw rank and memory score."""
    if row is None or row.quality_score is None:
        return (-1, 0, 0, 0)
    reject = getattr(row, "reject_prob", None)
    passed = getattr(row, "pass_prob", None)
    if passed is None or reject is None:
        return (1, row.quality_score + (row.memory_score or 0), 0, 0)
    tier = 1
    if reject >= REJECT_LIKELY:
        tier = 0
    elif passed >= PASS_MIN and reject <= REJECT_MAX:
        tier = 2
    return (tier, row.quality_score + (row.memory_score or 0), getattr(row, "rank_score", None) or 0, row.memory_score or 0)
