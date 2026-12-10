"""值守2（2026-12-10）：Agent Token REST 授权细粒度权限的剩余盲区。

覆盖既有 test_agent_token_access.py 未涉及的分支：
ALWAYS_ALLOWED_SAFE_PATHS 白名单、非标准 HTTP 方法的拒绝、required_rest_scope
对拒绝路径返回 None、WRITE_EXACT_SCOPES 的上传/回收站分支，以及单张照片
写方法与 SAFE_EXACT_SCOPES 多 scope 命中。
"""

import pytest
from fastapi import HTTPException

from app.service.agent_token_access import (
    accepted_rest_scopes,
    enforce_agent_token_rest_access,
    required_rest_scope,
)

pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]


def test_health_check_and_discovery_are_allowed_without_any_scope():
    enforce_agent_token_rest_access("GET", "/health-check", [])
    enforce_agent_token_rest_access("GET", "/discovery", [])
    enforce_agent_token_rest_access("HEAD", "/health-check", [])


def test_always_allowed_safe_paths_do_not_extend_to_write_methods():
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access("POST", "/discovery", ["photos:read"])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Agent Token 无权访问此接口"


@pytest.mark.parametrize("method", ["TRACE", "CONNECT", "PROPFIND"])
def test_unsupported_http_methods_are_rejected_before_path_checks(method):
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, "/photos", ["photos:read"])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Agent Token 无权使用此请求方法"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/tokens"),
        ("GET", "/privacy/status"),
        ("GET", "/settings"),
        ("PUT", "/photos/123/file"),
        ("POST", "/agent/actions/123/execute"),
        ("POST", "/photos/123"),
        ("DELETE", "/photos/recycle-bin"),
    ],
)
def test_denied_paths_have_no_accepted_scope(method, path):
    assert required_rest_scope(path, method) is None
    assert accepted_rest_scopes(path, method) is None


@pytest.mark.parametrize(
    ("method", "path", "scope"),
    [
        ("POST", "/medias/folders", "photos:upload"),
        ("POST", "/medias/backup/check", "photos:upload"),
        ("POST", "/medias/backup/live/check", "photos:upload"),
        ("POST", "/medias/backup/live", "photos:upload"),
        ("POST", "/medias/upload/chunk", "photos:upload"),
        ("POST", "/medias/upload/finish", "photos:upload"),
        ("POST", "/photos/recycle-bin/restore-all", "photos:delete"),
        ("GET", "/index/logs", "tasks:read"),
        ("GET", "/medias/folders", "photos:upload"),
    ],
)
def test_exact_scope_tables_are_applied(method, path, scope):
    assert required_rest_scope(path, method) == scope
    enforce_agent_token_rest_access(method, path, [scope])


def test_media_folders_read_accepts_either_of_its_scopes():
    enforce_agent_token_rest_access("GET", "/medias/folders", ["photos:read"])
    enforce_agent_token_rest_access("GET", "/medias/folders", ["photos:upload"])


def test_missing_scope_error_reports_the_primary_accepted_scope():
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access("POST", "/medias/folders", ["photos:read"])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Agent Token 缺少权限: photos:upload"