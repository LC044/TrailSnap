import traceback
import logging
import os
import io
import base64
from typing import List, Dict, Optional
from PIL import Image

import json
import numpy as np

from app.services.model_manager import model_manager
from app.services.unified_model_manager import ai_model_manager
from app.services.onnx_providers import create_inference_session
from app.core.inference_timing import InferenceTiming

class ONNXModelWrapper:
    def __init__(self, model_path):
        import ast
        self.session = create_inference_session(model_path)
        meta = self.session.get_modelmeta()
        names_str = meta.custom_metadata_map.get('names', '{}')
        try:
            names_dict = ast.literal_eval(names_str)
            self.names = {int(k): v for k, v in names_dict.items()}
        except Exception:
            self.names = {}
        
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name
        self.model_name = os.path.basename(model_path)

        input_shape = self.session.get_inputs()[0].shape
        self.input_size = input_shape[2] if len(input_shape) == 4 else 224

        # 推断是否支持动态 batch：ONNX 中动态维是字符串（如 'batch_size'）/None，
        # 固定维是 int。若固定为 1 则只能逐张推理。
        batch_dim = input_shape[0] if len(input_shape) == 4 else None
        self._supports_batch = not (isinstance(batch_dim, int) and batch_dim == 1)
        self._max_batch = batch_dim if (isinstance(batch_dim, int) and batch_dim > 1) else 32

    def _preprocess(self, image: Image.Image):
        # Resize shorter side to input_size
        w, h = image.size
        if w < h:
            new_w = self.input_size
            new_h = int(self.input_size * h / w)
        else:
            new_h = self.input_size
            new_w = int(self.input_size * w / h)
        
        img = image.resize((new_w, new_h), Image.Resampling.BILINEAR)
        
        # Center crop
        left = (new_w - self.input_size) / 2
        top = (new_h - self.input_size) / 2
        right = (new_w + self.input_size) / 2
        bottom = (new_h + self.input_size) / 2
        img = img.crop((left, top, right, bottom))
        
        img_array = np.array(img).astype(np.float32) / 255.0
        if len(img_array.shape) == 2:
            img_array = np.stack([img_array]*3, axis=-1)
        elif img_array.shape[2] == 4:
            img_array = img_array[:, :, :3]
            
        img_array = img_array.transpose(2, 0, 1)
        return img_array

    def _prepare_cached(self, image, prepared):
        if prepared is None:
            return self._preprocess(image)
        key = (id(image), self.input_size)
        tensor = prepared.get(key)
        if tensor is None:
            tensor = self._preprocess(image)
            # Keep memory bounded on large requests, independently of model batch size.
            if len(prepared) < 32:
                prepared[key] = tensor
        return tensor

    def __call__(self, images, *, prepared=None, timing=None):
        if isinstance(images, Image.Image):
            images = [images]

        results = []
        if not images:
            return results

        timing = timing or InferenceTiming()
        chunk_size = 32
        if not self._supports_batch:
            chunk_size = 1
        elif isinstance(self._max_batch, int):
            chunk_size = min(32, self._max_batch)
        for start in range(0, len(images), chunk_size):
            chunk = images[start:start + chunk_size]
            with timing.stage("preprocess"):
                tensors = [self._prepare_cached(image, prepared) for image in chunk]
                batch_tensor = np.stack(tensors) if self._supports_batch else np.expand_dims(tensors[0], axis=0)
            with timing.stage("inference"):
                outputs = self.session.run([self.output_name], {self.input_name: batch_tensor})[0]
            results.extend(outputs[i] for i in range(len(chunk)))

        return results

