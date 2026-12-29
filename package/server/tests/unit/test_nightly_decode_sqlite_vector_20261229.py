# -*- coding: utf-8 -*-
"""Nightly watch 2026-12-29 slot 3 · 覆盖 ``app/db/types.py:decode_sqlite_vector``（2026-12-29）。

历轮盲区清单常挂项：``decode_sqlite_vector`` 从未被任何测试文件直接 import 过，
只被 ``DatabaseVector.process_result_value`` 间接带过，因此以下分支从未被触达：

- ``value is None`` 早退（``process_result_value`` 在 None 时先行返回，永远走不到这里）；
- ``bytearray`` / ``memoryview`` 入参（ORM 只回传 ``bytes``）；
- 字节长度错误的 ValueError 分支及其错误信息（间接路径同样会抛，但从未断言过文案）；
- 旧版 JSON 文本入参：``json.loads`` 的原始输出，调用方依赖它"不吞掉"损坏值；
- 非 bytes/str 类型原样透传。

更关键的是生产调用点：``app/service/face_appearance_clusters.py`` 的
``_unclustered_batch``（SQLite 分支）直接调用 ``decode_sqlite_vector(row.face_feature, 512)``，
绕开了 ORM 的类型处理。这条路径此前只有"正常 float64 BLOB"被覆盖过，
float32 BLOB 与损坏长度 BLOB 都没有被验证过。

本轮只补测试，不改任何业务代码。
"""

from __future__ import annotations

import json
import struct
import uuid

import pytest
import sqlalchemy as sa

from app.db.models.face import Face
from app.db.models.photo import FileType, Photo
from app.db.models.user import User
from app.db.types import decode_sqlite_vector
from app.service import face_appearance_clusters as clusters


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


DIMENSIONS = 512
F64_BYTES = DIMENSIONS * 8
F32_BYTES = DIMENSIONS * 4


def _floats(count: int, seed: float = 0.25) -> list[float]:
    return [seed + index / 1000.0 for index in range(count)]


def _pack_f64(values: list[float]) -> bytes:
    return struct.pack(f"<{len(values)}d", *values)


def _pack_f32(values: list[float]) -> bytes:
    return struct.pack(f"<{len(values)}f", *values)


# --------------------------------------------------------------------------- #
# decode_sqlite_vector：直接调用的分支
# --------------------------------------------------------------------------- #


def test_decode_returns_none_for_a_missing_vector():
    # process_result_value 在 None 时先行返回，这条早退只有直接调用才会命中。
    assert decode_sqlite_vector(None) is None


def test_decode_unpacks_a_float64_blob():
    values = _floats(DIMENSIONS)

    result = decode_sqlite_vector(_pack_f64(values))

    assert isinstance(result, list)
    assert len(result) == DIMENSIONS
    assert result == pytest.approx(values)


@pytest.mark.parametrize("wrap", [bytes, bytearray, memoryview])
def test_decode_accepts_every_bytes_like_input(wrap):
    values = _floats(DIMENSIONS)

    result = decode_sqlite_vector(wrap(_pack_f64(values)))

    assert len(result) == DIMENSIONS
    assert result == pytest.approx(values)


def test_decode_unpacks_a_float32_blob():
    values = _floats(DIMENSIONS)

    result = decode_sqlite_vector(_pack_f32(values))

    assert len(result) == DIMENSIONS
    assert result == pytest.approx(values, rel=1e-6)


def test_decode_rejects_a_blob_with_the_wrong_byte_length():
    with pytest.raises(ValueError) as excinfo:
        decode_sqlite_vector(b"\x00" * 7)

    message = str(excinfo.value)
    assert f"Expected {F64_BYTES} or {F32_BYTES} bytes" in message
    assert f"{DIMENSIONS}-dimensional vector" in message
    assert "got 7" in message


def test_decode_rejects_an_empty_blob():
    with pytest.raises(ValueError, match="got 0"):
        decode_sqlite_vector(b"")


def test_decode_reads_a_legacy_json_vector():
    result = decode_sqlite_vector("[1.5, 2.5, 3.5]")

    assert result == [1.5, 2.5, 3.5]


def test_decode_returns_the_raw_json_payload_for_a_corrupt_legacy_string():
    # 调用方的护栏依赖"原样返回"，而不是在这里吞掉或转换损坏值。
    assert decode_sqlite_vector('["a", "b"]') == ["a", "b"]
    assert decode_sqlite_vector('"not-a-vector"') == "not-a-vector"


