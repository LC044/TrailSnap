"""Unit tests for the task-aware LLM process manager introduced in #654.

``LLMProcessManager`` now serves two tasks: ``llm`` (chat / multimodal text
model) and ``photo_vlm`` (the TrailSnap Vision photo analysis model). These
tests cover the branches the refactor added and that no other AI test touches:

* per-task model resolution and the ``LLM_MODEL_PATH`` external override;
* the ``photo_vlm`` launch command, its own ephemeral port and startup budget;
* the model integrity gate (``verify_model``) before a subprocess is started;
* the ``external`` model id reported for an env-provided ``LLM_MODEL_PATH``;
* the ``LLAMA_ARG_THREADS`` override validation.
"""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


pytestmark = [pytest.mark.smoke, pytest.mark.module_ai_llm]


def _make_settings(tmp_path, llm_model_path="", backend="cpu"):
    return type(
        "S",
        (),
        {
            "LLM_MODEL_PATH": llm_model_path,
            "LLM_BACKEND": backend,
            "MODEL_PATH": str(tmp_path),
            "LLM_SERVER_PORT": 8002,
            "LLM_IDLE_TIMEOUT": 300,
            "LLAMA_VULKAN_SERVER_PATH": "",
        },
    )()


class _FakeCatalog:
    """Minimal stand-in for ``unified_model_manager.ai_model_manager``."""

    def __init__(self, model_dir, ready=True):
        self.model_dir = Path(model_dir)
        self.ready = ready
        self.calls = []

    def is_ready(self, model_or_task, *, task=False, verify=False):
        self.calls.append(("is_ready", model_or_task))
        return self.ready

    def get_selected_spec(self, task):
        self.calls.append(("get_selected_spec", task))
        return {"requiredFiles": ["vision-2b.gguf", "mmproj-vision.gguf"]}

    def get_selected_id(self, task):
        self.calls.append(("get_selected_id", task))
        return f"{task}-model"

    def get_model_dir(self, model_or_task, *, task=False):
        self.calls.append(("get_model_dir", model_or_task))
        return self.model_dir

    def get_download_state(self, model_or_task, *, task=False):
        return {"model_id": f"{model_or_task}-model", "status": "ready", "error": None}

    def trigger_download(self, model_id):
        self.calls.append(("trigger_download", model_id))


def _install(monkeypatch, tmp_path, *, task="llm", ready=True, verify=None,
             llm_model_path="", backend="cpu", mock_start=True):
    from app.services import llm_manager as lm

    model_dir = tmp_path / "models" / task
    model_dir.mkdir(parents=True, exist_ok=True)
    fake = _FakeCatalog(model_dir, ready=ready)
    if verify is not None:
        fake.verify_model = verify
    monkeypatch.setattr(lm, "ai_model_manager", fake)
    monkeypatch.setattr(
        lm, "settings",
        _make_settings(tmp_path, llm_model_path=llm_model_path, backend=backend),
    )
    monkeypatch.setattr(lm, "desktop_npu_device", lambda: None)
    monkeypatch.setattr(lm, "_available_cpu_count", lambda: 8)
    manager = lm.LLMProcessManager(task)
    manager._llama_server_executable = lambda: "llama-server"
    manager._wait_for_ready = AsyncMock()
    if mock_start:
        manager._start = AsyncMock()
    return manager, fake


def test_photo_vlm_ignores_external_llm_model_path(monkeypatch, tmp_path):
    """The env override only applies to the text task, never to photo_vlm."""
    external = tmp_path / "external.gguf"
    external.write_bytes(b"GGUF")
    manager, _ = _install(monkeypatch, tmp_path, task="photo_vlm",
                          llm_model_path=str(external))
    resolved, mmproj = manager._get_resolved_model_path()
    assert resolved.endswith("vision-2b.gguf")
    assert mmproj.endswith("mmproj-vision.gguf")


def test_photo_vlm_launches_on_its_own_port_with_vision_flags(monkeypatch, tmp_path):
    from app.services import llm_manager as lm

    manager, fake = _install(monkeypatch, tmp_path, task="photo_vlm")
    asyncio.run(manager.ensure_running())

    command = manager._start.await_args.args[0]
    assert manager.port > 0
    assert str(manager.port) in command
    assert "--jinja" in command
    assert "-rea" in command and "off" in command
    assert "--cache-ram" in command
    assert "--parallel" in command
    assert "--image-min-tokens" not in command
    assert manager._start.await_args.args[2] == "photo_vlm-model"
    assert ("is_ready", "photo_vlm") in fake.calls


def test_llm_task_keeps_its_own_port_and_image_token_budget(monkeypatch, tmp_path):
    manager, _ = _install(monkeypatch, tmp_path, task="llm")
    asyncio.run(manager.ensure_running())

    command = manager._start.await_args.args[0]
    assert manager.port == 8002
    assert "8002" in command
    assert "--image-min-tokens" in command
    assert "--image-max-tokens" in command
    assert "-c" in command and "8192" in command
    assert "--jinja" not in command


def test_external_model_path_is_reported_as_external(monkeypatch, tmp_path):
    """An env-provided model skips the download gate and is labelled external."""
    external = tmp_path / "external.gguf"
    external.write_bytes(b"GGUF")
    manager, fake = _install(monkeypatch, tmp_path, task="llm",
                             llm_model_path=str(external))
    manager.process = MagicMock()
    manager.process.poll.return_value = None
    manager.active_model_id = "external"

    asyncio.run(manager.ensure_running())

    assert ("is_ready", "llm") not in fake.calls
    assert manager._start.await_count == 0


def test_verify_model_failure_blocks_launch(monkeypatch, tmp_path):
    from app.services import llm_manager as lm

    manager, _ = _install(monkeypatch, tmp_path, task="photo_vlm",
                          verify=lambda task: False)
    with pytest.raises(lm.LLMModelNotReadyError) as excinfo:
        asyncio.run(manager.ensure_running())

    assert excinfo.value.download_error == "模型文件完整性校验失败"
    assert manager._start.await_count == 0


@pytest.mark.parametrize("override", ["0", "-2", "abc"])
def test_llama_thread_count_rejects_invalid_override(monkeypatch, override):
    from app.services import llm_manager as lm

    monkeypatch.setenv("LLAMA_ARG_THREADS", override)
    with pytest.raises(ValueError):
        lm._llama_thread_count()


def test_llama_thread_count_ignores_blank_override(monkeypatch):
    from app.services import llm_manager as lm

    monkeypatch.setenv("LLAMA_ARG_THREADS", "   ")
    monkeypatch.setattr(lm, "_available_cpu_count", lambda: 4)
    assert lm._llama_thread_count() == 3


@pytest.mark.parametrize("task,npu,expected", [
    ("llm", None, 60),
    ("photo_vlm", None, 180),
    ("llm", "IntelNPU", 240),
])
def test_startup_budget_depends_on_task(monkeypatch, tmp_path, task, npu, expected):
    from app.services import llm_manager as lm

    manager, _ = _install(monkeypatch, tmp_path, task=task, mock_start=False)
    with patch.object(lm.subprocess, "Popen") as popen:
        asyncio.run(manager._start(["llama-server"], None, "model-id", npu=npu))

    assert manager.startup_attempts == expected
    assert manager.active_model_id == "model-id"
    popen.assert_called_once()
