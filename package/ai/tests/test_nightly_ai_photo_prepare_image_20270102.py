"""照片推理路由的图像预处理契约：尺寸上限、EXIF 方向与缩略图输出。"""

import base64
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from app.routers import photo as ai_photo

pytestmark = [pytest.mark.smoke]


def _png_b64(width: int = 1000, height: int = 600) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (12, 34, 56)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _jpeg_with_orientation(width: int, height: int, orientation: int) -> str:
    image = Image.new("RGB", (width, height), (200, 100, 50))
    exif = image.getexif()
    exif[0x0112] = orientation  # Orientation
    buf = io.BytesIO()
    image.save(buf, "JPEG", exif=exif)
    return base64.b64encode(buf.getvalue()).decode("ascii")


class _OversizedSource:
    """A decoded source whose pixel count exceeds the 4096**2 guard."""

    width = 4097
    height = 4097

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


@pytest.fixture
def photo_client():
    app = FastAPI()
    app.include_router(ai_photo.router)
    return TestClient(app)


def test_prepare_image_rejects_oversized_pixel_count(monkeypatch):
    monkeypatch.setattr(ai_photo.Image, "open", lambda *args, **kwargs: _OversizedSource())
    with pytest.raises(ValueError, match="Image too large"):
        ai_photo.prepare_image(_png_b64(8, 8))


def test_prepare_image_returns_rgb_thumbnail_data_url():
    image, data_url = ai_photo.prepare_image(_png_b64(1000, 600))
    assert image.mode == "RGB"
    assert max(image.size) <= 448
    assert image.size == (448, 269)
    assert data_url.startswith("data:image/png;base64,")
    payload = base64.b64decode(data_url.split(",", 1)[1])
    with Image.open(io.BytesIO(payload)) as decoded:
        assert decoded.format == "PNG"
        assert decoded.size == image.size


def test_prepare_image_applies_exif_orientation():
    _image, data_url = ai_photo.prepare_image(_jpeg_with_orientation(20, 10, 6))
    payload = base64.b64decode(data_url.split(",", 1)[1])
    with Image.open(io.BytesIO(payload)) as decoded:
        assert decoded.size == (10, 20)


def test_analyze_returns_422_when_image_is_too_large(photo_client, monkeypatch):
    monkeypatch.setattr(ai_photo.Image, "open", lambda *args, **kwargs: _OversizedSource())
    response = photo_client.post("/analyze", json={"image": _png_b64(8, 8)})
    assert response.status_code == 422
    assert response.json()["detail"] == "无法解码照片"


def test_photo_request_rejects_payload_beyond_length_limit():
    with pytest.raises(ValidationError):
        ai_photo.PhotoRequest.model_validate({"image": "x" * 8_000_001})
    assert ai_photo.PhotoRequest.model_validate({"image": "x" * 8_000_000}).image

