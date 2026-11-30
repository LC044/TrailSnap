from fastapi import APIRouter
from app.config import settings
from app.desktop_response import BaseResponse, success
from app.services.desktop_device import recorded_sessions
from app.services.llm_manager import llm_manager
from app.services.onnx_providers import get_onnx_providers

router = APIRouter()

@router.get("/health-check")
async def health_check():
    return {"status": "ok", "service": settings.APP_NAME}

@router.get("/version")
async def version():
    return {"version": settings.APP_VERSION}


@router.get("/runtime", response_model=BaseResponse[dict])
def inference_runtime():
    providers, options = get_onnx_providers()
    return success({
        "onnx_provider": providers[0],
        "onnx_device": options[0].get("device_type"),
        "sessions": {name: session["providers"] for name, session in recorded_sessions().items()},
        "llm": llm_manager.backend_status(),
    })
