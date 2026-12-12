import json
import logging
import traceback
import aiohttp
import requests
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, Form, BackgroundTasks

from app.core.config_manager import config_manager
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


def _extract_ai_error_detail(body: str) -> str:
    text = (body or "").strip()
    if not text:
        return ""
    try:
        payload = json.loads(text)
    except (ValueError, TypeError):
        return text
    if isinstance(payload, dict):
        for key in ("detail", "msg", "message", "error"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return text


def _build_ai_service_error(status_code: int, body: str) -> HTTPException:
    reason = _extract_ai_error_detail(body)
    detail = f"AI Service error: {status_code}: {reason}" if reason else f"AI Service error: {status_code}"
    return HTTPException(status_code=500, detail=detail)


async def async_get_embedding(text: str, user_id: int, db: SessionLocal) -> list[float]:
    """
    Get the embedding of a text.
    """
    try:
        timeout = aiohttp.ClientTimeout(total=30, connect=5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            base_url = config_manager.get_user_config(user_id, db).ai.ai_api_url.rstrip("/")
            url = f"{base_url}/embedding/text"
            payload = {'texts': [text], 'cache': True}
            async with session.post(url, json=payload) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data[0]
                body = await resp.text()
                logger.warning("AI embedding service returned %s: %s", resp.status, body)
                raise _build_ai_service_error(resp.status, body)
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Failed to connect to AI embedding service: %s\n%s", e, traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Failed to connect to AI service: {e}") from e


def get_embedding(text: str, user_id: int, db: SessionLocal) -> list[float]:
    """
    Get the embedding of a text.
    """
    try:
        base_url = config_manager.get_user_config(user_id, db).ai.ai_api_url.rstrip("/")
        url = f"{base_url}/embedding/text"
        payload = {'texts': [text], 'cache': True}
        # 连接 5s、读取 30s 超时，避免 AI 服务假死时请求无限挂起导致对话卡死
        response = requests.post(url, json=payload, timeout=(5, 30))
        if response.status_code == 200:
            data = response.json()
            return data[0]
        body = getattr(response, "text", "")
        logger.warning("AI embedding service returned %s: %s", response.status_code, body)
        raise _build_ai_service_error(response.status_code, body)
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Failed to connect to AI embedding service: %s\n%s", e, traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Failed to connect to AI service: {e}") from e