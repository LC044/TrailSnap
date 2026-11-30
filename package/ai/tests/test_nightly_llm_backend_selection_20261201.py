"""Unit tests for llama.cpp GPU backend selection (``app/services/llm_manager.py``).

The CUDA / Vulkan runtime support introduced with the "CUDA 和 Vulkan llama.cpp
镜像与推理后端状态" change added three pure decision helpers plus the
``backend_status`` reporter:

* ``backend_status`` exposes the configured backend and only reports the active
  one while the managed subprocess is still alive.
* ``_llama_vulkan_executable`` prefers the dedicated Vulkan server binary and
  falls back to the generic llama.cpp server.
* ``_llama_vulkan_backend`` picks a real Vulkan device and refuses software
  rasterisers (llvmpipe / lavapipe / swiftshader).
* ``_llama_cuda_backend`` honours ``LLAMA_ARG_DEVICE`` and degrades gracefully
  when the device listing fails.

We stub ``_llama_devices`` so no real llama.cpp binary is required.
"""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest


pytestmark = [pytest.mark.smoke, pytest.mark.module_ai_llm]


class _FakeProcess:
    """Minimal stand-in for ``subprocess.Popen``."""

    def __init__(self, returncode=None):
        self._returncode = returncode

    def poll(self):
        return self._returncode


def _fake_settings(**overrides):
    base = {
        "LLM_BACKEND": "default",
        "LLM_SERVER_PORT": 8002,
        "LLAMA_VULKAN_SERVER_PATH": "/nonexistent/llama-server",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _install_settings(monkeypatch, **overrides):
    from app.services import llm_manager as lm

    monkeypatch.setattr(lm, "settings", _fake_settings(**overrides))


def _stub_devices(monkeypatch, devices):
    """Replace ``_llama_devices`` with a static stub returning ``devices``."""
    from app.services import llm_manager as lm

    monkeypatch.setattr(
        lm.LLMProcessManager, "_llama_devices", staticmethod(lambda *_a, **_kw: list(devices))
    )


def test_backend_status_reports_configured_backend_without_a_running_process(monkeypatch):
    """Without a live subprocess the active backend must stay empty."""
    from app.services import llm_manager as lm

    _install_settings(monkeypatch, LLM_BACKEND="cuda")
    manager = lm.LLMProcessManager()
    manager.active_backend = "cuda"

    assert manager.backend_status() == {"configured": "cuda", "active": None}


def test_backend_status_reports_active_backend_while_the_process_alives(monkeypatch):
    """A running subprocess keeps the active backend visible."""
    from app.services import llm_manager as lm

    _install_settings(monkeypatch, LLM_BACKEND="vulkan")
    manager = lm.LLMProcessManager()
    manager.active_backend = "vulkan"
    manager.process = _FakeProcess(returncode=None)

    assert manager.backend_status() == {"configured": "vulkan", "active": "vulkan"}


def test_backend_status_drops_the_active_backend_after_the_process_exits(monkeypatch):
    """A crashed / exited subprocess must not advertise a stale backend."""
    from app.services import llm_manager as lm

    _install_settings(monkeypatch, LLM_BACKEND="vulkan")
    manager = lm.LLMProcessManager()
    manager.active_backend = "vulkan"
    manager.process = _FakeProcess(returncode=1)

    assert manager.backend_status() == {"configured": "vulkan", "active": None}


def test_vulkan_backend_skips_software_rasterisers(monkeypatch):
    """llvmpipe style devices must not be selected as the Vulkan backend."""
    from app.services import llm_manager as lm

    _stub_devices(
        monkeypatch,
        [
            ("Vulkan0", ":", " llvmpipe (LLVM 15.0, 256 bits)"),
            ("Vulkan1", ":", " NVIDIA GeForce RTX 4090"),
        ],
    )

    assert lm.LLMProcessManager._llama_vulkan_backend("llama-server", None) == "Vulkan1"


def test_vulkan_backend_raises_without_a_hardware_device(monkeypatch):
    """Only software Vulkan devices must be reported as an error."""
    from app.services import llm_manager as lm

    _stub_devices(
        monkeypatch,
        [
            ("Vulkan0", ":", " lavapipe (LLVM 17.0)"),
            ("Vulkan1", ":", " SwiftShader Device"),
        ],
    )

    with pytest.raises(RuntimeError):
        lm.LLMProcessManager._llama_vulkan_backend("llama-server", None)


def test_cuda_backend_honours_an_explicit_none_device(monkeypatch):
    """``LLAMA_ARG_DEVICE=none`` forces the CPU backend."""
    from app.services import llm_manager as lm

    monkeypatch.setenv("LLAMA_ARG_DEVICE", "none")
    _stub_devices(monkeypatch, [("CUDA0", ":", " NVIDIA GeForce RTX 4090")])

    assert lm.LLMProcessManager._llama_cuda_backend("llama-server") == "cpu"


def test_cuda_backend_selects_the_requested_device(monkeypatch):
    """A requested CUDA device that exists enables the CUDA backend."""
    from app.services import llm_manager as lm

    monkeypatch.setenv("LLAMA_ARG_DEVICE", "CUDA1")
    _stub_devices(
        monkeypatch,
        [("CUDA0", ":", " NVIDIA GeForce RTX 4090"), ("CUDA1", ":", " NVIDIA GeForce RTX 5090")],
    )

    assert lm.LLMProcessManager._llama_cuda_backend("llama-server") == "cuda"


def test_cuda_backend_falls_back_to_cpu_for_an_unknown_device(monkeypatch):
    """A requested device that is absent keeps the process on the CPU."""
    from app.services import llm_manager as lm

    monkeypatch.setenv("LLAMA_ARG_DEVICE", "CUDA9")
    _stub_devices(monkeypatch, [("CUDA0", ":", " NVIDIA GeForce RTX 4090")])

    assert lm.LLMProcessManager._llama_cuda_backend("llama-server") == "cpu"


def test_cuda_backend_degrades_to_default_when_listing_devices_fails(monkeypatch):
    """A failing device listing must not break the backend selection."""
    from app.services import llm_manager as lm

    monkeypatch.delenv("LLAMA_ARG_DEVICE", raising=False)

    def _boom(*_a, **_kw):
        raise RuntimeError("llama.cpp device listing failed")

    monkeypatch.setattr(lm.LLMProcessManager, "_llama_devices", staticmethod(_boom))

    assert lm.LLMProcessManager._llama_cuda_backend("llama-server") == "default"


def test_vulkan_executable_prefers_the_configured_binary(monkeypatch, tmp_path):
    """An existing ``LLAMA_VULKAN_SERVER_PATH`` wins over the generic server."""
    from app.services import llm_manager as lm

    binary = tmp_path / "llama-server"
    binary.write_bytes(b"stub")
    _install_settings(monkeypatch, LLAMA_VULKAN_SERVER_PATH=str(binary))
    monkeypatch.setattr(
        lm.LLMProcessManager, "_llama_server_executable", staticmethod(lambda: "fallback-server")
    )

    assert lm.LLMProcessManager._llama_vulkan_executable() == str(Path(binary).resolve())


def test_vulkan_executable_falls_back_to_the_generic_server(monkeypatch):
    """A missing Vulkan binary falls back to the regular llama.cpp server."""
    from app.services import llm_manager as lm

    _install_settings(monkeypatch, LLAMA_VULKAN_SERVER_PATH=os.devnull + "-missing")
    monkeypatch.setattr(
        lm.LLMProcessManager, "_llama_server_executable", staticmethod(lambda: "fallback-server")
    )

    assert lm.LLMProcessManager._llama_vulkan_executable() == "fallback-server"
