from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.agent_token import AgentToken
from app.db.models.agent_action import AgentActionPlan
from app.db.models.album import Album
from app.db.models.face import Face, FaceIdentity
from app.db.models.photo import FileType, Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.models.user import User
from app.service import mcp_server


pytestmark = [pytest.mark.smoke, pytest.mark.module_agent]


@pytest.fixture()
def mcp_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(mcp_server, "SessionLocal", factory)
    try:
        yield factory
    finally:
        engine.dispose()


def _auth(user_id, scopes):
    return auth_context_var.set(AuthenticatedUser(AccessToken(
        token="ts_test",
        client_id="test-client",
        subject=str(user_id),
        scopes=scopes,
    )))


@pytest.mark.asyncio
async def test_mcp_protocol_lists_tools_and_owner_scopes_results(mcp_db):
    owner, stranger = uuid4(), uuid4()
    owned_photo, foreign_photo = uuid4(), uuid4()
    person = FaceIdentity(id=uuid4(), owner_id=owner, identity_name="旅行伙伴", is_deleted=False, is_hidden=False)
    with mcp_db() as db:
        db.add_all([
            User(id=owner, username="owner", hashed_password="x"),
            User(id=stranger, username="stranger", hashed_password="x"),
            Photo(id=owned_photo, owner_id=owner, filename="west-lake.jpg", file_path="west-lake.jpg", file_type=FileType.image, photo_time=datetime(2025, 5, 2, 10), is_deleted=False),
            Photo(id=foreign_photo, owner_id=stranger, filename="private.jpg", file_path="private.jpg", file_type=FileType.image, photo_time=datetime(2025, 5, 2, 11), is_deleted=False),
            PhotoMetadata(photo_id=owned_photo, city="杭州", address="西湖"),
            PhotoMetadata(photo_id=foreign_photo, city="杭州", address="西湖"),
            Album(id=uuid4(), owner_id=owner, name="杭州旅行", type="user", num_photos=1),
            Album(id=uuid4(), owner_id=stranger, name="他人私密相册", type="user", num_photos=1),
            person,
        ])
        db.flush()
        db.add(Face(photo_id=owned_photo, face_identity_id=person.id, is_deleted=False))
        db.commit()

    context_token = _auth(owner, list(mcp_server.READ_SCOPES))
    try:
        async with Client(mcp_server.mcp) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools.tools} == {
                "search_photos", "list_albums", "list_people",
                "investigate_memory", "get_person_timeline", "propose_album_organization",
                "create_album", "add_photos_to_album",
            }
            query_tools = [
                tool for tool in tools.tools
                if tool.name not in {"propose_album_organization", "create_album", "add_photos_to_album"}
            ]
            assert all(tool.annotations and tool.annotations.read_only_hint for tool in query_tools)
            assert all(tool.annotations and tool.annotations.destructive_hint is False for tool in tools.tools)

            search = await client.call_tool("search_photos", {"location": "杭州"})
            assert search.structured_content["total"] == 1
            assert search.structured_content["photos"][0]["photo_id"] == str(owned_photo)

            albums = await client.call_tool("list_albums", {})
            assert [item["name"] for item in albums.structured_content["albums"]] == ["杭州旅行"]

            people = await client.call_tool("list_people", {})
            assert people.structured_content["people"][0]["identity_id"] == str(person.id)
    finally:
        auth_context_var.reset(context_token)


@pytest.mark.asyncio
async def test_mcp_tool_rejects_missing_scope(mcp_db):
    owner = uuid4()
    with mcp_db() as db:
        db.add(User(id=owner, username="owner", hashed_password="x"))
        db.commit()
    context_token = _auth(owner, ["albums:read"])
    try:
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool("search_photos", {})
            assert result.is_error is True
            assert "photos:read" in result.content[0].text
    finally:
        auth_context_var.reset(context_token)


@pytest.mark.asyncio
async def test_mcp_album_proposal_requires_scope_and_does_not_execute(mcp_db):
    owner, photo_id = uuid4(), uuid4()
    with mcp_db() as db:
        db.add_all([
            User(id=owner, username="owner", hashed_password="x"),
            Photo(
                id=photo_id, owner_id=owner, filename="trip.jpg", file_path="trip.jpg",
                file_type=FileType.image, photo_time=datetime(2025, 5, 2, 10), is_deleted=False,
            ),
        ])
        db.commit()

    denied_context = _auth(owner, ["albums:read"])
    try:
        async with Client(mcp_server.mcp) as client:
            denied = await client.call_tool("propose_album_organization", {
                "name": "西湖回忆", "photo_ids": [str(photo_id)],
            })
            assert denied.is_error is True
            assert "albums:propose" in denied.content[0].text
    finally:
        auth_context_var.reset(denied_context)

    proposal_context = _auth(owner, ["albums:propose"])
    try:
        async with Client(mcp_server.mcp) as client:
            result = await client.call_tool("propose_album_organization", {
                "name": "西湖回忆", "photo_ids": [str(photo_id)], "tags": ["旅行"],
            })
            assert result.is_error is False
            assert result.structured_content["status"] == "proposed"
            assert result.structured_content["approval_url"].startswith("/agent/actions/")
    finally:
        auth_context_var.reset(proposal_context)

    with mcp_db() as db:
        assert db.query(Album).count() == 0
        plan = db.query(AgentActionPlan).one()
        assert plan.user_id == owner
        assert plan.operations["photo_ids"] == [str(photo_id)]


