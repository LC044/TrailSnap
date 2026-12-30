import asyncio
import logging
from app.desktop_response import BaseResponse, success
from app.services.photo_score import score_vectors, Score, ENCODER
from app.services.unified_model_manager import verified
import traceback

from fastapi import APIRouter, HTTPException, Response
from app.services.embedding_service import embedding_service
from app.services.unified_model_manager import ai_model_manager
from app.core.admission import embedding_admission
from pydantic import BaseModel
from typing import List

router = APIRouter()

class TextEmbeddingRequest(BaseModel):
    texts: List[str]
    cache: bool = False
    model: str | None = None

class ImageEmbeddingRequest(BaseModel):
    images: List[str]
    include_scores: bool = False
    model: str | None = None

@router.post("/text", response_model=List[List[float]])
async def embed_texts(request: TextEmbeddingRequest, response: Response = None):
    """
    Generate embeddings for multiple texts using the loaded CLIP model.
    """
    if not request.texts:
        raise HTTPException(status_code=400, detail="No texts provided")
    await embedding_admission.acquire()
    try:
        selected = ai_model_manager.get_selected_spec('embedding')['runtimeName']
        if request.model and request.model != selected:
            raise HTTPException(status_code=409, detail='等待 AI 模型：文本模型与目标不一致')
        if request.model:
            embeddings = await embedding_service.embed_texts(request.texts, use_cache=request.cache, reject_truncation=True)
        elif request.cache:
            embeddings = await embedding_service.embed_texts(request.texts, use_cache=True)
        else:
            embeddings = await embedding_service.embed_texts(request.texts)
        if selected != ai_model_manager.get_selected_spec('embedding')['runtimeName']:
            raise HTTPException(status_code=409, detail='编码期间模型已切换，请重试')
        if response is not None:
            response.headers['X-Embedding-Model'] = selected
        return embeddings
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as e:
        logging.error(f"Error in text embedding API: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        embedding_admission.release()

class ScoredBatch(BaseModel):
    embeddings: list[list[float]]
    scores: list[Score | None]


class ScoreRequest(BaseModel):
    model: str
    vectors: list[list[float]]


@router.post("/score")
async def score_embeddings(request: ScoreRequest) -> BaseResponse[list[Score | None]]:
    if request.model != ENCODER or not 1 <= len(request.vectors) <= 256:
        raise HTTPException(422, "评分需要 1 到 256 个中文 CLIP 向量")
    try:
        return success(await asyncio.to_thread(score_vectors, request.model, request.vectors))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/image", response_model=List[List[float]] | BaseResponse[ScoredBatch])
async def embed_images(request: ImageEmbeddingRequest, response: Response = None):
    """
    Generate embeddings for multiple images using the loaded CLIP model.
    Input images should be base64 encoded strings.
    A partially decoded batch returns an empty vector at each failed input position.
    """
    if not request.images:
        raise HTTPException(status_code=400, detail="No images provided")
    await embedding_admission.acquire()
    try:
        selected = ai_model_manager.get_selected_spec("embedding")["runtimeName"]
        if request.model and request.model != selected:
            raise HTTPException(status_code=409, detail=f"等待 AI 模型：需要 {request.model}，当前为 {selected}")
        embeddings = await embedding_service.embed_images(request.images)
        if selected != ai_model_manager.get_selected_spec("embedding")["runtimeName"]:
            raise HTTPException(status_code=409, detail="等待 AI 模型：编码期间模型已切换，请重试")
        if response is not None:
            response.headers["X-Embedding-Model"] = selected
        if request.include_scores:
            scores = [None] * len(embeddings)
            if selected == ENCODER:
                try:
                    def score_from_vectors():
                        spec = ai_model_manager.get_selected_spec("embedding")
                        digest = (spec.get("sha256") or {}).get("image/visual.onnx")
                        visual = ai_model_manager.get_model_dir("embedding", task=True) / "image/visual.onnx"
                        if not digest or not verified(visual, digest):
                            raise ValueError("中文 CLIP 权重不匹配")
                        return score_vectors(selected, embeddings)
                    scores = await asyncio.to_thread(score_from_vectors)
                except Exception:
                    logging.exception("PhotoScore failed, returning original embeddings")
            return success(ScoredBatch(embeddings=embeddings, scores=scores))
        return embeddings
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error in image embedding API: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        embedding_admission.release()
