"""MCP 直写相册工具（REQ-299）的入参校验边界。

覆盖 app/service/mcp_server.py 中 create_album / add_photos_to_album 的
纯校验分支：UUID 解析、照片 ID 去重与上限、相册名长度限制。
这些分支在任何数据库访问之前触发，用例无需真实 DB。
"""

from uuid import uuid4

import pytest
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError

from app.service import mcp_server


pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]


@pytest.fixture()
def album_write_context():
    """以 albums:write 权限的 Agent Token 身份调用工具。"""
    owner = uuid4()
    token = auth_context_var.set(AuthenticatedUser(AccessToken(
        token="ts_test",
        client_id="test-client",
        subject=str(owner),
        scopes=["albums:write"],
    )))
    try:
        yield owner
    finally:
        auth_context_var.reset(token)


@pytest.mark.parametrize("value", ["not-a-uuid", "", "1234", None, 42])
def test_parse_uuid_rejects_invalid_values(value):
    with pytest.raises(ToolError) as exc_info:
        mcp_server._parse_uuid(value, "album_id")
    assert "album_id格式无效" in str(exc_info.value)


def test_parse_uuid_accepts_valid_uuid():
    photo_id = uuid4()
    assert mcp_server._parse_uuid(str(photo_id), "photo_id") == photo_id


def test_parse_photo_uuids_dedups_and_keeps_order():
    first, second, third = uuid4(), uuid4(), uuid4()
    parsed = mcp_server._parse_photo_uuids([str(first), str(second), str(first), str(third)])
    assert parsed == [first, second, third]


def test_parse_photo_uuids_allows_empty_only_when_explicit():
    assert mcp_server._parse_photo_uuids([], allow_empty=True) == []

    with pytest.raises(ToolError) as exc_info:
        mcp_server._parse_photo_uuids([])
    assert "至少需要提供 1 张照片 ID" in str(exc_info.value)

    with pytest.raises(ToolError) as exc_info:
        mcp_server._parse_photo_uuids(None)
    assert "至少需要提供 1 张照片 ID" in str(exc_info.value)


def test_parse_photo_uuids_enforces_500_photo_limit():
    within_limit = [str(uuid4()) for _ in range(500)]
    assert len(mcp_server._parse_photo_uuids(within_limit)) == 500

    over_limit = [str(uuid4()) for _ in range(501)]
    with pytest.raises(ToolError) as exc_info:
        mcp_server._parse_photo_uuids(over_limit)
    assert "单次最多操作 500 张照片" in str(exc_info.value)


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_create_album_rejects_invalid_name(album_write_context, name):
    with pytest.raises(ToolError) as exc_info:
        mcp_server.create_album(name=name)
    assert "相册名称不能为空且不能超过 100 个字符" in str(exc_info.value)


def test_create_album_rejects_invalid_photo_id(album_write_context):
    with pytest.raises(ToolError) as exc_info:
        mcp_server.create_album(name="苏州周末", photo_ids=["bad-id"])
    assert "photo_id格式无效" in str(exc_info.value)


def test_add_photos_to_album_rejects_invalid_album_id(album_write_context):
    with pytest.raises(ToolError) as exc_info:
        mcp_server.add_photos_to_album(album_id="bad-id", photo_ids=[str(uuid4())])
    assert "album_id格式无效" in str(exc_info.value)


def test_add_photos_to_album_requires_at_least_one_photo(album_write_context):
    with pytest.raises(ToolError) as exc_info:
        mcp_server.add_photos_to_album(album_id=str(uuid4()), photo_ids=[])
    assert "至少需要提供 1 张照片 ID" in str(exc_info.value)


def test_album_write_tools_require_albums_write_scope():
    """缺少 albums:write 时应在触碰数据前被拒绝。"""
    token = auth_context_var.set(AuthenticatedUser(AccessToken(
        token="ts_test",
        client_id="test-client",
        subject=str(uuid4()),
        scopes=["albums:read", "albums:propose"],
    )))
    try:
        with pytest.raises(ToolError) as exc_info:
            mcp_server.create_album(name="越权相册")
        assert "Agent Token 缺少权限: albums:write" in str(exc_info.value)
    finally:
        auth_context_var.reset(token)
