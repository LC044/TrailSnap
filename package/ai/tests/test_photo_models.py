import base64
import hashlib
import io

import numpy as np
import pytest
from PIL import Image

from app.routers import photo
from app.services import photo_device as device
from app.services.unified_model_manager import verified

pytestmark = pytest.mark.smoke


@pytest.mark.parametrize("ram,cpus,gpu,backend,choice", [
    (32, 6, 0, "cpu", "vision-0.8b"),
    (4, 16, 8192, "cuda", "vision-0.8b"),
    (8, 8, 0, "cpu", "vision-2b"),
    (16, 4, 4096, "cuda", "vision-2b"),
    (16, 4, 4096, "cpu", "vision-0.8b"),
])
def test_auto_selection(monkeypatch, ram, cpus, gpu, backend, choice):
    monkeypatch.setattr(device, "memory_limit", lambda: ram * 1024**3)
    monkeypatch.setattr(device, "_available_cpu_count", lambda: cpus)
    monkeypatch.setattr(device, "gpu_memory_mb", lambda: gpu)
    assert device.recommended_vision(backend) == choice


def test_linux_memory_without_desktop_dependencies(tmp_path, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "psutil", None)
    values = {"SC_PHYS_PAGES": 2**22, "SC_PAGE_SIZE": 4096}
    monkeypatch.setattr(device.os, "sysconf", values.__getitem__, raising=False)
    assert device.memory_limit(tmp_path) == 16 * 1024**3
    (tmp_path / "memory.max").write_text(str(4 * 1024**3))
    assert device.memory_limit(tmp_path) == 4 * 1024**3


def test_hash_and_cgroup(tmp_path):
    path = tmp_path / "memory.max"
    path.write_bytes(b"1024")
    assert device.memory_limit(tmp_path) == 1024
    digest = hashlib.sha256(b"1024").hexdigest()
    assert verified(path, digest)
    path.write_bytes(b"20480")
    assert not verified(path, digest)


def test_two_fields_and_resize():
    buf = io.BytesIO()
    Image.new("RGB", (900, 450)).save(buf, "JPEG")
    image, url = photo.prepare_image(base64.b64encode(buf.getvalue()).decode())
    assert image.size == (448, 224)
    assert url.startswith("data:image/png;base64,")
    with pytest.raises(ValueError):
        photo.Caption(description="画面", narrative=" ", tags=[])
    assert photo.Caption(description="画面", narrative="旁白").description == "画面"


def test_scoring_reuses_vectors_and_preserves_failed_positions(monkeypatch):
    from app.services import photo_score as scoring

    class Head:
        def __init__(self, row):
            self.row = row

        def run(self, names, inputs):
            assert names == ["scores"] and inputs["embedding"].shape == (1, 512)
            return [np.array([self.row])]

    monkeypatch.setattr(scoring.catalog, "require_ready", lambda _: {"revision": "v1.0.0"})
    monkeypatch.setattr(scoring.model_manager, "get_model", lambda _: [Head([93, .9, .01, 1]), Head([12, 67])])
    vectors = [[], np.eye(1, 512)[0], [0] * 512]
    with pytest.raises(ValueError):
        scoring.score_vectors("clip-ViT-B-32", vectors)
    a, b, c = scoring.score_vectors(scoring.ENCODER, vectors)
    assert a is None and c is None
    assert (b.quality_score, b.memory_score, b.rank_score) == (93, 67, 1)


def test_initial_download_and_manual_override(tmp_path, monkeypatch):
    from pathlib import Path
    from unittest.mock import Mock
    from app.services import unified_model_manager as module

    monkeypatch.setenv("AI_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setenv("AI_MODEL_CATALOG_PATH", str(Path(module.__file__).parents[1] / "model_catalog.json"))
    monkeypatch.setattr(module.settings, "MODEL_PATH", str(tmp_path / "models"))
    monkeypatch.setattr(module, "recommended_vision", lambda _: "vision-2b")
    manager = module.UnifiedModelManager()
    assert manager.get_selected_id("photo_vlm") == "vision-2b"
    with monkeypatch.context() as patch:
        patch.setattr(module.threading, "Thread", Mock())
        manager.start_selected_downloads()
        assert manager.get_download_state("vision-2b")["status"] == "downloading"
        assert manager.get_download_state("vision-0.8b")["status"] == "pending"
        assert manager.get_download_state("photoscore")["status"] == "downloading"
        patch.setattr(manager, "is_ready", lambda _: True)
        manager.select_model("photo_vlm", "vision-0.8b")
    restarted = module.UnifiedModelManager()
    assert restarted.get_selected_id("photo_vlm") == "vision-0.8b"
    assert restarted.list_models()["tasks"]["photo_vlm"]["recommended"] == "vision-2b"
