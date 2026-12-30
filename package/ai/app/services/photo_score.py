"""PhotoScore runs only on the existing Chinese CLIP embeddings."""
import numpy as np
import onnxruntime as ort
from pydantic import BaseModel, ConfigDict, Field

from app.services.model_manager import model_manager
from app.services.unified_model_manager import ai_model_manager as catalog

ENCODER = "chinese-clip-ViT-B-16"


class Score(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    quality_score: float = Field(ge=0, le=100)
    memory_score: float = Field(ge=0, le=100)
    pass_prob: float = Field(ge=0, le=1)
    reject_prob: float = Field(ge=0, le=1)
    rank_score: float
    model_version: str


def load_heads():
    folder = catalog.get_model_dir("photo_score", task=True)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    return [ort.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"])
            for name in ("picker.onnx", "memory.onnx")]


model_manager.register_model("photo_score", load_heads)


def score_vectors(model, vectors):
    if model != ENCODER:
        raise ValueError("PhotoScore 仅支持 Chinese-CLIP ViT-B/16")
    result = [None] * len(vectors)
    indices = []
    for i, vector in enumerate(vectors):
        if len(vector) == 512 and np.isclose(np.linalg.norm(vector), 1, atol=1e-4):
            indices.append(i)
    if not indices:
        return result
    spec = catalog.require_ready("photo_score")
    picker, memory = model_manager.get_model("photo_score")
    inputs = {"embedding": np.asarray([vectors[i] for i in indices], dtype=np.float32)}
    ranks = picker.run(["scores"], inputs)[0]
    memories = memory.run(["scores"], inputs)[0]
    for i, row, legacy in zip(indices, ranks, memories, strict=True):
        result[i] = Score(quality_score=row[0], pass_prob=row[1], reject_prob=row[2],
                          rank_score=row[3], memory_score=legacy[1], model_version=spec["revision"])
    return result
