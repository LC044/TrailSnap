import traceback
import logging
import io
import base64
import asyncio
import json
import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import List
import numpy as np
from PIL import Image

from app.services.model_manager import model_manager
from app.services.unified_model_manager import ai_model_manager
from app.services.onnx_providers import create_inference_session, create_session_options, desktop_npu_device, get_onnx_providers


class LocalCLIPTokenizer:
    """Thread-safe local tokenizer backed directly by HuggingFace ``tokenizers``.

    Loads ``tokenizer.json`` (or ``vocab.txt``) straight from disk without
    importing ``modelscope`` or ``transformers`` (avoiding swallowed import
    exceptions and ``transformers`` v5's 2,600-file runtime directory scan).
    """

    def __init__(
        self,
        tokenizer,
        *,
        pad_token: str = "[PAD]",
        pad_id: int = 0,
        padding_side: str = "right",
        model_max_length: int | None = None,
    ):
        self._tokenizer = tokenizer
        self.pad_token = pad_token
        self.pad_id = pad_id
        self.padding_side = padding_side
        self.model_max_length = model_max_length
        self._lock = threading.Lock()

    @classmethod
    def from_pretrained(cls, model_dir: str | os.PathLike) -> "LocalCLIPTokenizer":
        from tokenizers import BertWordPieceTokenizer, Tokenizer

        base = Path(model_dir)
        cfg_path = base / "tokenizer_config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}

        tokenizer_json = base / "tokenizer.json"
        vocab_txt = base / "vocab.txt"
        if tokenizer_json.is_file():
            raw = Tokenizer.from_file(str(tokenizer_json))
        elif vocab_txt.is_file():
            raw = BertWordPieceTokenizer.from_file(
                str(vocab_txt),
                lowercase=bool(cfg.get("do_lower_case", True)),
                handle_chinese_chars=bool(cfg.get("tokenize_chinese_chars", True)),
                strip_accents=cfg.get("strip_accents"),
            )._tokenizer
        else:
            raise FileNotFoundError(
                f"Tokenizer files not found in {base} (expected tokenizer.json or vocab.txt)"
            )

        pad_token = cfg.get("pad_token") or "[PAD]"
        if isinstance(pad_token, dict):
            pad_token = pad_token.get("content") or "[PAD]"
        pad_id = raw.token_to_id(pad_token)
        if pad_id is None:
            pad_id = 0
        padding_side = cfg.get("padding_side") or "right"
        raw_max = cfg.get("model_max_length")
        model_max_length = (
            int(raw_max) if isinstance(raw_max, int) and 0 < raw_max < 1_000_000 else None
        )
        return cls(
            raw,
            pad_token=pad_token,
            pad_id=int(pad_id),
            padding_side=padding_side,
            model_max_length=model_max_length,
        )

    def __call__(
        self,
        text: str | List[str],
        return_tensors: str | None = None,
        padding: bool | str = False,
        truncation: bool = False,
        max_length: int | None = None,
    ) -> dict:
        texts = [text] if isinstance(text, str) else list(text)
        with self._lock:
            self._tokenizer.no_padding()
            self._tokenizer.no_truncation()
            if truncation:
                limit = max_length if max_length is not None else self.model_max_length
                if limit is not None:
                    self._tokenizer.enable_truncation(max_length=int(limit))
            if padding == "max_length":
                limit = max_length if max_length is not None else self.model_max_length
                if limit is None:
                    raise ValueError("max_length is required when padding='max_length'")
                self._tokenizer.enable_padding(
                    direction=self.padding_side,
                    pad_id=self.pad_id,
                    pad_token=self.pad_token,
                    length=int(limit),
                )
            elif padding is True or padding == "longest":
                self._tokenizer.enable_padding(
                    direction=self.padding_side,
                    pad_id=self.pad_id,
                    pad_token=self.pad_token,
                )
            encodings = self._tokenizer.encode_batch(texts) if texts else []

        if return_tensors == "np":
            return {
                "input_ids": np.asarray([e.ids for e in encodings], dtype=np.int64),
                "attention_mask": np.asarray([e.attention_mask for e in encodings], dtype=np.int64),
                "token_type_ids": np.asarray([e.type_ids for e in encodings], dtype=np.int64),
            }
        return {
            "input_ids": [e.ids for e in encodings],
            "attention_mask": [e.attention_mask for e in encodings],
            "token_type_ids": [e.type_ids for e in encodings],
        }


