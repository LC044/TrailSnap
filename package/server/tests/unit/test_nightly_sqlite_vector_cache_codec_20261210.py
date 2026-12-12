"""Nightly unit tests for the SQLite vector cache codec helpers (REQ-301 / PR #569).

Covers the pure decoding/normalisation helpers that the PR-level integration tests
(test_sqlite_vector_cache.py) never exercise directly: env parsing, blob/JSON
decoding, invalid-row handling and SQL scope composition.
"""

from __future__ import annotations

import json
import struct

import numpy as np
import pytest

from app.service.sqlite_vector_cache import (
    SqliteVectorSearchCache,
    _decode_single_vector,
    _decode_vectors_into,
    _env_float,
    _normalize_rows_inplace,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_search]


def test_env_float_falls_back_to_default_for_missing_blank_and_invalid(monkeypatch):
    monkeypatch.delenv("TS_VECTOR_CACHE_TEST_MB", raising=False)
    assert _env_float("TS_VECTOR_CACHE_TEST_MB", 64.0) == 64.0

    monkeypatch.setenv("TS_VECTOR_CACHE_TEST_MB", "   ")
    assert _env_float("TS_VECTOR_CACHE_TEST_MB", 64.0) == 64.0

    monkeypatch.setenv("TS_VECTOR_CACHE_TEST_MB", "not-a-number")
    assert _env_float("TS_VECTOR_CACHE_TEST_MB", 64.0) == 64.0

    monkeypatch.setenv("TS_VECTOR_CACHE_TEST_MB", "12.5")
    assert _env_float("TS_VECTOR_CACHE_TEST_MB", 64.0) == pytest.approx(12.5)


def test_decode_single_vector_handles_blob_json_and_invalid_payloads():
    dim = 4

    f64_blob = struct.pack("<4d", 1.0, 2.0, 3.0, 4.0)
    decoded = _decode_single_vector(f64_blob, dim, np)
    assert decoded is not None
    assert decoded.dtype == np.float32
    assert decoded.tolist() == [1.0, 2.0, 3.0, 4.0]

    f32_blob = struct.pack("<4f", 0.5, 1.5, 2.5, 3.5)
    decoded_f32 = _decode_single_vector(memoryview(f32_blob), dim, np)
    assert decoded_f32 is not None
    assert decoded_f32.tolist() == [0.5, 1.5, 2.5, 3.5]

    # Blob whose byte length matches neither dim*8 nor dim*4 must be rejected.
    assert _decode_single_vector(struct.pack("<3d", 1.0, 2.0, 3.0), dim, np) is None

    assert _decode_single_vector(None, dim, np) is None

    decoded_json = _decode_single_vector(json.dumps([1.0, 2.0, 3.0, 4.0]), dim, np)
    assert decoded_json is not None
    assert decoded_json.tolist() == [1.0, 2.0, 3.0, 4.0]

    assert _decode_single_vector("{not json", dim, np) is None
    assert _decode_single_vector(json.dumps([1.0, 2.0]), dim, np) is None
    assert _decode_single_vector([1.0, 2.0], dim, np) is None
    assert _decode_single_vector([1.0, 2.0, 3.0, 4.0, 5.0], dim, np) is None


def test_normalize_rows_inplace_zeroes_and_rejects_degenerate_rows():
    empty = np.zeros((0, 4), dtype=np.float32)
    valid_empty = _normalize_rows_inplace(empty, np)
    assert valid_empty.shape == (0,)
    assert valid_empty.dtype == np.bool_

    block = np.array(
        [
            [3.0, 4.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 0.0],
            [float("nan"), 1.0, 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    valid = _normalize_rows_inplace(block, np)

    assert valid.tolist() == [True, False, False]
    assert block[0].tolist() == pytest.approx([0.6, 0.8, 0.0, 0.0])
    assert block[1].tolist() == [0.0, 0.0, 0.0, 0.0]
    assert block[2].tolist() == [0.0, 0.0, 0.0, 0.0]


def test_decode_vectors_into_uses_blob_fast_path_and_mixed_legacy_rows():
    dim = 4

    f64_rows = [
        ("p1", 1, struct.pack("<4d", 3.0, 4.0, 0.0, 0.0)),
        ("p2", 1, struct.pack("<4d", 0.0, 0.0, 0.0, 0.0)),
    ]
    matrix = np.zeros((2, dim), dtype=np.float32)
    valid = np.zeros(2, dtype=np.bool_)
    _decode_vectors_into(f64_rows, matrix, valid, 0, dim, np)
    assert valid.tolist() == [True, False]
    assert matrix[0].tolist() == pytest.approx([0.6, 0.8, 0.0, 0.0])
    assert matrix[1].tolist() == [0.0, 0.0, 0.0, 0.0]

    f32_rows = [("p3", 1, struct.pack("<4f", 0.0, 0.0, 1.0, 0.0))]
    matrix32 = np.zeros((1, dim), dtype=np.float32)
    valid32 = np.zeros(1, dtype=np.bool_)
    _decode_vectors_into(f32_rows, matrix32, valid32, 0, dim, np)
    assert valid32.tolist() == [True]
    assert matrix32[0].tolist() == pytest.approx([0.0, 0.0, 1.0, 0.0])

    # Mixed legacy payloads must fall back to per-row decoding; unusable rows stay invalid.
    mixed_rows = [
        ("p4", 1, json.dumps([0.0, 2.0, 0.0, 0.0])),
        ("p5", 1, None),
    ]
    mixed_matrix = np.zeros((2, dim), dtype=np.float32)
    mixed_valid = np.zeros(2, dtype=np.bool_)
    _decode_vectors_into(mixed_rows, mixed_matrix, mixed_valid, 0, dim, np)
    assert mixed_valid.tolist() == [True, False]
    assert mixed_matrix[0].tolist() == pytest.approx([0.0, 1.0, 0.0, 0.0])
    assert mixed_matrix[1].tolist() == [0.0, 0.0, 0.0, 0.0]

    # Empty row list is a no-op that must not touch the output buffers.
    untouched = np.full((1, dim), 9.0, dtype=np.float32)
    untouched_valid = np.ones(1, dtype=np.bool_)
    _decode_vectors_into([], untouched, untouched_valid, 0, dim, np)
    assert untouched.tolist() == [[9.0, 9.0, 9.0, 9.0]]
    assert untouched_valid.tolist() == [True]


def test_scope_sql_filters_by_owner_and_public_flag():
    count_sql, meta_sql, full_sql, params = SqliteVectorSearchCache._scope_sql(
        "user-1", public_only=True
    )
    assert "p.owner_id = ?" in count_sql
    assert "p.is_hidden = 0 AND p.vault_id IS NULL" in count_sql
    assert "p.is_deleted = 0" in count_sql
    assert "iv.embedding" in full_sql
    assert "iv.content_revision" in meta_sql
    assert params == ("user-1",)

    count_sql_private, _, _, params_private = SqliteVectorSearchCache._scope_sql(
        "user-1", public_only=False
    )
    assert "is_hidden" not in count_sql_private
    assert params_private == ("user-1",)

    count_sql_all, meta_sql_all, full_sql_all, params_all = SqliteVectorSearchCache._scope_sql(
        None
    )
    assert "p.owner_id" not in count_sql_all
    assert "JOIN photos" not in count_sql_all
    assert "iv.photo_id" in meta_sql_all
    assert "iv.embedding" in full_sql_all
    assert params_all == ()
