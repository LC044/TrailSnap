import traceback
import logging
import io
import base64
import asyncio
import threading
from collections import OrderedDict
from typing import List
from PIL import Image

from app.core.inference_timing import InferenceTiming
from app.services.model_manager import model_manager
from app.services.unified_model_manager import ai_model_manager
from app.services.onnx_providers import create_inference_session, create_session_options, desktop_npu_device, get_onnx_providers

class ONNXCLIPTextWrapper:
    _fixed_input_shape = False

    def __init__(self, model_dir):
        from modelscope import AutoTokenizer
        import json
        import os

        self.model_dir = model_dir
        logging.info(f"Loading ONNX Text model from {model_dir}")

        self.tokenizer = AutoTokenizer.from_pretrained(model_dir)

        text_model_path = os.path.join(model_dir, "textual.onnx")
        config_path = os.path.join(model_dir, "embedding_config.json")
        self.max_length = 128
        if os.path.isfile(config_path):
            with open(config_path, encoding="utf-8") as stream:
                self.max_length = int(json.load(stream)["max_length"])
            providers, provider_options = get_onnx_providers()
            self._fixed_input_shape = (
                providers[0] == "OpenVINOExecutionProvider"
                and provider_options[0]["device_type"].split(".", 1)[0] == "NPU"
            )
        if desktop_npu_device():
            self._fixed_input_shape = True
            self.text_session = create_inference_session(text_model_path, fixed_dimensions={1: self.max_length})
            sequence = self.text_session.get_inputs()[0].shape[1]
            if isinstance(sequence, int):
                self.max_length = sequence
        elif self._fixed_input_shape:
            # Chinese-CLIP exports symbolic batch and sequence dimensions.
            # Pin both for the NPU so the first run of each new shape cannot
            # trigger a slow OpenVINO compilation during a classification job.
            sess_options = create_session_options()
            sess_options.add_free_dimension_override_by_name("batch", 1)
            sess_options.add_free_dimension_override_by_name("sequence", self.max_length)
            self.text_session = create_inference_session(text_model_path, sess_options)
        else:
            self.text_session = create_inference_session(text_model_path)
        # Preset texts are reused, but only within this loaded model instance.
        self._text_cache = OrderedDict()
        self._text_cache_lock = threading.Lock()

    def encode_text(self, texts: List[str]):
        import numpy as np
        padding = "max_length" if self._fixed_input_shape else True
        inputs = self.tokenizer(text=texts, return_tensors="np", padding=padding, truncation=True, max_length=self.max_length)
        
        values = [inputs["input_ids"], inputs["attention_mask"],
                  inputs.get("token_type_ids", np.zeros_like(inputs["input_ids"]))]
        ort_inputs = {node.name: values[i].astype(np.int64)
                      for i, node in enumerate(self.text_session.get_inputs())}
        if self._fixed_input_shape:
            embeddings = np.concatenate([
                self.text_session.run(
                    None, {name: value[index:index + 1] for name, value in ort_inputs.items()}
                )[0]
                for index in range(len(texts))
            ])
        else:
            embeddings = self.text_session.run(None, ort_inputs)[0]
        # Normalize
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        normalized = embeddings / np.maximum(norms, 1e-12)
        return normalized

    def encode_text_cached(self, texts: List[str]):
        import numpy as np
        with self._text_cache_lock:
            missing = list(dict.fromkeys(text for text in texts if text not in self._text_cache))
            fresh = dict(zip(missing, self.encode_text(missing))) if missing else {}
            result = np.stack([self._text_cache.get(text, fresh.get(text)) for text in texts])
            for text, vector in zip(texts, result):
                self._text_cache[text] = vector.copy()
                self._text_cache.move_to_end(text)
            while len(self._text_cache) > 64:
                self._text_cache.popitem(last=False)
            return result

class ONNXCLIPImageWrapper:
    def __init__(self, model_dir):
        from modelscope import AutoImageProcessor
        import os

        self.model_dir = model_dir
        logging.info(f"Loading ONNX Image model from {model_dir}")

        self.processor = AutoImageProcessor.from_pretrained(model_dir)

        vision_model_path = os.path.join(model_dir, "visual.onnx")
        self.vision_session = create_inference_session(vision_model_path)

    def encode_image(self, images: List[Image.Image], *, timing=None):
        import numpy as np
        timing = timing or InferenceTiming()
        with timing.stage("preprocess"):
            inputs = self.processor(images=images, return_tensors="np")
            ort_inputs = {self.vision_session.get_inputs()[0].name: inputs["pixel_values"]}
        with timing.stage("inference"):
            embeddings = self.vision_session.run(None, ort_inputs)[0]
        with timing.stage("postprocess"):
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            return embeddings / np.maximum(norms, 1e-12)

