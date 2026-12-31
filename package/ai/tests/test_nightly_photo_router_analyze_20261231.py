"""Nightly coverage for the AI photo analysis router error contract."""

import base64
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.routers import photo as ai_photo
from app.services.llm_manager import LLMModelNotReadyError

pytestmark = [pytest.mark.smoke]


def _png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (16, 12), (10, 20, 30)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _fake_client(payload, calls):
    class _Client:
        def __init__(self, **kwargs):
            calls.append(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

        async def post(self, url, json=None):
            calls.append((url, json))
            return _FakeResponse(payload)

    return _Client


@pytest.fixture
def photo_client(monkeypatch):
    app = FastAPI()
    app.include_router(ai_photo.router)
    return TestClient(app)


def _ready(monkeypatch):
    async def _ensure_running():
        return None

    monkeypatch.setattr(ai_photo.photo_manager, "ensure_running", _ensure_running)


def test_analyze_rejects_undecodable_image(photo_client):
    response = photo_client.post("/analyze", json={"image": "not-base64!"})
    assert response.status_code == 422
    assert response.json()["detail"] == "无法解码照片"


def test_analyze_reports_model_not_ready(photo_client, monkeypatch):
    async def _boom():
        raise LLMModelNotReadyError("downloading")

    monkeypatch.setattr(ai_photo.photo_manager, "ensure_running", _boom)
    response = photo_client.post("/analyze", json={"image": _png_b64()})
    assert response.status_code == 503
    assert "model_status=downloading" in response.json()["detail"]


def test_analyze_wraps_malformed_model_output(photo_client, monkeypatch):
    _ready(monkeypatch)
    calls = []
    monkeypatch.setattr(
        ai_photo.httpx, "AsyncClient",
        _fake_client({"choices": [{"message": {"content": json.dumps({"description": "缺少旁白"})}}]}, calls),
    )
    response = photo_client.post("/analyze", json={"image": _png_b64()})
    assert response.status_code == 502
    assert response.json()["detail"] == "照片模型推理失败或返回格式异常"
    assert calls[1][0].startswith("http://127.0.0.1:")


def test_analyze_returns_caption_and_model_name(photo_client, monkeypatch):
    _ready(monkeypatch)
    calls = []
    payload = {"choices": [{"message": {"content": json.dumps(
        {"description": "桌面上的咖啡杯", "narrative": "清晨的咖啡还冒着热气"}, ensure_ascii=False)}}]}
    monkeypatch.setattr(ai_photo.httpx, "AsyncClient", _fake_client(payload, calls))
    monkeypatch.setattr(ai_photo.catalog, "get_spec", lambda model_id: {"name": "TrailSnap Vision 0.8B"})
    response = photo_client.post("/analyze", json={"image": _png_b64()})
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0 and body["msg"] == "success"
    assert body["data"]["description"] == "桌面上的咖啡杯"
    assert body["data"]["narrative"] == "清晨的咖啡还冒着热气"
    assert body["data"]["model"] == "TrailSnap Vision 0.8B"
    request_body = calls[1][1]
    assert request_body["temperature"] == 0
    assert request_body["messages"][0]["content"][1]["text"] == ai_photo.PROMPT
