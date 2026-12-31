"""PhotoScore 选取策略（score_policy）的阈值与分级边界。"""
from types import SimpleNamespace

import pytest

from app.service.score_policy import (
    PASS_MIN,
    REJECT_LIKELY,
    REJECT_MAX,
    cleanup_detail,
    preferred,
    preferred_sql,
    similar_key,
)


def _analysis(**kwargs):
    base = {"quality_score": 80.0, "memory_score": 40.0}
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_cleanup_detail_requires_both_scores():
    assert cleanup_detail(None, 100) is None
    assert cleanup_detail(_analysis(quality_score=None), 100) is None
    assert cleanup_detail(_analysis(memory_score=None), 100) is None


def test_cleanup_detail_respects_user_upper_bound():
    # 总分等于上限保留，超过上限丢弃
    assert cleanup_detail(_analysis(quality_score=60.0, memory_score=40.0), 100)["quality_score"] == 60.0
    assert cleanup_detail(_analysis(quality_score=60.0, memory_score=41.0), 100) is None


def test_cleanup_detail_rejects_likely_rejects_but_keeps_legacy():
    legacy = _analysis()
    assert cleanup_detail(legacy, 200) is not None
    legacy.reject_prob = REJECT_LIKELY - 0.01
    assert cleanup_detail(legacy, 200) is None
    legacy.reject_prob = REJECT_LIKELY
    assert cleanup_detail(legacy, 200) is not None


def test_cleanup_detail_label_and_payload():
    detail = cleanup_detail(_analysis(quality_score=75.0, memory_score=25.0), 200)
    assert detail["group"] == "quality"
    assert detail["label"] == "评分 100"
    assert detail["memory_score"] == 25.0
    half = cleanup_detail(_analysis(quality_score=75.5, memory_score=24.5), 200)
    assert half["label"] == "评分 100"


def test_preferred_legacy_thresholds_without_probabilities():
    assert preferred(75, 60, None, None)
    assert preferred(90, 50, None, None)
    assert not preferred(74, 60, None, None)
    assert not preferred(90, 49, None, None)
    # 任一概率缺失时退回旧的组合规则
    assert preferred(75, 60, 0.1, None)
    assert preferred(75, 60, None, 0.9)


def test_preferred_uses_probabilities_when_available():
    # 通过概率足够高即可入选，无需满足旧的组合条件
    assert preferred(90, 40, PASS_MIN, REJECT_MAX)
    assert not preferred(90, 40, PASS_MIN - 0.01, REJECT_MAX)
    # 旧组合成立但拒绝概率过高时不得入选
    assert not preferred(75, 60, 0.9, REJECT_MAX + 0.01)
    assert preferred(75, 60, 0.9, REJECT_MAX)
    # 概率存在但既不满足旧组合也不满足高质量通过
    assert not preferred(80, 40, 0.9, REJECT_MAX)


def test_similar_key_handles_missing_rows():
    assert similar_key(None) == (-1, 0, 0, 0)
    assert similar_key(SimpleNamespace(quality_score=None)) == (-1, 0, 0, 0)


def test_similar_key_legacy_rows_share_tier_one():
    legacy = SimpleNamespace(quality_score=80.0, memory_score=40.0)
    assert similar_key(legacy) == (1, 120.0, 0, 0)
    missing_memory = SimpleNamespace(quality_score=80.0, memory_score=None)
    assert similar_key(missing_memory) == (1, 80.0, 0, 0)


def test_similar_key_confident_keepers_outrank_others():
    keeper = SimpleNamespace(quality_score=90.0, memory_score=42.0, pass_prob=0.9, reject_prob=0.05, rank_score=1)
    unsure = SimpleNamespace(quality_score=90.0, memory_score=42.0, pass_prob=0.3, reject_prob=0.3, rank_score=9)
    loser = SimpleNamespace(quality_score=90.0, memory_score=42.0, pass_prob=0.1, reject_prob=0.8, rank_score=9)
    assert similar_key(keeper)[0] == 2
    assert similar_key(unsure)[0] == 1
    assert similar_key(loser)[0] == 0
    assert similar_key(keeper) > similar_key(unsure) > similar_key(loser)


def test_similar_key_uses_rank_then_memory_as_tiebreakers():
    base = {"quality_score": 90.0, "memory_score": 42.0, "pass_prob": 0.9, "reject_prob": 0.05}
    low_rank = SimpleNamespace(**base, rank_score=1)
    high_rank = SimpleNamespace(**base, rank_score=2)
    assert similar_key(high_rank) > similar_key(low_rank)
    no_rank = SimpleNamespace(**base, rank_score=None)
    assert similar_key(no_rank)[2] == 0


def test_preferred_sql_matches_python_rules():
    from app.db.models.image_score import PhotoAnalysis
    sql = str(preferred_sql(PhotoAnalysis).compile(compile_kwargs={"literal_binds": True}))
    assert "quality_score >= 75" in sql
    assert "memory_score >= 60" in sql
    assert "quality_score >= 90" in sql
    assert "pass_prob IS NULL" in sql
    assert "reject_prob IS NULL" in sql
    assert "reject_prob <= 0.1" in sql
    assert "pass_prob >= 0.7" in sql