class EmbeddingService:
    def __init__(self):
        self._register_models()

    def _get_model_info(self):
        base = ai_model_manager.get_model_dir("embedding", task=True)
        return {
            "text_path": str(base / "text"),
            "image_path": str(base / "image"),
        }

    def _load_text_model(self):
        model_id = ai_model_manager.get_selected_id("embedding")
        info = self._get_model_info()
        wrapper = ONNXCLIPTextWrapper(info["text_path"])
        wrapper.model_id = model_id
        return wrapper

    def _load_image_model(self):
        info = self._get_model_info()
        return ONNXCLIPImageWrapper(info["image_path"])

    def _release_model(self, wrapper):
        """Release resources associated with the model"""
        model_name = getattr(wrapper, 'model_dir', 'unknown')
        logging.info(f"Releasing resources for {model_name}")
        if hasattr(wrapper, 'text_session'):
            del wrapper.text_session
        if hasattr(wrapper, 'vision_session'):
            del wrapper.vision_session
        if hasattr(wrapper, 'tokenizer'):
            del wrapper.tokenizer
        if hasattr(wrapper, 'processor'):
            del wrapper.processor
        import gc
        gc.collect()

    def _register_models(self):
        model_manager.register_model("clip_text", self._load_text_model, self._release_model)
        model_manager.register_model("clip_image", self._load_image_model, self._release_model)

    async def embed_texts(self, texts: List[str], use_cache: bool = False, reject_truncation: bool = False) -> List[List[float]]:
        if not ai_model_manager.is_ready("clip_text"):
            raise Exception("Models are not ready yet. Please try again later.")
        wrapper = model_manager.get_model("clip_text")
        try:
            if reject_truncation:
                tokens = await asyncio.to_thread(wrapper.tokenizer, text=texts, truncation=False, padding=False)
                if any(len(ids) > wrapper.max_length for ids in tokens['input_ids']):
                    raise ValueError(f'分类描述超过模型的 {wrapper.max_length} token 限制，请缩短描述')
            loaded_id = getattr(wrapper, 'model_id', None)
            if isinstance(loaded_id, str) and loaded_id != ai_model_manager.get_selected_id("embedding"):
                raise RuntimeError('Embedding model not ready after switch; please retry')
            # Encode texts
            encode = wrapper.encode_text_cached if use_cache else wrapper.encode_text
            text_embs = await asyncio.to_thread(encode, texts)
            if isinstance(loaded_id, str) and loaded_id != ai_model_manager.get_selected_id("embedding"):
                raise RuntimeError('Embedding model changed during encoding; please retry')
            return text_embs.tolist()
        except Exception as e:
            logging.error(f"Error in text embedding: {e}\n{traceback.format_exc()}")
            raise e

    async def embed_images(self, images_base64: List[str]) -> List[List[float]]:
        if not ai_model_manager.is_ready("clip_image"):
            raise Exception("Models are not ready yet. Please try again later.")
        timing = InferenceTiming()
        with timing.stage("model_load"):
            wrapper = model_manager.get_model("clip_image")
        try:
            images = []
            positions = []
            first_decode_error = None
            for index, b64 in enumerate(images_base64):
                try:
                    with timing.stage("decode"):
                        image_data = base64.b64decode(b64.split(',', 1)[-1])
                        image = Image.open(io.BytesIO(image_data)).convert("RGB")
                except (ValueError, OSError,
                        Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                    logging.warning("Cannot decode image embedding input %d: %s", index, exc)
                    if first_decode_error is None:
                        first_decode_error = exc
                    continue
                images.append(image)
                positions.append(index)

            if first_decode_error is not None and not images:
                raise first_decode_error

            timing_kwargs = {"timing": timing} if isinstance(wrapper, ONNXCLIPImageWrapper) else {}
            image_embs = await asyncio.to_thread(wrapper.encode_image, images, **timing_kwargs)
            with timing.stage("postprocess"):
                embeddings = [[] for _ in images_base64]
                for index, embedding in zip(positions, image_embs.tolist(), strict=True):
                    embeddings[index] = embedding
            return embeddings
        except Exception as e:
            logging.error(f"Error in image embedding: {e}\n{traceback.format_exc()}")
            raise e
        finally:
            timing.log("image_embedding", len(images_base64), decoded=len(images))

embedding_service = EmbeddingService()