def test_approval_url_uses_public_app_origin(monkeypatch):
    plan_id = uuid4()
    monkeypatch.setenv("TRAILSNAP_PUBLIC_URL", "https://photos.example.com/")
    assert mcp_server._approval_url(plan_id) == f"https://photos.example.com/agent/actions/{plan_id}"


@pytest.mark.asyncio
async def test_mcp_direct_album_write_tools_require_scope_and_enforce_ownership(mcp_db):
    owner, stranger = uuid4(), uuid4()
    p1, p2, foreign_photo = uuid4(), uuid4(), uuid4()
    foreign_album = uuid4()
    with mcp_db() as db:
        db.add_all([
            User(id=owner, username="owner", hashed_password="x"),
            User(id=stranger, username="stranger", hashed_password="x"),
            Photo(id=p1, owner_id=owner, filename="a.jpg", file_path="a.jpg", file_type=FileType.image, photo_time=datetime(2025, 5, 2, 10), is_deleted=False),
            Photo(id=p2, owner_id=owner, filename="b.jpg", file_path="b.jpg", file_type=FileType.image, photo_time=datetime(2025, 5, 2, 11), is_deleted=False),
            Photo(id=foreign_photo, owner_id=stranger, filename="c.jpg", file_path="c.jpg", file_type=FileType.image, photo_time=datetime(2025, 5, 2, 12), is_deleted=False),
            Album(id=foreign_album, owner_id=stranger, name="他人相册", type="user", num_photos=0),
        ])
        db.commit()

    denied_context = _auth(owner, ["albums:read", "albums:propose"])
    try:
        async with Client(mcp_server.mcp) as client:
            denied = await client.call_tool("create_album", {"name": "直接相册", "photo_ids": [str(p1)]})
            assert denied.is_error is True
            assert "albums:write" in denied.content[0].text
    finally:
        auth_context_var.reset(denied_context)

    write_context = _auth(owner, ["albums:write"])
    try:
        async with Client(mcp_server.mcp) as client:
            created = await client.call_tool("create_album", {
                "name": "苏州周末", "description": "园林漫步", "photo_ids": [str(p1)],
            })
            assert created.is_error is False
            album_id = created.structured_content["album_id"]
            assert created.structured_content["photo_count"] == 1
            assert created.structured_content["cover_photo_id"] == str(p1)

            added = await client.call_tool("add_photos_to_album", {
                "album_id": album_id, "photo_ids": [str(p2)],
            })
            assert added.is_error is False
            assert added.structured_content["added_count"] == 1
            assert added.structured_content["photo_count"] == 2

            foreign_album_err = await client.call_tool("add_photos_to_album", {
                "album_id": str(foreign_album), "photo_ids": [str(p1)],
            })
            assert foreign_album_err.is_error is True

            foreign_photo_err = await client.call_tool("add_photos_to_album", {
                "album_id": album_id, "photo_ids": [str(foreign_photo)],
            })
            assert foreign_photo_err.is_error is True
    finally:
        auth_context_var.reset(write_context)


@pytest.mark.asyncio
async def test_agent_token_verifier_rejects_expired_and_preserves_scopes(mcp_db):
    owner = uuid4()
    with mcp_db() as db:
        db.add(User(id=owner, username="owner", hashed_password="x"))
        db.add_all([
            AgentToken(id=uuid4(), user_id=owner, name="mcp", token="ts_valid", expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1), scopes=["photos:read", "albums:propose", "albums:write", "photos:upload", "photos:delete"], is_deleted=False),
            AgentToken(id=uuid4(), user_id=owner, name="expired", token="ts_expired", expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1), scopes=list(mcp_server.READ_SCOPES), is_deleted=False),
        ])
        db.commit()

    verifier = mcp_server.AgentTokenVerifier()
    access = await verifier.verify_token("ts_valid")
    assert access is not None
    assert access.subject == str(owner)
    assert access.scopes == ["photos:read", "albums:propose", "albums:write", "photos:upload", "photos:delete"]
    assert await verifier.verify_token("ts_expired") is None
    assert await verifier.verify_token("jwt_not_allowed") is None
