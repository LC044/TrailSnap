"""Agent Token REST 授权矩阵回归（REQ-299 细粒度权限）。

以数据驱动方式锁定 app/service/agent_token_access.py 的
读/写路径权限表：表里新增或调整任一条目，这里都会立刻暴露，
避免"某个写接口悄悄落到无权限或错误权限"。

覆盖既有单测未触及的分支：非白名单 HTTP 方法、
ALWAYS_ALLOWED_SAFE_PATHS，以及读写权限表中的部分条目。
"""

import pytest
from fastapi import HTTPException

from app.service.agent_token_access import (
    ALWAYS_ALLOWED_SAFE_PATHS,
    SAFE_EXACT_SCOPES,
    SAFE_PREFIX_SCOPES,
    WRITE_EXACT_SCOPES,
    WRITE_PREFIX_SCOPES,
    enforce_agent_token_rest_access,
    required_rest_scope,
)


pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]

# 与任何权限表都不相交的作用域，用于验证"缺少权限"分支。
UNKNOWN_SCOPE = "tasks:write"
# 与任何写权限表都不相交的作用域。
UNRELATED_WRITE_SCOPE = "albums:read"


@pytest.mark.parametrize("method", ["TRACE", "CONNECT", "PROPFIND"])
def test_agent_token_rejects_methods_outside_allowlist(method):
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, "/photos", ["photos:read"])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Agent Token 无权使用此请求方法"


@pytest.mark.parametrize("path", sorted(ALWAYS_ALLOWED_SAFE_PATHS))
def test_always_allowed_safe_paths_need_no_scope(path):
    enforce_agent_token_rest_access("GET", path, [])


@pytest.mark.parametrize(
    ("path", "scopes"),
    [(path, scopes) for path, scopes in sorted(SAFE_EXACT_SCOPES.items())],
)
def test_safe_exact_scope_table_matches_policy(path, scopes):
    assert required_rest_scope(path, "GET") == scopes[0]

    enforce_agent_token_rest_access("GET", path, [scopes[0]])

    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access("GET", path, [UNKNOWN_SCOPE])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail.endswith(scopes[0])


@pytest.mark.parametrize(
    ("path", "scopes"),
    [(f"{prefix}/sample", scopes) for prefix, scopes in SAFE_PREFIX_SCOPES],
)
def test_safe_prefix_scope_table_matches_policy(path, scopes):
    assert required_rest_scope(path, "GET") == scopes[0]

    enforce_agent_token_rest_access("GET", path, [scopes[0]])

    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access("GET", path, [UNKNOWN_SCOPE])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail.endswith(scopes[0])


@pytest.mark.parametrize(
    ("method", "path", "scopes"),
    [(method, path, scopes) for (method, path), scopes in sorted(WRITE_EXACT_SCOPES.items())],
)
def test_write_exact_scope_table_matches_policy(method, path, scopes):
    assert required_rest_scope(path, method) == scopes[0]

    enforce_agent_token_rest_access(method, path, [scopes[0]])

    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, path, [UNRELATED_WRITE_SCOPE])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail.endswith(scopes[0])


@pytest.mark.parametrize(
    ("method", "path", "scopes"),
    [
        (method, f"{prefix}/sample", scopes)
        for methods, prefix, scopes in WRITE_PREFIX_SCOPES
        for method in sorted(methods)
    ],
)
def test_write_prefix_scope_table_matches_policy(method, path, scopes):
    assert required_rest_scope(path, method) == scopes[0]

    enforce_agent_token_rest_access(method, path, [scopes[0]])

    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, path, [UNRELATED_WRITE_SCOPE])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail.endswith(scopes[0])
