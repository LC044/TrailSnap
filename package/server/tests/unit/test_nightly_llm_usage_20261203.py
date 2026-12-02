"""LLM 用量统计：供应商上报口径、缓存命中与按日聚合。"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.db.models.llm_usage import LLMUsageDaily
from app.db.models.user import User
from app.service import llm_usage
from app.service.llm_usage import LLMUsageCallback, _add_usage, _response_usage, get_usage_report
from app.schemas.llm_usage import LLMUsageTotals

pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]


def message(*, response_metadata=None, usage_metadata=None):
    return SimpleNamespace(
        message=SimpleNamespace(
            response_metadata=response_metadata or {},
            usage_metadata=usage_metadata,
        )
    )


def result(llm_output=None, generations=None):
    return SimpleNamespace(llm_output=llm_output, generations=generations or [])


def owner(db):
    user = User(id=uuid4(), username=str(uuid4()), settings={})
    db.add(user)
    db.commit()
    return user


class SessionFactory:
    """替代 sessionmaker：只暴露 begin()，事务提交与生产代码保持一致。"""

    def __init__(self, session):
        self.session = session

    @contextmanager
    def begin(self):
        yield self.session
        self.session.commit()


def test_llm_output_usage_wins_but_the_message_supplies_the_model_and_cache():
    response = result(
        llm_output={
            "model_name": "requested-model",
            "token_usage": {"prompt_tokens": 100, "completion_tokens": 20},
        },
        generations=[[message(
            response_metadata={"model_name": "reported-model"},
            usage_metadata={
                "input_tokens": 1,
                "output_tokens": 2,
                "input_token_details": {"cache_read": 5, "priority_cache_read": 3, "flex_cache_read": 2},
            },
        )]],
    )
    model, totals = _response_usage(response, "fallback-model")
    assert model == "reported-model"
    assert totals.input_tokens == 100
    assert totals.output_tokens == 20
    assert totals.cached_input_tokens == 10
    assert totals.requests == 1
    assert totals.reported_requests == 1
    assert totals.cache_reported_requests == 1


def test_missing_or_invalid_token_counts_are_not_reported_as_usage():
    response = result(
        llm_output={"token_usage": {"prompt_tokens": True, "completion_tokens": -5}},
        generations=[[message(usage_metadata={"input_tokens": 7, "output_tokens": 3})]],
    )
    model, totals = _response_usage(response, "fallback-model")
    assert model == "fallback-model"
    # 布尔值与负数都不算有效口径，回退到消息上的用量。
    assert totals.input_tokens == 7
    assert totals.output_tokens == 3
    assert totals.cached_input_tokens == 0
    assert totals.reported_requests == 1
    assert totals.cache_reported_requests == 0


def test_a_response_without_any_usage_still_counts_one_request():
    model, totals = _response_usage(result(), "fallback-model")
    assert model == "fallback-model"
    assert totals.requests == 1
    assert totals.reported_requests == 0
    assert totals.input_tokens == 0
    assert totals.output_tokens == 0


def test_the_same_day_and_model_accumulates_instead_of_overwriting(face_sqlite_session):
    db = face_sqlite_session
    user = owner(db)
    day = datetime.now(timezone.utc).date()
    for _ in range(2):
        _add_usage(db, user.id, day, "chat", "conn-1", "model-a",
                   LLMUsageTotals(requests=1, reported_requests=1, cache_reported_requests=0,
                                  input_tokens=10, output_tokens=5, cached_input_tokens=0))
        db.commit()
    row = db.query(LLMUsageDaily).filter(LLMUsageDaily.owner_id == user.id).one()
    assert (row.requests, row.input_tokens, row.output_tokens) == (2, 20, 10)


def test_the_report_aggregates_the_window_and_ignores_other_owners(face_sqlite_session):
    db = face_sqlite_session
    user = owner(db)
    other = owner(db)
    today = datetime.now(timezone.utc).date()
    _add_usage(db, user.id, today, "chat", "conn-1", "model-small",
               LLMUsageTotals(requests=1, reported_requests=1, cache_reported_requests=0,
                              input_tokens=1, output_tokens=1, cached_input_tokens=0))
    _add_usage(db, user.id, today, "memory", "conn-2", "model-large",
               LLMUsageTotals(requests=1, reported_requests=1, cache_reported_requests=1,
                              input_tokens=30, output_tokens=20, cached_input_tokens=4))
    _add_usage(db, user.id, today - timedelta(days=100), "chat", "conn-1", "model-old",
               LLMUsageTotals(requests=9, reported_requests=9, cache_reported_requests=0,
                              input_tokens=900, output_tokens=900, cached_input_tokens=0))
    _add_usage(db, other.id, today, "chat", "conn-1", "model-other",
               LLMUsageTotals(requests=5, reported_requests=5, cache_reported_requests=0,
                              input_tokens=500, output_tokens=500, cached_input_tokens=0))
    db.commit()

    report = get_usage_report(db, user.id, 30)
    assert report.totals.requests == 2
    assert report.totals.input_tokens == 31
    assert report.totals.output_tokens == 21
    assert report.totals.cached_input_tokens == 4
    assert [item.model for item in report.models] == ["model-large", "model-small"]
    assert report.models[0].source == "memory"
    assert report.models[0].connection_id == "conn-2"


def test_the_callback_records_one_day_and_never_breaks_the_caller(face_sqlite_session, monkeypatch):
    db = face_sqlite_session
    user = owner(db)
    monkeypatch.setattr(llm_usage, "SessionLocal", SessionFactory(db))
    callback = LLMUsageCallback(user.id, "chat", "conn-1", "model-a")
    callback.on_llm_end(result(llm_output={"model_name": "model-a", "token_usage": {
        "prompt_tokens": 12, "completion_tokens": 3}}), generations=[[message()]])
    row = db.query(LLMUsageDaily).filter(LLMUsageDaily.owner_id == user.id).one()
    assert (row.requests, row.input_tokens, row.output_tokens) == (1, 12, 3)
    assert row.day == datetime.now(timezone.utc).date()

    def broken():
        raise RuntimeError("usage store is down")

    monkeypatch.setattr(llm_usage, "SessionLocal", broken)
    callback.on_llm_end(result(llm_output={"token_usage": {"prompt_tokens": 1, "completion_tokens": 1}}))