class LocalCLIPImageProcessor:
    """Local CLIP / Chinese-CLIP image preprocessor backed by Pillow + NumPy."""

    _RESAMPLE_MAP = {
        0: Image.Resampling.NEAREST,
        1: Image.Resampling.LANCZOS,
        2: Image.Resampling.BILINEAR,
        3: Image.Resampling.BICUBIC,
        4: Image.Resampling.BOX,
        5: Image.Resampling.HAMMING,
    }

    def __init__(self, config: dict):
        self.do_convert_rgb = bool(config.get("do_convert_rgb", True))
        self.do_resize = bool(config.get("do_resize", True))
        self.size = config.get("size", 224)
        self.resample = self._RESAMPLE_MAP.get(int(config.get("resample", 3)), Image.Resampling.BICUBIC)
        self.do_center_crop = bool(config.get("do_center_crop", False))
        self.crop_size = config.get("crop_size", 224)
        self.do_rescale = bool(config.get("do_rescale", True))
        self.rescale_factor = np.float32(config.get("rescale_factor", 1.0 / 255.0))
        self.do_normalize = bool(config.get("do_normalize", True))
        mean = config.get("image_mean", [0.48145466, 0.4578275, 0.40821073])
        std = config.get("image_std", [0.26862954, 0.26130258, 0.27577711])
        self.image_mean = np.asarray(mean, dtype=np.float32).reshape(3, 1, 1)
        self.image_std = np.asarray(std, dtype=np.float32).reshape(3, 1, 1)

    @classmethod
    def from_pretrained(cls, model_dir: str | os.PathLike) -> "LocalCLIPImageProcessor":
        config_path = Path(model_dir) / "preprocessor_config.json"
        if not config_path.is_file():
            raise FileNotFoundError(f"Image processor config not found: {config_path}")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        return cls(config)

    def _preprocess_one(self, image: Image.Image) -> np.ndarray:
        if self.do_convert_rgb and image.mode != "RGB":
            image = image.convert("RGB")
        if self.do_resize:
            if isinstance(self.size, dict) and "height" in self.size and "width" in self.size:
                target = (int(self.size["width"]), int(self.size["height"]))
                if image.size != target:
                    image = image.resize(target, resample=self.resample)
            else:
                target_short = (
                    int(self.size["shortest_edge"]) if isinstance(self.size, dict) else int(self.size)
                )
                width, height = image.size
                short, long_side = (width, height) if width <= height else (height, width)
                if short != target_short:
                    new_long = int(target_short * long_side / short)
                    new_size = (target_short, new_long) if width <= height else (new_long, target_short)
                    image = image.resize(new_size, resample=self.resample)
        if self.do_center_crop:
            if isinstance(self.crop_size, dict):
                crop_w = int(self.crop_size["width"])
                crop_h = int(self.crop_size["height"])
            else:
                crop_w = crop_h = int(self.crop_size)
            width, height = image.size
            left = (width - crop_w) // 2
            top = (height - crop_h) // 2
            image = image.crop((left, top, left + crop_w, top + crop_h))

        arr = np.asarray(image, dtype=np.float32).transpose(2, 0, 1)
        if self.do_rescale:
            arr = arr * self.rescale_factor
        if self.do_normalize:
            arr = (arr - self.image_mean) / self.image_std
        return arr

    def __call__(
        self,
        images: Image.Image | List[Image.Image],
        return_tensors: str | None = "np",
    ) -> dict:
        batch = [images] if isinstance(images, Image.Image) else list(images)
        processed = [self._preprocess_one(img) for img in batch]
        if return_tensors == "np":
            pixel_values = (
                np.stack(processed, axis=0)
                if processed
                else np.empty((0, 3, 224, 224), dtype=np.float32)
            )
            return {"pixel_values": pixel_values}
        return {"pixel_values": processed}


def verify_embedding_preprocessors() -> None:
    """Exercise native tokenizer + image processor without downloaded model files."""
    from tokenizers import Tokenizer
    from tokenizers.models import WordPiece
    from tokenizers.pre_tokenizers import BertPreTokenizer
    from tokenizers.processors import TemplateProcessing

    raw = Tokenizer(
        WordPiece(
            {"[PAD]": 0, "[UNK]": 1, "[CLS]": 2, "[SEP]": 3, "clip": 4, "测": 5, "试": 6},
            unk_token="[UNK]",
        )
    )
    raw.pre_tokenizer = BertPreTokenizer()
    raw.post_processor = TemplateProcessing(
        single="[CLS] $A [SEP]",
        special_tokens=[("[CLS]", 2), ("[SEP]", 3)],
    )
    tok = LocalCLIPTokenizer(raw, pad_token="[PAD]", pad_id=0)
    encoded = tok(["测试", "clip"], return_tensors="np", padding="max_length", truncation=True, max_length=8)
    if encoded["input_ids"].shape != (2, 8):
        raise RuntimeError(f"Unexpected tokenizer output shape: {encoded['input_ids'].shape}")

    proc = LocalCLIPImageProcessor({"size": {"height": 224, "width": 224}})
    pixels = proc([Image.new("RGB", (16, 16), color=(64, 128, 192))], return_tensors="np")["pixel_values"]
    if pixels.shape != (1, 3, 224, 224) or not np.isfinite(pixels).all():
        raise RuntimeError(f"Unexpected image processor output shape: {pixels.shape}")


class ONNXCLIPTextWrapper:
    _fixed_input_shape = False

    def __init__(self, model_dir):
        self.model_dir = model_dir
        logging.info(f"Loading ONNX Text model from {model_dir}")

        self.tokenizer = LocalCLIPTokenizer.from_pretrained(model_dir)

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
        self.model_dir = model_dir
        logging.info(f"Loading ONNX Image model from {model_dir}")

        self.processor = LocalCLIPImageProcessor.from_pretrained(model_dir)

        vision_model_path = os.path.join(model_dir, "visual.onnx")
        self.vision_session = create_inference_session(vision_model_path)

    def encode_image(self, images: List[Image.Image]):
        inputs = self.processor(images=images, return_tensors="np")
        ort_inputs = {
            self.vision_session.get_inputs()[0].name: inputs["pixel_values"]
        }
        outputs = self.vision_session.run(None, ort_inputs)
        embeddings = outputs[0]
        # Normalize
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        normalized = embeddings / np.maximum(norms, 1e-12)
        return normalized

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
        wrapper = model_manager.get_model("clip_image")
        try:
            images = []
            positions = []
            first_decode_error = None
            for index, b64 in enumerate(images_base64):
                try:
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

            image_embs = await asyncio.to_thread(wrapper.encode_image, images)
            embeddings = [[] for _ in images_base64]
            for index, embedding in zip(positions, image_embs.tolist(), strict=True):
                embeddings[index] = embedding
            return embeddings
        except Exception as e:
            logging.error(f"Error in image embedding: {e}\n{traceback.format_exc()}")
            raise e

embedding_service = EmbeddingService()
