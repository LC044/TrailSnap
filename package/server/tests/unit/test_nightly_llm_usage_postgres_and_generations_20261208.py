"""LLM 用量台账：多 choice 计数口径与 PostgreSQL 写入分支。

覆盖 app/service/llm_usage.py 中此前未被测试触达的两处行为：
- _response_usage 在一次请求返回多个 choice / 多条 generation 时的取值口径；
- _add_usage 在非 SQLite 绑定下走 PostgreSQL insert(on_conflict) 分支。
"""
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql, sqlite

from app.schemas.llm_usage import LLMUsageTotals
from app.service.llm_usage import _add_usage, _response_usage

pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]


def _choice(*, usage_metadata=None, model_name=None):
    return SimpleNamespace(
        message=SimpleNamespace(
            response_metadata={"model_name": model_name} if model_name else {},
            usage_metadata=usage_metadata,
        )
    )


def _result(generations, llm_output=None):
    return SimpleNamespace(llm_output=llm_output or {}, generations=generations)


class _RecordingSession:
    """只实现 _add_usage 用到的接口，记录被执行的语句。"""

    def __init__(self, dialect_name):
        self._bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect_name))
        self.statements = []

    def get_bind(self):
        return self._bind

    def execute(self, statement):
        self.statements.append(statement)
        return None


def test_response_usage_skips_choices_without_usage():
    _, totals = _response_usage(
        _result([[_choice(), _choice(usage_metadata={"input_tokens": 3, "output_tokens": 2})]]),
        "m",
    )
    assert totals.requests == 1
    assert totals.reported_requests == 1
    assert totals.input_tokens == 3
    assert totals.output_tokens == 2


def test_response_usage_counts_only_the_first_choice_with_usage():
    _, totals = _response_usage(
        _result([[
            _choice(usage_metadata={"input_tokens": 3, "output_tokens": 2}),
            _choice(usage_metadata={"input_tokens": 99, "output_tokens": 99}),
        ]]),
        "m",
    )
    assert totals.requests == 1
    assert totals.input_tokens == 3
    assert totals.output_tokens == 2


def test_response_usage_uses_the_first_generation_list_that_reports_usage():
    _, totals = _response_usage(
        _result([
            [_choice()],
            [_choice(usage_metadata={"input_tokens": 7, "output_tokens": 1})],
        ]),
        "m",
    )
    assert totals.reported_requests == 1
    assert totals.input_tokens == 7
    assert totals.output_tokens == 1


def test_response_usage_reads_cache_hits_from_the_first_choice_with_usage():
    _, totals = _response_usage(
        _result([[
            _choice(),
            _choice(usage_metadata={
                "input_tokens": 5,
                "output_tokens": 2,
                "input_token_details": {"cache_read": 4},
            }),
        ]]),
        "m",
    )
    assert totals.cache_reported_requests == 1
    assert totals.cached_input_tokens == 4


def test_add_usage_uses_the_postgresql_insert_on_non_sqlite_binds():
    db = _RecordingSession("postgresql")
    totals = LLMUsageTotals(
        requests=1,
        reported_requests=1,
        cache_reported_requests=1,
        input_tokens=5,
        output_tokens=2,
        cached_input_tokens=1,
    )
    _add_usage(db, "owner-1", date(2026, 12, 8), "chat", "c" * 200, "m" * 300, totals)

    assert len(db.statements) == 1
    statement = db.statements[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "ON CONFLICT" in sql
    assert "excluded.requests" in sql
    assert compiled.params["connection_id"] == "c" * 128
    assert compiled.params["model"] == "m" * 256
    assert compiled.params["input_tokens"] == 5
    assert compiled.params["output_tokens"] == 2
    assert compiled.params["cached_input_tokens"] == 1


def test_add_usage_keeps_the_sqlite_insert_for_sqlite_binds():
    db = _RecordingSession("sqlite")
    _add_usage(db, "owner-1", date(2026, 12, 8), "chat", "conn", "model",
               LLMUsageTotals(requests=1))

    assert len(db.statements) == 1
    sql = str(db.statements[0].compile(dialect=sqlite.dialect()))
    assert "ON CONFLICT" in sql
    assert "excluded.requests" in sql