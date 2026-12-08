import pytest
from fastapi import HTTPException

from app.schemas.agent_token import AGENT_TOKEN_SUPPORTED_SCOPES
from app.service.agent_token_access import enforce_agent_token_rest_access, required_rest_scope


pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]


@pytest.mark.parametrize(
    ("path", "scope"),
    [
        ("/photos", "photos:read"),
        ("/photos/abc", "photos:read"),
        ("/medias/abc/thumbnail", "photos:read"),
        ("/metadata", "photos:read"),
        ("/memories", "photos:read"),
        ("/chapters", "photos:read"),
        ("/ticket-wallet", "photos:read"),
        ("/albums/abc", "albums:read"),
        ("/faces/identities", "people:read"),
        ("/tasks", "tasks:read"),
        ("/settings/directories", "tasks:read"),
        ("/settings/directories/tree", "tasks:read"),
        ("/index/status", "tasks:read"),
        ("/medias/upload/up_123", "photos:upload"),
        ("/toolbox/duplicate-photos", "toolbox:execute"),
        ("/agent/actions", "albums:propose"),
    ],
)
def test_required_rest_scope_maps_read_domains(path, scope):
    assert required_rest_scope(path) == scope


def test_agent_token_allows_matching_read_scope_and_whoami():
    enforce_agent_token_rest_access("GET", "/photos", ["photos:read"])
    enforce_agent_token_rest_access("GET", "/metadata", ["photos:read"])
    enforce_agent_token_rest_access("GET", "/memories", ["photos:read"])
    enforce_agent_token_rest_access("GET", "/chapters", ["photos:read"])
    enforce_agent_token_rest_access("GET", "/ticket-wallet", ["photos:read"])
    enforce_agent_token_rest_access("GET", "/tasks/", ["tasks:read"])
    enforce_agent_token_rest_access("GET", "/settings/directories", ["tasks:read"])
    enforce_agent_token_rest_access("GET", "/toolbox/duplicate-photos", ["tasks:read"])
    enforce_agent_token_rest_access("GET", "/toolbox/duplicate-photos", ["toolbox:execute"])
    enforce_agent_token_rest_access("GET", "/users/me", [])
    enforce_agent_token_rest_access("POST", "/photos/batch-download", ["photos:read"])


def test_agent_token_rejects_missing_scope():
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access("GET", "/albums", ["photos:read"])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail.endswith("albums:read")


@pytest.mark.parametrize(
    ("method", "path", "scope"),
    [
        ("POST", "/medias", "photos:upload"),
        ("POST", "/medias/upload/init", "photos:upload"),
        ("DELETE", "/medias/upload/up_1", "photos:upload"),
        ("PUT", "/photos/123", "photos:write"),
        ("POST", "/photos/123/tags", "photos:write"),
        ("DELETE", "/photos/123/tags/456", "photos:write"),
        ("PUT", "/metadata", "photos:write"),
        ("POST", "/locations/scenes", "photos:write"),
        ("DELETE", "/photos/123", "photos:delete"),
        ("DELETE", "/photos/batch", "photos:delete"),
        ("POST", "/photos/batch", "photos:delete"),
        ("POST", "/photos/recycle-bin/restore", "photos:delete"),
        ("PUT", "/photos/swipe-filter/decisions", "photos:delete"),
        ("POST", "/albums", "albums:write"),
        ("PUT", "/albums/123", "albums:write"),
        ("DELETE", "/albums/123", "albums:write"),
        ("POST", "/faces/identities", "people:write"),
        ("POST", "/faces/identities/merge", "people:write"),
        ("POST", "/memories", "stories:write"),
        ("PATCH", "/chapters/123", "stories:write"),
        ("PUT", "/moments/day-captions/2026-01-01", "stories:write"),
        ("PUT", "/agent/artifacts/123", "stories:write"),
        ("POST", "/ticket-wallet/import", "stories:write"),
        ("POST", "/tasks", "tasks:write"),
        ("POST", "/tasks/123/retry", "tasks:write"),
        ("DELETE", "/tasks/failed", "tasks:write"),
        ("POST", "/index/rebuild", "tasks:write"),
        ("POST", "/settings/directories/scan-all", "tasks:write"),
        ("POST", "/toolbox/organize/tasks", "toolbox:execute"),
        ("POST", "/photos/batch/transfer", "toolbox:execute"),
    ],
)
def test_agent_token_allows_matching_write_and_high_risk_scopes(method, path, scope):
    enforce_agent_token_rest_access(method, path, [scope])

    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, path, ["photos:read", "albums:read", "people:read"])
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail.endswith(scope)


@pytest.mark.parametrize(
    ("method", "path", "scopes"),
    [
        ("DELETE", "/photos/123", ["photos:write"]),
        ("POST", "/photos/batch", ["photos:write", "albums:write"]),
        ("POST", "/photos/batch/transfer", ["photos:write"]),
        ("PUT", "/photos/123/file", ["photos:write"]),
        ("POST", "/agent/actions/123/execute", ["albums:propose", "albums:write"]),
        ("POST", "/albums", ["albums:propose"]),
    ],
)
def test_agent_token_enforces_privilege_separation(method, path, scopes):
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, path, scopes)
    assert exc_info.value.status_code == 403


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/privacy/status"),
        ("GET", "/privacy/photos"),
        ("GET", "/tokens"),
        ("POST", "/tokens"),
        ("POST", "/auth/login"),
        ("GET", "/settings"),
        ("PUT", "/settings"),
        ("POST", "/settings/directories"),
        ("DELETE", "/photos/recycle-bin/permanent"),
        ("POST", "/photos/recycle-bin/purge"),
        ("GET", "/photos/recycle-bin/purge/job-1"),
        ("GET", "/notifications/events"),
        ("PUT", "/photos/123/file"),
    ],
)
def test_agent_token_denies_hard_red_lines_even_with_all_scopes(method, path):
    with pytest.raises(HTTPException) as exc_info:
        enforce_agent_token_rest_access(method, path, AGENT_TOKEN_SUPPORTED_SCOPES)
    assert exc_info.value.status_code == 403
