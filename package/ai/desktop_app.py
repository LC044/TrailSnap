"""Desktop AI application exposing the complete AI service API."""

import asyncio
import os
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from app.desktop_response import BaseResponse, success
from app.core.runtime_limits import configure_inference_runtime
from app.core.model_phase import ModelPhaseMiddleware

# Match service startup: configure native libraries before router imports.
configure_inference_runtime()
from app.core.logger import setup_logging
from app.routers import (
    ai_config,
    embedding,
    photo,
    emotion,
    face,
    image_classification,
    llm,
    object_detection,
    ocr,
    tickets,
)
from app.services.llm_manager import llm_manager, photo_manager
from app.services.unified_model_manager import ai_model_manager


@asynccontextmanager
async def lifespan(_: FastAPI):
    listener = setup_logging("desktop-ai")
    from app.services.desktop_device import desktop_device
    await asyncio.to_thread(desktop_device)
    if os.environ.get("TS_AI_SKIP_AUTO_DOWNLOAD") != "1":
        ai_model_manager.start_selected_downloads()
    photo_idle_task = asyncio.create_task(photo_manager.idle_checker())
    llm_idle_task = asyncio.create_task(llm_manager.idle_checker())
    try:
        yield
    finally:
        photo_idle_task.cancel()
        await asyncio.gather(photo_idle_task, return_exceptions=True)
        await photo_manager.stop()
        llm_idle_task.cancel()
        try:
            await llm_idle_task
        except asyncio.CancelledError:
            pass
        await llm_manager.stop()
        listener.stop()


app = FastAPI(
    title="TrailSnap Desktop AI Extension",
    version="0.23.1",
    description="Local runtime providing the complete TrailSnap AI service.",
    lifespan=lifespan,
)
app.add_middleware(ModelPhaseMiddleware)


@app.middleware('http')
async def log_request_timing(request, call_next):
    started = time.perf_counter()
    try:
        return await call_next(request)
    finally:
        logging.info('Desktop AI request timing: path=%s total_ms=%.1f',
                     request.url.path, (time.perf_counter() - started) * 1000)

app.include_router(face.router, prefix="/face", tags=["Face Recognition"])
app.include_router(ocr.router, prefix="/ocr", tags=["OCR"])
app.include_router(object_detection.router, prefix="/object-detection", tags=["Object Detection"])
app.include_router(tickets.router, prefix="/tickets", tags=["Ticket Recognition"])
app.include_router(image_classification.router, prefix="/classification", tags=["Image Classification"])
app.include_router(photo.router, prefix="/photo", tags=["Photo"])
app.include_router(embedding.router, prefix="/embedding", tags=["Embedding"])
app.include_router(llm.router, prefix="/v1", tags=["OpenAI LLM"])
app.include_router(ai_config.router, prefix="/ai", tags=["AI Configuration"])
app.include_router(emotion.router, prefix="/emotion", tags=["Emotion Color"])


@app.get("/health-check", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "service": "TrailSnap Desktop AI Extension",
        "capabilities": [
            "face",
            "ocr",
            "object_detection",
            "tickets",
            "classification",
            "embedding",
            "photo",
            "llm",
            "emotion",
        ],
    }


@app.get("/runtime-device", tags=["System"], response_model=BaseResponse[dict])
def runtime_device():
    from app.services.desktop_device import runtime_status
    return success(runtime_status())


@app.get("/version", tags=["System"])
def version():
    return {"version": settings.APP_VERSION}