class ImageClassificationService:
    _LABEL_TO_CHINESE: Dict[str, str] = {
        "animal": "动物",
        "dog": "狗",
        "cat": "猫",
        "bird": "鸟",
        "person": "人像",
        "children": "儿童",
        "people": "人像",
        "selfie": "自拍",
        "scenery": "风景",
        "architecture": "建筑",
        "sunset": "日出日落",
        "night": "夜景",
        "moon": "月亮",
        "document": "文档",
        "chat_message": "聊天消息",
        "id_card": "卡证",
        "train_ticket": "火车票",
        "train_ticket_screenshot": "火车票截图",
        "flight_ticket_screenshot": "机票截图",
        "movie_ticket": "电影票",
        "movie_ticket_screenshot": "电影票截图",
        "food": "美食",
        "car": "汽车",
        "plant": "植物",
        "electronics": "电子产品",
        "ski": "滑雪",
        "game": "游戏",
        "screenshot": "截图",
    }

    def __init__(self):
        self._category_model_map = {}
        self._register_models()
        self._register_available_category_models()
        self.version = 'v0.3.10.1'

    def _translate_label(self, label: str) -> str:
        return self._LABEL_TO_CHINESE.get(label, label)

    def _discover_category_models(self) -> Dict[str, str]:
        path = str(ai_model_manager.get_model_dir("classification", task=True))
        if not os.path.exists(path):
            return {}
        category_map = {}
        for f in os.listdir(path):
            if f.startswith("photo-cls-") and f.endswith(".onnx") and f != "photo-cls-general.onnx":
                category = f.replace("photo-cls-", "").replace(".onnx", "")
                category_map[category] = f
        return category_map

    def _register_available_category_models(self):
        discovered = self._discover_category_models()
        # Replace, rather than merge, so switching to a smaller pack cannot
        # leave stale category routes pointing at files from the old model.
        self._category_model_map = discovered
        for category, model_file in discovered.items():
            model_key = f"yolo_photo_cls_{category}"

            if model_key not in model_manager.models:
                model_manager.register_model(
                    model_key,
                    lambda c=category: self._load_category_model(c),
                    self._release_model,
                )

    def _load_general_model(self):
        ai_model_manager.require_ready("classification")
        path = str(ai_model_manager.get_model_dir("classification", task=True))
        model_path = os.path.join(path, "photo-cls-general.onnx")
        if not os.path.exists(model_path):
            pt_files = [f for f in os.listdir(path) if f.endswith('.onnx') and 'general' in f]
            if pt_files:
                model_path = os.path.join(path, pt_files[0])
            else:
                raise FileNotFoundError(f"No general model found in {path}")
        logging.info(f"Loading ONNX general model from {model_path}")
        return ONNXModelWrapper(model_path)

    def _load_category_model(self, category: str):
        model_file = self._category_model_map.get(category)
        if not model_file:
            return None
        path = str(ai_model_manager.get_model_dir("classification", task=True))
        model_path = os.path.join(path, model_file)
        if not os.path.exists(model_path):
            return None
        logging.info(f"Loading ONNX {category} model from {model_path}")
        return ONNXModelWrapper(model_path)

    def _release_model(self, wrapper):
        model_name = getattr(wrapper, 'model_name', 'unknown')
        logging.info(f"Releasing resources for {model_name}")

        if hasattr(wrapper, 'session'):
            del wrapper.session
        import gc
        gc.collect()

    def _register_models(self):
        model_manager.register_model("yolo_photo_cls_general", self._load_general_model, self._release_model)

    def _get_top_prediction(self, probs, model):
        if probs is not None and len(probs) > 0:
            cls_idx = np.argmax(probs)
            conf = probs[cls_idx]
            return model.names.get(cls_idx, str(cls_idx)), float(conf)
        return None, None

    def _normalize_label(self, label: Optional[str], confidence: float, min_conf = 0.5) -> str:
        if label is None or confidence < min_conf:
            return "others"
        return label

    @staticmethod
    def _predict(model, images, prepared, timing=None):
        if isinstance(model, ONNXModelWrapper):
            return model(images, prepared=prepared, timing=timing)
        return model(images)

    def _classify_single(self, image: Image.Image):
        prepared = {}
        general_model = model_manager.get_model("yolo_photo_cls_general")
        general_pred = self._predict(general_model, image, prepared)[0]
        big_category, confidence = self._get_top_prediction(general_pred, general_model)
        big_category = self._normalize_label(big_category, confidence)

        if big_category == "others":
            return {"label": "others", "confidence": confidence}

        small_model_key = f"yolo_photo_cls_{big_category}"
        if big_category in self._category_model_map:
            small_model = model_manager.get_model(small_model_key)
            small_pred = self._predict(small_model, image, prepared)[0]
            final_label, final_conf = self._get_top_prediction(small_pred, small_model)
            final_label = self._normalize_label(final_label, final_conf)
            return {"label": final_label, "confidence": final_conf}

        return {"label": big_category, "confidence": confidence}

    def classify_yolo(self, images_base64: List[str]) -> List[dict]:
        if not ai_model_manager.is_ready("yolo_photo_cls_general"):
            raise Exception("General model is not ready. 图片分类模型尚未安装，请前往设置中的 AI 模型管理下载。")
        self._register_available_category_models()

        results = []
        valid_images = []
        valid_indices = []
        timing = InferenceTiming()
        prepared = {}

        for idx, b64 in enumerate(images_base64):
            try:
                with timing.stage("decode"):
                    if ',' in b64:
                        b64 = b64.split(',')[1]
                    image_data = base64.b64decode(b64)
                    image = Image.open(io.BytesIO(image_data)).convert("RGB")
                valid_images.append(image)
                valid_indices.append(idx)
                results.append({"status": "success", "predictions": []})
            except Exception as e:
                logging.error(f"Image decode error: {e}")
                results.append({"status": "error", "error": str(e)})

        if not valid_images:
            timing.log("classification", len(images_base64), decoded=0)
            return results

        with timing.stage("model_load"):
            general_model = model_manager.get_model("yolo_photo_cls_general")
        preds_batch = self._predict(general_model, valid_images, prepared, timing)

        category_groups: Dict[str, List[int]] = {}
        final_results: Dict[int, dict] = {}

        with timing.stage("postprocess"):
            for res_idx, pred in enumerate(preds_batch):
                idx = valid_indices[res_idx]
                big_category, confidence = self._get_top_prediction(pred, general_model)
                normalized_label = self._normalize_label(big_category, confidence)

                if normalized_label == "others":
                    final_results[idx] = {"label": "others", "confidence": confidence}
                else:
                    category_groups.setdefault(normalized_label, []).append((idx, res_idx))

        for category, indices in category_groups.items():
            small_model_key = f"yolo_photo_cls_{category}"
            if category in self._category_model_map:
                with timing.stage("model_load"):
                    small_model = model_manager.get_model(small_model_key)
                group_images = [valid_images[i[1]] for i in indices]
                small_preds = self._predict(small_model, group_images, prepared, timing)

                with timing.stage("postprocess"):
                    for i, small_pred in enumerate(small_preds):
                        idx = indices[i][0]
                        final_label, final_conf = self._get_top_prediction(small_pred, small_model)
                        final_label = self._normalize_label(final_label, final_conf, min_conf=0.95)
                        final_results[idx] = {"label": self._translate_label(final_label), "confidence": final_conf}
            else:
                for i in indices:
                    idx = i[0]
                    final_results[idx] = {"label": self._translate_label(category), "confidence": 0.9}

        with timing.stage("postprocess"):
            for idx, result in final_results.items():
                result["label"] = self._translate_label(result["label"])
                results[idx]["predictions"] = [result]

        timing.log("classification", len(images_base64), decoded=len(valid_images))
        return results

image_classification_service = ImageClassificationService()
