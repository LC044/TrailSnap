"""Nightly watch 2026-12-07 · OCR / 人脸模型加载后的运行时会话登记盲区。

``app/services/ocr_service.py`` 与 ``app/services/face_service.py`` 在加载完
RapidOCR / InsightFace 之后会把实际使用的推理后端登记到
``app/services/desktop_device.py``，供桌面端「运行时」页面展示。此前只有
登记函数本身有用例，调用方这两条分支没有覆盖：

- OCR 在非桌面环境（未设置 ``TS_AI_BACKEND``）下逐个登记 Det / Cls / Rec 三个
  ONNX 会话；OpenVINO 后端则登记固定的 ``OpenVINO CPU``。
- InsightFace 在非桌面环境下按模型逐个登记 ONNX 会话。
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

from app.services import desktop_device, face_service, ocr_service


pytestmark = [pytest.mark.smoke, pytest.mark.regression]


@pytest.fixture(autouse=True)
def _clean_sessions():
    desktop_device._sessions.clear()
    yield
    desktop_device._sessions.clear()


class _Session:
    """最小 ONNX 会话桩：只暴露 ``get_providers``。"""

    def __init__(self, providers):
        self._providers = list(providers)

    def get_providers(self):
        return list(self._providers)


def _install_fake_rapidocr(monkeypatch, providers):
    """注入假的 ``rapidocr`` 模块，返回构造出的 OCR 实例。"""

    class RapidOCR:
        def __init__(self, params=None):
            self.params = params
            for component in ("text_det", "text_cls", "text_rec"):
                engine = SimpleNamespace(session=SimpleNamespace(session=_Session(providers)))
                setattr(self, component, engine)

    module = types.ModuleType("rapidocr")
    module.EngineType = SimpleNamespace(ONNXRUNTIME="onnxruntime", OPENVINO="openvino")
    module.LangDet = SimpleNamespace(CH="ch")
    module.LangRec = SimpleNamespace(CH="ch")
    module.ModelType = SimpleNamespace(MOBILE="mobile")
    module.OCRVersion = SimpleNamespace(PPOCRV4="ppocrv4")
    module.RapidOCR = RapidOCR
    monkeypatch.setitem(sys.modules, "rapidocr", module)
    return module


def _prepare_ocr(monkeypatch, tmp_path):
    runtime = {
        "modelType": "MOBILE",
        "ocrVersion": "PPOCRV4",
        "clsOcrVersion": "PPOCRV4",
        "detFile": "det.onnx",
        "clsFile": "cls.onnx",
        "recFile": "rec.onnx",
    }
    monkeypatch.setattr(
        ocr_service.ai_model_manager, "get_selected_spec", lambda _task: {"runtime": runtime}
    )
    monkeypatch.setattr(
        ocr_service.ai_model_manager, "get_model_dir", lambda _task, task=False: tmp_path
    )
    monkeypatch.setattr(ocr_service, "_ocr_engine_is_openvino", False)


def test_ocr_registers_onnx_sessions_for_every_stage(monkeypatch, tmp_path):
    """非桌面环境下，Det / Cls / Rec 三个 ONNX 会话都要登记。"""
    monkeypatch.delenv("TS_AI_BACKEND", raising=False)
    monkeypatch.setitem(sys.modules, "openvino", None)  # 强制走 ONNX 分支
    _install_fake_rapidocr(monkeypatch, ["CUDAExecutionProvider", "CPUExecutionProvider"])
    _prepare_ocr(monkeypatch, tmp_path)

    ocr_service.load_paddleocr_model()

    recorded = desktop_device.recorded_sessions()
    assert set(recorded) == {"det.onnx", "cls.onnx", "rec.onnx"}
    assert recorded["det.onnx"]["providers"] == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert recorded["rec.onnx"]["providers"] == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert ocr_service._ocr_engine_is_openvino is False


def test_ocr_registers_openvino_runtime_sessions(monkeypatch, tmp_path):
    """OpenVINO 后端下登记的是固定的 ``OpenVINO CPU``，而不是 ONNX provider。"""
    monkeypatch.delenv("TS_AI_BACKEND", raising=False)
    openvino_module = types.ModuleType("openvino")
    openvino_module.Core = object
    monkeypatch.setitem(sys.modules, "openvino", openvino_module)
    _install_fake_rapidocr(monkeypatch, ["CUDAExecutionProvider"])
    _prepare_ocr(monkeypatch, tmp_path)

    ocr_service.load_paddleocr_model()

    recorded = desktop_device.recorded_sessions()
    assert set(recorded) == {"det.onnx", "cls.onnx", "rec.onnx"}
    assert all(entry["providers"] == ["OpenVINO CPU"] for entry in recorded.values())
    assert ocr_service._ocr_engine_is_openvino is True


def test_face_registers_onnx_sessions_per_model(monkeypatch):
    """非桌面环境下，InsightFace 的每个模型都要登记自己的 ONNX 会话。"""

    class FakeFaceAnalysis:
        def __init__(self, name, root, providers, provider_options=None):
            self.name = name
            self.root = root
            self.providers = list(providers)
            self.models = {
                "detector": SimpleNamespace(
                    model_file="det.onnx", session=_Session(["CUDAExecutionProvider"])
                ),
                "recognition": SimpleNamespace(
                    model_file="rec.onnx", session=_Session(["CPUExecutionProvider"])
                ),
            }
            self.prepared = None

        def prepare(self, ctx_id=0, det_size=(640, 640)):
            self.prepared = (ctx_id, det_size)

    module = types.ModuleType("insightface")
    app_module = types.ModuleType("insightface.app")
    app_module.FaceAnalysis = FakeFaceAnalysis
    module.app = app_module
    monkeypatch.setitem(sys.modules, "insightface", module)
    monkeypatch.setitem(sys.modules, "insightface.app", app_module)
    monkeypatch.delenv("TS_AI_BACKEND", raising=False)
    monkeypatch.setattr(face_service.ai_model_manager, "get_model_selection", lambda _task: "buffalo_l")
    monkeypatch.setattr(face_service, "get_onnx_providers", lambda: (["CPUExecutionProvider"], [{}]))
    monkeypatch.setattr(face_service, "desktop_npu_device", lambda: None)

    app = face_service.load_insightface_model()

    assert app.prepared == (0, (640, 640))
    recorded = desktop_device.recorded_sessions()
    assert recorded["det.onnx"]["providers"] == ["CUDAExecutionProvider"]
    assert recorded["rec.onnx"]["providers"] == ["CPUExecutionProvider"]

