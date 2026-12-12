"""Tests for the synchronous AI embedding client wrapper."""
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from app.utils import embedding

pytestmark = [pytest.mark.smoke, pytest.mark.module_search]

def _config():
    return SimpleNamespace(ai=SimpleNamespace(ai_api_url="http://ai.local"))

def test_get_embedding_returns_first_vector_and_sets_timeouts():
    response = SimpleNamespace(status_code=200, json=lambda: [[0.1, 0.2]], text="")
    with patch.object(embedding.config_manager, "get_user_config", return_value=_config()), patch.object(embedding.requests, "post", return_value=response) as post:
        result = embedding.get_embedding("trail", 7, object())
    assert result == [0.1, 0.2]
    post.assert_called_once_with("http://ai.local/embedding/text", json={"texts": ["trail"], "cache": True}, timeout=(5, 30))

def test_get_embedding_wraps_non_200_response(caplog):
    response = SimpleNamespace(
        status_code=503,
        json=lambda: [],
        text='{"detail": "Models are not ready yet"}',
    )
    with patch.object(embedding.config_manager, "get_user_config", return_value=_config()), patch.object(embedding.requests, "post", return_value=response):
        with caplog.at_level("WARNING"), pytest.raises(HTTPException) as exc_info:
            embedding.get_embedding("trail", 7, object())
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "AI Service error: 503: Models are not ready yet"
    assert "Failed to connect to AI service" not in exc_info.value.detail
    assert any("Models are not ready yet" in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
async def test_async_get_embedding_preserves_ai_error_detail_and_logs_cleanly(caplog):
    class _Resp:
        status = 500

        async def json(self):
            return {}

        async def text(self):
            return '{"detail": "Tokenizer files not found"}'

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class _Session:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def post(self, url, json=None):
            return _Resp()

    with patch.object(embedding.config_manager, "get_user_config", return_value=_config()), patch.object(embedding.aiohttp, "ClientSession", _Session):
        with caplog.at_level("WARNING"), pytest.raises(HTTPException) as exc_info:
            await embedding.async_get_embedding("trail", 7, object())
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "AI Service error: 500: Tokenizer files not found"
    assert "Failed to connect to AI service" not in exc_info.value.detail
    assert any("Tokenizer files not found" in record.getMessage() for record in caplog.records)

def test_get_embedding_wraps_connection_errors():
    with patch.object(embedding.config_manager, "get_user_config", return_value=_config()), patch.object(embedding.requests, "post", side_effect=OSError("offline")):
        with pytest.raises(HTTPException) as exc_info:
            embedding.get_embedding("trail", 7, object())
    assert "offline" in exc_info.value.detail
