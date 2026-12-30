"""TrailSnap's least-privilege Model Context Protocol surface.

The MCP transport deliberately reuses Agent Tokens instead of accepting user
JWTs. Each tool resolves the owner from the verified token and checks its own
least-privilege scope before touching the database.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse
from uuid import UUID

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import String, cast, func, or_

from app.crud import album as crud_album
from app.crud.agent_token import get_token_by_string
from app.db.models.album import Album
from app.db.models.face import Face, FaceIdentity
from app.db.models.image_score import PhotoAnalysis
from app.db.models.ocr import OCR
from app.db.models.photo import Photo
from app.db.models.photo_metadata import PhotoMetadata
from app.db.session import SessionLocal
from app.service.agent.album_p0 import build_person_timeline, investigate_memory_clues, photo_contexts
from app.schemas.agent_token import AGENT_TOKEN_READ_SCOPES, AGENT_TOKEN_SUPPORTED_SCOPES
from app.schemas.album import AlbumCreate
from app.service.agent.actions import propose_album_plan


SUPPORTED_SCOPES = frozenset(AGENT_TOKEN_SUPPORTED_SCOPES)
READ_SCOPES = frozenset(AGENT_TOKEN_READ_SCOPES)
READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
PROPOSAL_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)


class AgentTokenVerifier(TokenVerifier):
    """Adapt TrailSnap Agent Tokens to the MCP SDK resource-server contract."""

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token.startswith("ts_"):
            return None
        with SessionLocal() as db:
            agent_token = get_token_by_string(db, token)
            if not agent_token or agent_token.expires_at < datetime.now(timezone.utc).replace(tzinfo=None):
                return None
            scopes = [scope for scope in (agent_token.scopes or []) if scope in SUPPORTED_SCOPES]
            return AccessToken(
                token=token,
                client_id=str(agent_token.id),
                subject=str(agent_token.user_id),
                scopes=scopes,
                expires_at=int(agent_token.expires_at.replace(tzinfo=timezone.utc).timestamp()),
                claims={"token_name": agent_token.name},
            )


def _endpoint_urls() -> tuple[str, str]:
    explicit = os.getenv("TRAILSNAP_MCP_URL", "").strip().rstrip("/")
    if explicit:
        parsed = urlparse(explicit)
        return f"{parsed.scheme}://{parsed.netloc}", f"{explicit}/"
    public = os.getenv("TRAILSNAP_PUBLIC_URL", "").strip().rstrip("/")
    if public:
        return f"{public}/api", f"{public}/api/mcp/"
    return "http://localhost:8000", "http://localhost:8000/mcp/"


def _transport_security() -> TransportSecuritySettings | None:
    """Keep localhost-safe defaults, but support the configured public host."""
    _, resource_url = _endpoint_urls()
    parsed = urlparse(resource_url)
    configured = [item.strip() for item in os.getenv("TRAILSNAP_MCP_ALLOWED_HOSTS", "").split(",") if item.strip()]
    if not os.getenv("TRAILSNAP_PUBLIC_URL", "").strip() and not os.getenv("TRAILSNAP_MCP_URL", "").strip() and not configured:
        return None
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    if parsed.hostname:
        hosts.extend([parsed.hostname, f"{parsed.hostname}:*"])
    hosts.extend(configured)
    origins = [f"{parsed.scheme}://{parsed.netloc}"] if parsed.scheme and parsed.netloc else []
    return TransportSecuritySettings(
        allowed_hosts=list(dict.fromkeys(hosts)),
        allowed_origins=origins,
    )


def _approval_url(plan_id: UUID) -> str:
    public = os.getenv("TRAILSNAP_PUBLIC_URL", "").strip().rstrip("/")
    if public:
        return f"{public}/agent/actions/{plan_id}"
    explicit_mcp = os.getenv("TRAILSNAP_MCP_URL", "").strip()
    if explicit_mcp:
        parsed = urlparse(explicit_mcp)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}/agent/actions/{plan_id}"
    return f"/agent/actions/{plan_id}"


def _principal(required_scope: str) -> UUID:
    access_token = get_access_token()
    if not access_token or not access_token.subject:
        raise ToolError("无法识别 Agent Token 所属用户")
    if required_scope not in access_token.scopes:
        raise ToolError(f"Agent Token 缺少权限: {required_scope}")
    try:
        return UUID(access_token.subject)
    except ValueError as exc:  # pragma: no cover - verifier always emits UUID subjects
        raise ToolError("Agent Token 用户标识无效") from exc


def _parse_date(value: str | None, label: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ToolError(f"{label}格式必须为 YYYY-MM-DD") from exc


issuer_url, resource_url = _endpoint_urls()
mcp = MCPServer(
    "TrailSnap",
    title="TrailSnap 相册",
    description="安全查询照片与回忆，创建待用户确认的相册提案，并在授予相应写权限时执行直接相册整理。",
    instructions="所有结果均属于 Agent Token 的所有者。候选回忆是可解释线索；propose_album_organization 不会直接执行，必须把 approval_url 交给用户确认；create_album 与 add_photos_to_album 需要 albums:write 权限。",
    version="0.2.0",
    token_verifier=AgentTokenVerifier(),
    auth=AuthSettings(
        issuer_url=issuer_url,
        resource_server_url=resource_url,
        required_scopes=[],
    ),
)


@mcp.tool(structured_output=True, annotations=READ_ONLY_ANNOTATIONS)
def search_photos(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    location: Optional[str] = None,
    ocr_text: Optional[str] = None,
    media_type: Optional[str] = None,
    orientation: Optional[str] = None,
    has_people: Optional[bool] = None,
    min_quality_score: Optional[float] = None,
    min_memory_score: Optional[float] = None,
    cursor: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    """多维搜索照片，返回安全元数据和缩略图 URL，不返回原始文件路径。"""
    user_id = _principal("photos:read")
    start, end = _parse_date(start_date, "开始日期"), _parse_date(end_date, "结束日期")
    if start and end and start > end:
        raise ToolError("开始日期不能晚于结束日期")
    if orientation and orientation not in {"landscape", "portrait", "square"}:
        raise ToolError("orientation 只能是 landscape、portrait 或 square")
    offset, page_size = max(cursor, 0), min(max(limit, 1), 30)

    with SessionLocal() as db:
        query = (
            db.query(Photo.id, Photo.photo_time)
            .outerjoin(PhotoMetadata, PhotoMetadata.photo_id == Photo.id)
            .filter(Photo.owner_id == user_id, Photo.is_deleted.is_(False))
        )
        if start:
            query = query.filter(Photo.photo_time >= start)
        if end:
            query = query.filter(Photo.photo_time < end + timedelta(days=1))
        if location:
            pattern = f"%{location}%"
            query = query.filter(or_(
                PhotoMetadata.country.ilike(pattern), PhotoMetadata.province.ilike(pattern),
                PhotoMetadata.city.ilike(pattern), PhotoMetadata.district.ilike(pattern),
                PhotoMetadata.address.ilike(pattern),
            ))
        if ocr_text:
            from app.crud.ocr_search import ocr_matching_photo_ids_clause

            query = query.filter(ocr_matching_photo_ids_clause(db, ocr_text))
        if media_type:
            query = query.filter(cast(Photo.file_type, String) == media_type)
        if orientation == "landscape":
            query = query.filter(Photo.width > Photo.height)
        elif orientation == "portrait":
            query = query.filter(Photo.height > Photo.width)
        elif orientation == "square":
            query = query.filter(Photo.height == Photo.width)
        if has_people is True:
            query = query.filter(Photo.faces.any(Face.is_deleted.is_(False)))
        elif has_people is False:
            query = query.filter(~Photo.faces.any(Face.is_deleted.is_(False)))
        if min_quality_score is not None or min_memory_score is not None:
            query = query.join(PhotoAnalysis, PhotoAnalysis.photo_id == Photo.id)
        if min_quality_score is not None:
            query = query.filter(PhotoAnalysis.quality_score >= min_quality_score)
        if min_memory_score is not None:
            query = query.filter(PhotoAnalysis.memory_score >= min_memory_score)

        total = query.order_by(None).distinct().count()
        ids = [
            str(row[0]) for row in query.distinct()
            .order_by(Photo.photo_time.desc().nulls_last())
            .offset(offset).limit(page_size).all()
        ]
        return {
            "total": total,
            "returned": len(ids),
            "next_cursor": offset + len(ids) if offset + len(ids) < total else None,
            "photos": photo_contexts(db, str(user_id), ids),
        }


@mcp.tool(structured_output=True, annotations=READ_ONLY_ANNOTATIONS)
def list_albums(cursor: int = 0, limit: int = 30) -> dict[str, Any]:
    """列出当前用户可访问的相册及封面、类型和照片数量。"""
    user_id = _principal("albums:read")
    offset, page_size = max(cursor, 0), min(max(limit, 1), 100)
    with SessionLocal() as db:
        albums = crud_album.get_albums(db, skip=offset, limit=page_size + 1, user_id=user_id)
        has_more = len(albums) > page_size
        albums = albums[:page_size]
        return {
            "next_cursor": offset + page_size if has_more else None,
            "albums": [{
                "album_id": str(album.id),
                "name": album.name,
                "description": album.description,
                "type": album.type,
                "photo_count": album.num_photos or 0,
                "created_at": album.create_time.isoformat() if album.create_time else None,
                "cover_photo_id": str(album.cover_id) if album.cover_id else None,
                "cover_thumbnail_url": f"/api/medias/{album.cover_id}/thumbnail" if album.cover_id else None,
                "shared_with_me": album.owner_id != user_id,
            } for album in albums],
        }


@mcp.tool(structured_output=True, annotations=READ_ONLY_ANNOTATIONS)
def list_people(cursor: int = 0, limit: int = 30) -> dict[str, Any]:
    """列出当前用户的可见人物及其照片数量，供人物时间线选择 identity_id。"""
    user_id = _principal("people:read")
    offset, page_size = max(cursor, 0), min(max(limit, 1), 100)
    with SessionLocal() as db:
        counts = (
            db.query(Face.face_identity_id, func.count(func.distinct(Face.photo_id)).label("photo_count"))
            .join(Photo, Photo.id == Face.photo_id)
            .filter(Photo.owner_id == user_id, Photo.is_deleted.is_(False), Face.is_deleted.is_(False))
            .group_by(Face.face_identity_id).subquery()
        )
        query = (
            db.query(FaceIdentity, func.coalesce(counts.c.photo_count, 0))
            .outerjoin(counts, counts.c.face_identity_id == FaceIdentity.id)
            .filter(
                FaceIdentity.owner_id == user_id,
                FaceIdentity.is_deleted.is_(False),
                FaceIdentity.is_hidden.is_(False),
            )
            .order_by(func.coalesce(counts.c.photo_count, 0).desc(), FaceIdentity.identity_name)
        )
        total = query.order_by(None).count()
        rows = query.offset(offset).limit(page_size).all()
        return {
            "total": total,
            "next_cursor": offset + len(rows) if offset + len(rows) < total else None,
            "people": [{
                "identity_id": str(identity.id), "name": identity.identity_name,
                "description": identity.description, "tags": identity.tags or [],
                "photo_count": count,
                "default_face_id": identity.default_face_id,
            } for identity, count in rows],
        }


@mcp.tool(structured_output=True, annotations=READ_ONLY_ANNOTATIONS)
def investigate_memory(
    query_text: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    locations: Optional[list[str]] = None,
    persons: Optional[list[str]] = None,
    text_terms: Optional[list[str]] = None,
    semantic_photo_ids: Optional[list[str]] = None,
    max_events: int = 8,
) -> dict[str, Any]:
    """融合日期、地点、人物、OCR/描述文字等模糊线索，返回可解释的候选回忆事件。"""
    user_id = _principal("photos:read")
    with SessionLocal() as db:
        try:
            return investigate_memory_clues(
                db, str(user_id), query_text, start_date, end_date, locations,
                persons, text_terms, semantic_photo_ids, max_events,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc


@mcp.tool(structured_output=True, annotations=READ_ONLY_ANNOTATIONS)
def get_person_timeline(
    identity_id: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    max_events: int = 20,
) -> dict[str, Any]:
    """按人物聚合年份、事件、地点、同行者和代表照片，生成只读人物时间线。"""
    user_id = _principal("people:read")
    with SessionLocal() as db:
        try:
            return build_person_timeline(db, str(user_id), identity_id, start_date, end_date, max_events)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc


@mcp.tool(structured_output=True, annotations=PROPOSAL_ANNOTATIONS)
def propose_album_organization(
    name: str,
    photo_ids: list[str],
    description: Optional[str] = None,
    cover_photo_id: Optional[str] = None,
    tags: Optional[list[str]] = None,
    summary: Optional[str] = None,
) -> dict[str, Any]:
    """创建相册整理提案并返回站内审批链接；不会直接修改相册或照片。"""
    user_id = _principal("albums:propose")
    with SessionLocal() as db:
        try:
            plan = propose_album_plan(
                db=db,
                user_id=user_id,
                session_id=None,
                name=name,
                description=description,
                photo_ids=photo_ids,
                cover_photo_id=cover_photo_id,
                tags=tags,
                summary=summary,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return {
            "plan_id": str(plan.id),
            "status": plan.status,
            "expires_at": plan.expires_at.isoformat() if plan.expires_at else None,
            "approval_url": _approval_url(plan.id),
            "preview": plan.preview,
            "notice": "计划尚未执行。请让用户打开 approval_url，在 TrailSnap 中查看并明确确认。",
        }


def _parse_uuid(value: str, label: str) -> UUID:
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ToolError(f"{label}格式无效") from exc


def _parse_photo_uuids(photo_ids: list[str], *, allow_empty: bool = False) -> list[UUID]:
    parsed = list(dict.fromkeys(_parse_uuid(item, "photo_id") for item in (photo_ids or [])))
    if not parsed and not allow_empty:
        raise ToolError("至少需要提供 1 张照片 ID")
    if len(parsed) > 500:
        raise ToolError("单次最多操作 500 张照片")
    return parsed


@mcp.tool(structured_output=True, annotations=WRITE_ANNOTATIONS)
def create_album(
    name: str,
    description: Optional[str] = None,
    photo_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    """直接创建普通相册并可选加入照片（需要 albums:write 权限）。"""
    user_id = _principal("albums:write")
    clean_name = str(name or "").strip()
    if not clean_name or len(clean_name) > 100:
        raise ToolError("相册名称不能为空且不能超过 100 个字符")
    parsed_photo_ids = _parse_photo_uuids(photo_ids or [], allow_empty=True)

    with SessionLocal() as db:
        try:
            album = crud_album.create_album(
                db=db,
                album=AlbumCreate(
                    name=clean_name,
                    description=description,
                    type="user",
                    photo_ids=parsed_photo_ids,
                ),
                user_id=user_id,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return {
            "album_id": str(album.id),
            "name": album.name,
            "description": album.description,
            "photo_count": int(album.num_photos or 0),
            "cover_photo_id": str(album.cover_id) if album.cover_id else None,
            "created_at": album.create_time.isoformat() if album.create_time else None,
        }


@mcp.tool(structured_output=True, annotations=WRITE_ANNOTATIONS)
def add_photos_to_album(
    album_id: str,
    photo_ids: list[str],
) -> dict[str, Any]:
    """向当前用户拥有的普通相册添加照片（需要 albums:write 权限）。"""
    user_id = _principal("albums:write")
    parsed_album_id = _parse_uuid(album_id, "album_id")
    parsed_photo_ids = _parse_photo_uuids(photo_ids, allow_empty=False)

    with SessionLocal() as db:
        album = (
            db.query(Album)
            .filter(
                Album.id == parsed_album_id,
                Album.owner_id == user_id,
                Album.vault_id.is_(None),
            )
            .first()
        )
        if not album:
            raise ToolError("目标相册不存在或无权修改")
        if album.type != "user":
            raise ToolError("仅支持向普通相册添加照片")

        owned_count = (
            db.query(Photo.id)
            .filter(
                Photo.id.in_(parsed_photo_ids),
                Photo.owner_id == user_id,
                Photo.is_deleted.is_(False),
            )
            .count()
        )
        if owned_count != len(parsed_photo_ids):
            raise ToolError("部分照片不存在或不属于当前用户")

        added_count = crud_album.batch_update_album_association(
            db, parsed_photo_ids, parsed_album_id, "add_to_album", user_id=user_id
        )
        db.refresh(album)
        return {
            "album_id": str(album.id),
            "added_count": added_count,
            "photo_count": int(album.num_photos or 0),
        }


mcp_http_app = mcp.streamable_http_app(
    streamable_http_path="/",
    json_response=True,
    stateless_http=True,
    transport_security=_transport_security(),
)
