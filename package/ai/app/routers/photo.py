"""TrailSnap's photo-only inference contract, independent of the chat model."""
import asyncio
import base64
import io
import time

import httpx
from fastapi import APIRouter, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.desktop_response import BaseResponse, success
from app.services.llm_manager import LLMModelNotReadyError, photo_manager
from app.services.unified_model_manager import ai_model_manager as catalog

router = APIRouter()
_lock = asyncio.Lock()
PROMPT = (
    "为这张相册照片只输出中文JSON。description 用约100字写清看得见的主体、动作和环境。"
    "不确定的颜色、文字、材质、位置和小物件就略过，不推测身份或地点。"
    "narrative 用10到28字像和朋友看照片一样说一句话，只从描述里选一个明确可见的事实。"
    "可以简单记录，不必搞笑或提问，不添加新物件、动作、心理或经历。"
)


class PhotoRequest(BaseModel):
    image: str = Field(min_length=1, max_length=8_000_000)


class Caption(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = Field(min_length=1)
    narrative: str = Field(min_length=1)


class Analysis(Caption):
    model: str


def prepare_image(encoded):
    with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as source:
        if source.width * source.height > 4096**2:
            raise ValueError("Image too large")
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((448, 448), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return image, "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


@router.post("/analyze")
async def analyze(request: PhotoRequest) -> BaseResponse[Analysis]:
    async with _lock:
        try:
            image, url = await asyncio.to_thread(prepare_image, request.image)
        except (ValueError, OSError, Image.DecompressionBombError):
            raise HTTPException(422, "无法解码照片") from None
        try:
            await photo_manager.ensure_running()
        except LLMModelNotReadyError as error:
            raise HTTPException(503, str(error)) from error
        body = {
            "model": "local", "temperature": 0, "seed": 42, "max_tokens": 180,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": url}},
                {"type": "text", "text": PROMPT},
            ]}],
        }
        try:
            async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
                response = await client.post(f"http://127.0.0.1:{photo_manager.port}/v1/chat/completions", json=body)
                response.raise_for_status()
            caption = Caption.model_validate_json(response.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, ValidationError) as exc:
            raise HTTPException(502, "照片模型推理失败或返回格式异常") from exc
        finally:
            photo_manager.last_access_time = time.time()
        return success(Analysis(**caption.model_dump(), model=catalog.get_spec(photo_manager.active_model_id)["name"]))
