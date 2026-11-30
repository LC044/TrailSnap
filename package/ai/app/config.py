import os
from typing import Literal
from pydantic_settings import BaseSettings


def _default_inference_threads() -> int:
    cpu_count = max(1, os.cpu_count() or 1)
    reserved = max(1, int(os.getenv("AI_RESERVED_CPU_CORES", "1")))
    return max(1, min(8, (cpu_count - reserved) // 2))

class Settings(BaseSettings):
    APP_NAME: str = "TrailSnap AI Service"
    APP_VERSION: str = "1.0.0"
    API_PREFIX: str = ""
    PORT: int = 8001

    # AI Models Configuration
    MODEL_PATH: str = os.getenv("MODEL_PATH", os.path.expanduser("data/models"))
    LLM_MODEL_PATH: str = os.getenv("LLM_MODEL_PATH", "")
    LLM_BACKEND: Literal["default", "cpu", "cuda", "vulkan"] = {
        "0": "cpu", "1": "vulkan",
    }.get(os.getenv("WITH_LLAMA_VULKAN", ""), "default")
    LLAMA_VULKAN_SERVER_PATH: str = "/usr/local/llama-vulkan/llama-server"
    LLM_SERVER_PORT: int = os.getenv("LLM_SERVER_PORT", 8002)
    LLM_IDLE_TIMEOUT: int = os.getenv("LLM_IDLE_TIMEOUT", 300) # 5 minutes idle timeout for LLM subprocess
    # Memory Management
    IDLE_TIMEOUT: int = 600  # Default 1 hour in seconds
    CHECK_INTERVAL: int = 60  # Check every minute
    AI_ADMISSION_QUEUE: int = int(os.getenv("AI_ADMISSION_QUEUE", "2"))
    AI_ADMISSION_WAIT_SECONDS: float = float(os.getenv("AI_ADMISSION_WAIT_SECONDS", "10"))
    AI_SINGLE_MODEL_FAMILY: bool = os.getenv("AI_SINGLE_MODEL_FAMILY", "true").lower() in {"1", "true", "yes", "on"}
    AI_LOG_INFERENCE_TIMINGS: bool = False
    AI_OCR_CONCURRENCY: int = int(os.getenv("AI_OCR_CONCURRENCY", "2" if (os.cpu_count() or 1) >= 8 else "1"))
    AI_CLASSIFICATION_CONCURRENCY: int = int(os.getenv("AI_CLASSIFICATION_CONCURRENCY", "2" if (os.cpu_count() or 1) >= 8 else "1"))
    AI_FACE_CONCURRENCY: int = int(os.getenv("AI_FACE_CONCURRENCY", "2" if (os.cpu_count() or 1) >= 8 else "1"))
    AI_EMBEDDING_CONCURRENCY: int = int(os.getenv("AI_EMBEDDING_CONCURRENCY", "2" if (os.cpu_count() or 1) >= 8 else "1"))
    AI_TICKETS_CONCURRENCY: int = int(os.getenv("AI_TICKETS_CONCURRENCY", "1"))
    # One native inference call must not consume every CPU core. The same
    # budget is applied to OpenMP/BLAS/ONNX Runtime/OpenVINO.
    AI_RESERVED_CPU_CORES: int = int(os.getenv("AI_RESERVED_CPU_CORES", "1"))
    AI_INFERENCE_THREADS: int = int(
        os.getenv("AI_INFERENCE_THREADS", str(_default_inference_threads()))
    )
    AI_LOW_PROCESS_PRIORITY: bool = os.getenv(
        "AI_LOW_PROCESS_PRIORITY", "true"
    ).lower() in {"1", "true", "yes", "on"}

    class Config:
        env_file = ".env"

settings = Settings()
