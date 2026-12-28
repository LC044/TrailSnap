"""Nightly watch 2026-12-28 · REQ-309 引入的两个盲区。

``3e6f53b8``（REQ-309 高频查询优化）新增了两个尚未被直接断言的分支：

- ``app/service/relations.py`` 的 ``_trimmed_eq``：空值走纯 ``TRIM`` 相等，非空值叠加
  可走 B-tree 的范围预筛（``col = v`` / ``v <= col < v!`` / 前导空白区间），二者语义不同；
- ``app/api/ocr.py`` 的 ``_require_owned_photo``：归属校验、``exclude_deleted`` 过滤与 404 分支。
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api.ocr import _require_owned_photo
from app.db.models.photo import Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User
from app.service.relations import _trimmed_eq

pytestmark = [pytest.mark.smoke, pytest.mark.module_search]


def _sql(expression):
    return str(expression.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_trimmed_eq_empty_value_only_matches_trimmed_empty():
    sql = _sql(_trimmed_eq(PhotoMetadata.city, ""))
    # 空值只需要 coalesce(trim(col), '') = ''，不应引入范围预筛。
    assert "coalesce" in sql.lower()
    assert "trim" in sql.lower()
    assert ">=" not in sql
    assert "<" not in sql


def test_trimmed_eq_non_empty_value_adds_sargable_range_prefilter():
    sql = _sql(_trimmed_eq(PhotoMetadata.city, "杭州"))
    lowered = sql.lower()
    # 精确比较仍然存在（TRIM 后比较），且与范围预筛用 AND 连接。
    assert "coalesce" in lowered and "trim" in lowered
    assert " and " in lowered
    # 范围预筛：等于本身、'杭州 ' <= col < '杭州!'，以及前导空白区间。
    assert "= '杭州'" in sql
    assert "'杭州 '" in sql
    assert "'杭州!'" in sql
    assert ">= '\x01'" in sql


class _FakeQuery:
    def __init__(self, result):
        self.result = result
        self.criteria = []

    def filter(self, *args):
        self.criteria.append(args)
        return self

    def first(self):
        return self.result


class _FakeSession:
    def __init__(self, result):
        self.result = result
        self.model = None
        self.query_obj = None

    def query(self, model):
        self.model = model
        self.query_obj = _FakeQuery(self.result)
        return self.query_obj


def _current_user():
    user = User()
    user.id = uuid4()
    return user


def test_require_owned_photo_returns_photo_without_deleted_filter():
    photo = Photo()
    photo.id = uuid4()
    photo.owner_id = uuid4()
    user = _current_user()
    photo.owner_id = user.id
    session = _FakeSession(photo)

    result = _require_owned_photo(session, photo.id, user)

    assert result is photo
    assert session.model is Photo
    # 只按 id 与归属过滤，不额外排除已删除照片。
    assert len(session.query_obj.criteria) == 1


def test_require_owned_photo_can_exclude_deleted_photos():
    photo = Photo()
    photo.id = uuid4()
    user = _current_user()
    photo.owner_id = user.id
    session = _FakeSession(photo)

    assert _require_owned_photo(session, photo.id, user, exclude_deleted=True) is photo
    # exclude_deleted=True 时追加一条过滤条件。
    assert len(session.query_obj.criteria) == 2


def test_require_owned_photo_raises_404_when_photo_not_found_or_not_owned():
    user = _current_user()
    session = _FakeSession(None)

    with pytest.raises(HTTPException) as excinfo:
        _require_owned_photo(session, uuid4(), user)

    assert excinfo.value.status_code == 404
    assert excinfo.value.detail == "Photo not found"
