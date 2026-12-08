from typing import List
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field

AGENT_TOKEN_DEFAULT_SCOPES = ("photos:read", "albums:read", "people:read")
AGENT_TOKEN_READ_SCOPES = ("photos:read", "albums:read", "people:read", "tasks:read")
AGENT_TOKEN_PROPOSAL_SCOPES = ("albums:propose",)
AGENT_TOKEN_WRITE_SCOPES = (
    "photos:upload",
    "photos:write",
    "albums:write",
    "people:write",
    "stories:write",
    "tasks:write",
)
AGENT_TOKEN_HIGH_RISK_SCOPES = ("photos:delete", "toolbox:execute")
AGENT_TOKEN_SUPPORTED_SCOPES = (
    AGENT_TOKEN_READ_SCOPES
    + AGENT_TOKEN_PROPOSAL_SCOPES
    + AGENT_TOKEN_WRITE_SCOPES
    + AGENT_TOKEN_HIGH_RISK_SCOPES
)


class AgentTokenBase(BaseModel):
    name: str = Field(..., description="令牌名称")


class AgentTokenCreateAPI(AgentTokenBase):
    expires_at: datetime = Field(..., description="过期时间")
    password: str = Field(..., description="用户密码，用于验证")
    scopes: List[str] = Field(
        default_factory=lambda: list(AGENT_TOKEN_DEFAULT_SCOPES),
        description="令牌权限，支持细粒度只读、提案、写入及高危操作权限",
    )


class AgentTokenResponse(AgentTokenBase):
    id: UUID
    user_id: UUID
    token: str
    created_at: datetime
    expires_at: datetime
    scopes: List[str]
    is_deleted: bool

    class Config:
        from_attributes = True
