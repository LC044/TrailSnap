"""Conservative defaults for the device actually running the AI service."""
import os
import subprocess
from pathlib import Path


def _available_cpu_count(cgroup_root: Path = Path("/sys/fs/cgroup")) -> int:
    """Count CPUs available to this container, including a cgroup quota."""
    counts = [max(1, os.cpu_count() or 1)]
    if hasattr(os, "sched_getaffinity"):
        try:
            counts.append(max(1, len(os.sched_getaffinity(0))))
        except OSError:
            pass

    quota_files = (
        (cgroup_root / "cpu.max", None),
        (cgroup_root / "cpu/cpu.cfs_quota_us", cgroup_root / "cpu/cpu.cfs_period_us"),
    )
    for quota_path, period_path in quota_files:
        try:
            if period_path is None:
                quota, period = quota_path.read_text().split()[:2]
            else:
                quota, period = quota_path.read_text().strip(), period_path.read_text().strip()
            if quota != "max" and int(quota) > 0 and int(period) > 0:
                counts.append(max(1, int(quota) // int(period)))
                break
        except (OSError, ValueError, IndexError):
            continue
    return max(1, min(counts))


def memory_limit(root=Path("/sys/fs/cgroup")):
    try:
        limit = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        # psutil is part of the desktop runtime only.
        try:
            import psutil
            limit = psutil.virtual_memory().total
        except (ImportError, OSError, NotImplementedError):
            return 0
    for name in ("memory.max", "memory/memory.limit_in_bytes"):
        try:
            value = int((root / name).read_text())
            if value > 0:
                limit = min(limit, value)
        except (OSError, ValueError):
            continue
    return limit


def gpu_memory_mb():
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            timeout=2, stderr=subprocess.DEVNULL, text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return max(int(line) for line in output.splitlines())
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def recommended_vision(backend):
    if memory_limit() >= 8 * 1024**3 and (
        _available_cpu_count() >= 8 or (backend in ("cuda", "default") and gpu_memory_mb() >= 4096)
    ):
        return "vision-2b"
    return "vision-0.8b"
