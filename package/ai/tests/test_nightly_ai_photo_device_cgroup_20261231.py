"""PhotoScore 设备探测：cgroup 配额、内存上限与 GPU 显存的真实分支。"""
import pytest

from app.services import photo_device as device


@pytest.fixture
def fake_host(monkeypatch):
    """固定宿主机视角的 CPU/内存，让断言只反映 cgroup 与 GPU 的影响。"""
    monkeypatch.setattr(device.os, "cpu_count", lambda: 64, raising=False)
    monkeypatch.setattr(device.os, "sched_getaffinity", lambda _: set(range(64)), raising=False)

    pages = {"SC_PHYS_PAGES": 2 ** 22, "SC_PAGE_SIZE": 4096}
    monkeypatch.setattr(device.os, "sysconf", pages.__getitem__, raising=False)
    return pages


def test_cpu_quota_from_cgroup_v2(fake_host, tmp_path):
    (tmp_path / "cpu.max").write_text("200000 100000\n")
    assert device._available_cpu_count(tmp_path) == 2


def test_cpu_quota_unlimited_falls_back_to_host(fake_host, tmp_path):
    (tmp_path / "cpu.max").write_text("max 100000\n")
    assert device._available_cpu_count(tmp_path) == 64


def test_cpu_quota_zero_is_ignored(fake_host, tmp_path):
    (tmp_path / "cpu.max").write_text("0 100000\n")
    assert device._available_cpu_count(tmp_path) == 64


def test_cpu_quota_from_cgroup_v1(fake_host, tmp_path):
    cpu = tmp_path / "cpu"
    cpu.mkdir()
    (cpu / "cpu.cfs_quota_us").write_text("300000\n")
    (cpu / "cpu.cfs_period_us").write_text("100000\n")
    assert device._available_cpu_count(tmp_path) == 3


def test_cpu_quota_v1_without_period_is_skipped(fake_host, tmp_path):
    cpu = tmp_path / "cpu"
    cpu.mkdir()
    (cpu / "cpu.cfs_quota_us").write_text("300000\n")
    assert device._available_cpu_count(tmp_path) == 64


def test_memory_limit_uses_smallest_cgroup_value(fake_host, tmp_path):
    assert device.memory_limit(tmp_path) == 16 * 1024 ** 3
    (tmp_path / "memory.max").write_text(str(4 * 1024 ** 3))
    assert device.memory_limit(tmp_path) == 4 * 1024 ** 3


def test_memory_limit_ignores_unreadable_cgroup_files(fake_host, tmp_path):
    (tmp_path / "memory.max").write_text("not-a-number\n")
    assert device.memory_limit(tmp_path) == 16 * 1024 ** 3


def test_memory_limit_falls_back_to_cgroup_v1_file(fake_host, tmp_path):
    memory = tmp_path / "memory"
    memory.mkdir()
    (memory / "memory.limit_in_bytes").write_text(str(2 * 1024 ** 3))
    assert device.memory_limit(tmp_path) == 2 * 1024 ** 3


def test_memory_limit_without_sysconf_or_psutil(monkeypatch, tmp_path):
    import sys

    def boom(_name):
        raise ValueError("unsupported")

    monkeypatch.setattr(device.os, "sysconf", boom, raising=False)
    monkeypatch.setitem(sys.modules, "psutil", None)
    assert device.memory_limit(tmp_path) == 0


def test_gpu_memory_returns_largest_device(monkeypatch):
    monkeypatch.setattr(device.subprocess, "check_output",
                        lambda *a, **k: "4096\n8192\n")
    assert device.gpu_memory_mb() == 8192


def test_gpu_memory_without_nvidia_smi(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("nvidia-smi missing")

    monkeypatch.setattr(device.subprocess, "check_output", boom)
    assert device.gpu_memory_mb() == 0


def test_gpu_memory_ignores_unparsable_output(monkeypatch):
    monkeypatch.setattr(device.subprocess, "check_output",
                        lambda *a, **k: "unknown\n")
    assert device.gpu_memory_mb() == 0


def test_recommended_vision_uses_gpu_only_for_cuda_or_default(fake_host, monkeypatch, tmp_path):
    monkeypatch.setattr(device, "memory_limit", lambda: 16 * 1024 ** 3)
    monkeypatch.setattr(device, "_available_cpu_count", lambda: 2)
    monkeypatch.setattr(device, "gpu_memory_mb", lambda: 8192)
    assert device.recommended_vision("cuda") == "vision-2b"
    assert device.recommended_vision("default") == "vision-2b"
    assert device.recommended_vision("cpu") == "vision-0.8b"
