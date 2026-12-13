from typing import Any, Optional
from pydantic import BaseModel

class Token(BaseModel):
    access_token: str
    token_type: str

class DesktopSessionToken(Token):
    user: Optional[Any] = None

class TokenPayload(BaseModel):
    sub: Optional[str] = None
