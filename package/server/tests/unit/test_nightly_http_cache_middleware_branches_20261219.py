"""Coverage for the HTTP cache middleware edge branches (REQ-309).

``app/middleware/http_cache.py`` carries three middlewares:

* ``CustomGZipMiddleware`` - skips gzip for explicitly excluded paths;
* ``ConditionalETagMiddleware`` - attaches a weak ETag to JSON ``GET``/``HEAD``
  responses and answers ``304`` for a matching ``If-None-Match``;
* ``FieldsFilterMiddleware`` - projects ``?fields=`` onto the ``data`` payload
  of a ``GET`` response.

Only the happy path (list payload + a matching ETag) was pinned before. This
module covers the branches that decide *when* the middlewares must stay
silent: non-``GET`` methods, excluded prefixes, non-200 statuses, responses
that already carry an ETag or ``no-store``, non-JSON bodies, blank ``fields``
queries and the gzip exclusion list.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from app.middleware.http_cache import (
    ConditionalETagMiddleware,
    CustomGZipMiddleware,
    FieldsFilterMiddleware,
    _etag_weak_matches,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


def _build_client(**gzip_kwargs) -> TestClient:
    mini_app = FastAPI()
    mini_app.add_middleware(FieldsFilterMiddleware)
    mini_app.add_middleware(ConditionalETagMiddleware)
    mini_app.add_middleware(CustomGZipMiddleware, **gzip_kwargs)

    @mini_app.get("/api/items")
    def get_items():
        return {"code": 0, "data": [{"id": 1, "name": "one", "secret": "s1"}, {"id": 2, "name": "two", "secret": "s2"}]}

    @mini_app.get("/api/single")
    def get_single():
        return {"code": 0, "data": {"id": 1, "name": "one", "secret": "s1"}}

    @mini_app.get("/api/plain")
    def get_plain():
        return Response(content=b"not-json", media_type="text/plain")

    @mini_app.get("/medias/stream")
    def get_media():
        return {"code": 0, "data": {"id": 1}}

    @mini_app.get("/api/boom")
    def get_boom():
        raise RuntimeError("boom")

    @mini_app.post("/api/items")
    def post_items():
        return {"code": 0, "data": {"id": 1, "name": "one", "secret": "s1"}}

    return TestClient(mini_app, raise_server_exceptions=False)


def test_fields_filter_projects_list_payload_to_requested_fields():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.get("/api/items?fields=id,name")
    assert response.status_code == 200
    payload = response.json()
    assert payload["data"] == [{"id": 1, "name": "one"}, {"id": 2, "name": "two"}]


def test_fields_filter_projects_dict_payload_to_requested_fields():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.get("/api/single?fields=id")
    assert response.status_code == 200
    assert response.json()["data"] == {"id": 1}


def test_fields_filter_ignores_requests_that_are_not_get():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.post("/api/items?fields=id")
    assert response.status_code == 200
    assert response.json()["data"] == {"id": 1, "name": "one", "secret": "s1"}


def test_fields_filter_ignores_blank_fields_query():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.get("/api/single?fields=, ,")
    assert response.status_code == 200
    assert response.json()["data"] == {"id": 1, "name": "one", "secret": "s1"}


def test_fields_filter_keeps_non_json_body_untouched():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.get("/api/plain?fields=id")
    assert response.status_code == 200
    assert response.content == b"not-json"


def test_conditional_etag_is_skipped_for_non_get_methods():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.post("/api/items")
    assert response.status_code == 200
    assert "etag" not in response.headers


def test_conditional_etag_is_skipped_for_excluded_prefixes():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.get("/medias/stream")
    assert response.status_code == 200
    assert "etag" not in response.headers


def test_conditional_etag_is_skipped_for_error_statuses():
    client = _build_client(minimum_size=500, compresslevel=3)
    response = client.get("/api/boom")
    assert response.status_code == 500
    assert "etag" not in response.headers


def test_conditional_etag_keeps_a_response_supplied_etag():
    mini_app = FastAPI()
    mini_app.add_middleware(ConditionalETagMiddleware)

    @mini_app.get("/api/preset")
    def get_preset(response: Response):
        response.headers["ETag"] = 'W/"preset"'
        return {"code": 0, "data": {"id": 1}}

    client = TestClient(mini_app)
    response = client.get("/api/preset")
    assert response.status_code == 200
    assert response.headers["etag"] == 'W/"preset"'


def test_custom_gzip_skips_excluded_exact_path_and_suffix():
    client = _build_client(
        minimum_size=1,
        compresslevel=3,
        exclude_exact={"/api/plain"},
        exclude_paths=("/stream",),
    )
    excluded = client.get("/api/plain", headers={"Accept-Encoding": "gzip"})
    assert excluded.status_code == 200
    assert "content-encoding" not in excluded.headers

    suffix_excluded = client.get("/medias/stream", headers={"Accept-Encoding": "gzip"})
    assert suffix_excluded.status_code == 200
    assert "content-encoding" not in suffix_excluded.headers

    compressed = client.get("/api/single", headers={"Accept-Encoding": "gzip"})
    assert compressed.status_code == 200
    assert compressed.headers.get("content-encoding") == "gzip"


def test_etag_weak_matches_accepts_strong_weak_and_star_tokens():
    etag = 'W/"abc123"'
    assert _etag_weak_matches('"abc123"', etag) is True
    assert _etag_weak_matches('W/"abc123"', etag) is True
    assert _etag_weak_matches('w/"abc123"', etag) is True
    assert _etag_weak_matches('"other", "abc123"', etag) is True
    assert _etag_weak_matches("*", etag) is True
    assert _etag_weak_matches('"nope"', etag) is False
    assert _etag_weak_matches("", etag) is False
