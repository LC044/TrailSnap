from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

import jwt
from passlib.context import CryptContext
from app.core.system_config import system_config

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        # Fetch latest config in case it changed
        expire = datetime.now(timezone.utc) + timedelta(minutes=system_config.config.security.access_token_expire_minutes)
    
    to_encode.update({"exp": expire, "jti": uuid4().hex})
    encoded_jwt = jwt.encode(to_encode, system_config.config.security.secret_key, algorithm=system_config.config.security.algorithm)
    return encoded_jwt