def test_decode_raises_on_a_string_that_is_not_json():
    with pytest.raises(json.JSONDecodeError):
        decode_sqlite_vector("not json at all")


def test_decode_passes_through_other_types_unchanged():
    payload = [1.0, 2.0]

    assert decode_sqlite_vector(payload) is payload
    assert decode_sqlite_vector(7) == 7


def test_decode_honours_a_custom_dimension_count():
    values = [1.0, 2.0, 3.0]

    assert decode_sqlite_vector(struct.pack("<3d", *values), 3) == values


def test_decode_reports_the_custom_dimension_count_in_the_error():
    with pytest.raises(ValueError, match="Expected 24 or 12 bytes for 3-dimensional vector"):
        decode_sqlite_vector(b"\x00" * 5, 3)


# --------------------------------------------------------------------------- #
# 生产调用点：face_appearance_clusters._unclustered_batch（SQLite 分支）
# --------------------------------------------------------------------------- #


@pytest.fixture
def owner(face_sqlite_session):
    db = face_sqlite_session
    user = User(id=uuid.uuid4(), username="decode-vector-owner",
                hashed_password="x", is_active=True)
    db.add(user)
    db.commit()
    return user


def _add_unclustered_face(db, owner, name="p.jpg"):
    photo = Photo(id=uuid.uuid4(), owner_id=owner.id, filename=name, file_path=name,
                  file_type=FileType.image, is_deleted=False)
    db.add(photo)
    db.flush()
    face = Face(photo_id=photo.id, face_feature=_floats(DIMENSIONS), is_deleted=False)
    db.add(face)
    db.commit()
    return face


def _overwrite_feature_blob(db, face, blob: bytes | str):
    # 绕过 ORM 的类型处理，直接写入原始 BLOB，模拟历史库/外部导入留下的字节。
    db.execute(
        sa.text("UPDATE faces SET face_feature = :blob WHERE id = :fid"),
        {"blob": blob, "fid": str(face.id)},
    )
    db.commit()


@pytest.mark.module_face
def test_unclustered_batch_decodes_a_float32_blob(face_sqlite_session, owner):
    db = face_sqlite_session
    face = _add_unclustered_face(db, owner)
    values = _floats(DIMENSIONS, seed=0.5)
    _overwrite_feature_blob(db, face, _pack_f32(values))

    rows = clusters._unclustered_batch(db, owner.id, 0)

    assert len(rows) == 1
    assert isinstance(rows[0].face_feature, list)
    assert len(rows[0].face_feature) == DIMENSIONS
    assert rows[0].face_feature == pytest.approx(values, rel=1e-6)


@pytest.mark.module_face
def test_unclustered_batch_decodes_a_float64_blob(face_sqlite_session, owner):
    db = face_sqlite_session
    _add_unclustered_face(db, owner)

    rows = clusters._unclustered_batch(db, owner.id, 0)

    assert len(rows) == 1
    assert isinstance(rows[0].face_feature, list)
    assert len(rows[0].face_feature) == DIMENSIONS


@pytest.mark.module_face
def test_unclustered_batch_surfaces_a_corrupt_blob_instead_of_a_wrong_dimension(face_sqlite_session, owner):
    db = face_sqlite_session
    face = _add_unclustered_face(db, owner)
    _overwrite_feature_blob(db, face, b"\x00" * 7)

    with pytest.raises(ValueError, match="512-dimensional vector"):
        clusters._unclustered_batch(db, owner.id, 0)


@pytest.mark.module_face
def test_unclustered_batch_reads_a_legacy_json_vector(face_sqlite_session, owner):
    db = face_sqlite_session
    face = _add_unclustered_face(db, owner)
    # 旧版向量以 JSON 文本落库；face_feature 是 BLOB 亲和列（无亲和转换），
    # 写入 str 会原样以 TEXT 存储，读回时 decode_sqlite_vector 才走 json.loads 分支。
    _overwrite_feature_blob(db, face, json.dumps([0.125] * DIMENSIONS))

    rows = clusters._unclustered_batch(db, owner.id, 0)

    assert len(rows) == 1
    assert rows[0].face_feature == pytest.approx([0.125] * DIMENSIONS)