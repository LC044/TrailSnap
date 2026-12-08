"""Nightly watch 2026-12-06 · 桌面设备会话记录与 /runtime 汇总的盲区。

``app/services/desktop_device.py`` 的会话记录函数决定了桌面端「运行时」页面
能展示哪些模型与执行后端，但此前没有直接用例：

- ``record_session`` 只在显式选择后端（``TS_AI_BACKEND`` 存在）时才登记
- ``record_onnx_session`` 只接受非空的 provider 列表
- ``record_runtime_session`` 以模型文件名为键登记
- ``recorded_sessions`` 返回新的映射对象，外部新增键不会污染内部状态

另外 ``app/routers/system.py`` 的 ``inference_runtime`` 汇总各来源，
这里用桩替换依赖，验证返回结构。
"""

from __future__ import annotations

import pytest

from app.routers import system
from app.services import desktop_device


pytestmark = [pytest.mark.smoke, pytest.mark.regression]


@pytest.fixture(autouse=True)
def _clean_sessions():
    desktop_device._sessions.clear()
    yield
    desktop_device._sessions.clear()


class _Session:
    def __init__(self, providers):
        self._providers = providers

    def get_providers(self):
        return self._providers


def test_record_onnx_session_registers_non_empty_providers():
    """ONNX 会话提供了 provider 列表时必须登记。"""
    desktop_device.record_onnx_session("models/clip/model.onnx", _Session(["CUDAExecutionProvider", "CPUExecutionProvider"]))

    recorded = desktop_device.recorded_sessions()
    assert recorded["model.onnx"]["providers"] == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert recorded["model.onnx"]["error"] is None


def test_record_onnx_session_ignores_empty_or_invalid_providers():
    """空列表或非列表的 provider 结果都不登记。"""
    desktop_device.record_onnx_session("model-empty.onnx", _Session([]))
    desktop_device.record_onnx_session("model-invalid.onnx", _Session("CPUExecutionProvider"))

    assert desktop_device.recorded_sessions() == {}


def test_record_onnx_session_tolerates_a_session_without_get_providers():
    """没有 get_providers 的会话对象不能导致异常。"""
    desktop_device.record_onnx_session("plain.onnx", object())

    assert desktop_device.recorded_sessions() == {}


def test_record_session_only_registers_when_a_backend_is_selected(monkeypatch):
    """未显式选择后端时不登记会话。"""
    monkeypatch.delenv("TS_AI_BACKEND", raising=False)
    desktop_device.record_session("model.onnx", ["CPUExecutionProvider"])
    assert desktop_device.recorded_sessions() == {}

    monkeypatch.setenv("TS_AI_BACKEND", "cuda")
    desktop_device.record_session("model.onnx", ["CUDAExecutionProvider"])
    assert desktop_device.recorded_sessions()["model.onnx"]["providers"] == ["CUDAExecutionProvider"]


def test_record_session_keeps_the_error_message(monkeypatch):
    """探测失败时错误信息要一起登记，供前端展示。"""
    monkeypatch.setenv("TS_AI_BACKEND", "cuda")
    desktop_device.record_session("model.onnx", ["CUDAExecutionProvider"], error="CUDA 初始化失败")

    assert desktop_device.recorded_sessions()["model.onnx"]["error"] == "CUDA 初始化失败"


def test_recorded_sessions_returns_a_new_mapping():
    """返回的是新的映射对象，外部新增键不会影响内部登记状态。"""
    desktop_device.record_runtime_session("model.onnx", ["CPUExecutionProvider"])

    snapshot = desktop_device.recorded_sessions()
    snapshot["extra"] = {"providers": []}

    assert "extra" not in desktop_device.recorded_sessions()
    assert desktop_device.recorded_sessions()["model.onnx"]["providers"] == ["CPUExecutionProvider"]


def test_inference_runtime_summarises_providers_and_sessions(monkeypatch):
    """/runtime 汇总 provider、设备类型与已登记的会话。"""
    desktop_device.record_runtime_session("model.onnx", ["CUDAExecutionProvider"])

    monkeypatch.setattr(system, "get_onnx_providers", lambda: (["CUDAExecutionProvider"], [{"device_type": "CUDA"}]))
    monkeypatch.setattr(system.llm_manager, "backend_status", lambda: {"backend": "cuda"})

    response = system.inference_runtime()

    assert response.code == 0
    assert response.data["onnx_provider"] == "CUDAExecutionProvider"
    assert response.data["onnx_device"] == "CUDA"
    assert response.data["sessions"]["model.onnx"] == ["CUDAExecutionProvider"]
    assert response.data["llm"] == {"backend": "cuda"}
