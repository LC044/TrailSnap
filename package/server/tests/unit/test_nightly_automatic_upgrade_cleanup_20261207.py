"""Nightly watch 2026-12-07 · 覆盖盲区补测（app/utils/automatic_upgrade.py 的 finish）。

被测分支（相对 2026-12-04 覆盖率基线仍未触达）：
- finish 清理阶段的「旧版证明没有 copied 标记」回查源库逻辑：源库中位于源目录内的
  照片记录会被补上 copied=True，从而拒绝「复制后仍指向新图库之外」的记录，
  而不是把它当成未触碰的外部原件静默跳过。
- 清理路径本身是符号链接时必须拒绝删除（'旧数据清理路径含链接'）。
- 清理完成后回收 stage 目录：owner 文件匹配时删除 owner 与空目录，
  目录仍有其他文件时保留目录且不抛异常。

跨平台：_legacy_lock 的 Windows 分支用 os.name='posix' 代理对象跳过，
保证 Linux CI 与 Windows 本机行为一致。
"""

import os
import sqlite3
import uuid
from pathlib import Path

import pytest

from app.utils import automatic_upgrade as upgrade
from app.utils.portable_library import file_hash, write_json

pytestmark = [pytest.mark.smoke, pytest.mark.module_system, pytest.mark.module_automatic_upgrade]


class _PosixOs:
    """把 os.name 伪装成 posix，跳过 _legacy_lock 的 Windows 专属分支。"""

    name = "posix"

    def __getattr__(self, item):
        return getattr(os, item)


@pytest.fixture
def posix_os(monkeypatch):
    monkeypatch.setattr(upgrade, "os", _PosixOs())


@pytest.fixture
def workspace(tmp_path):
    """构造「安装目录 root」与「旧图库 source」。"""
    root = tmp_path / "行影集"
    source = tmp_path / "旧图库"
    root.mkdir()
    source.mkdir()
    write_json(root / "portable.json", {"schemaVersion": 1, "activeBuild": "1.2.3"})
    return root, source


def _journal(root, source, phase="published", **extra):
    job = {
        "schemaVersion": 1,
        "id": str(uuid.uuid4()),
        "source": str(source.resolve()),
        "phase": phase,
        "instance": {
            "schemaVersion": 1,
            "mode": "portable",
            "instanceId": str(uuid.uuid4()),
            "displayName": root.name,
            "activeBuild": "1.2.3",
            "previousBuild": None,
            "dataRoot": {"kind": "relative", "path": "userdata"},
            "serverPort": None,
            "fixedPort": False,
        },
    }
    job.update(extra)
    write_json(root / "maintenance/automatic-upgrade.json", job)
    write_json(root / "instance.json", job["instance"])
    return job


def _write_photos_db(database: Path, rows):
    database.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE photos (id TEXT PRIMARY KEY, owner_id INTEGER, file_path TEXT)")
        db.executemany("INSERT INTO photos VALUES (?, ?, ?)", rows)


def _write_media(root: Path, name: str, payload: bytes) -> Path:
    media = root / "userdata" / "photos" / name
    media.parent.mkdir(parents=True, exist_ok=True)
    media.write_bytes(payload)
    return media


def test_finish_marks_legacy_proof_as_copied_from_source_database(workspace, posix_os):
    """旧证明没有 copied 标记时，源库中位于源目录内的记录必须被补成 copied。"""
    root, source = workspace
    resolved = source.resolve()
    legacy_original = resolved / "photos" / "copied.jpg"
    legacy_original.parent.mkdir(parents=True)
    legacy_original.write_bytes(b"legacy-copied")
    untouched_original = resolved.parent / "外部图库" / "kept.jpg"
    untouched_original.parent.mkdir(parents=True)
    untouched_original.write_bytes(b"legacy-external")

    # 源库：copied-1 原本位于源目录内（迁移时已复制），external-1 指向外部原件（未被复制）。
    _write_photos_db(resolved / "data" / "trailsnap.sqlite", [
        ("copied-1", 1, str(legacy_original)),
        ("external-1", 1, str(untouched_original)),
    ])

    new_copied = _write_media(root, "copied.jpg", b"legacy-copied")
    new_external = _write_media(root, "kept.jpg", b"legacy-external")
    _write_photos_db(root / "userdata" / "data" / "trailsnap.sqlite", [
        ("copied-1", 1, str(new_copied)),
        ("external-1", 1, str(new_external)),
    ])

    _journal(root, source, phase="validated", files=[], media=[
        {"id": "copied-1", "sha256": file_hash(new_copied)},
        {"id": "external-1", "sha256": file_hash(new_external)},
    ])

    out = upgrade.finish(root, "cleanup")

    assert out["phase"] == "completed"
    assert new_copied.exists() and new_external.exists()


def test_finish_rejects_copied_record_redirected_outside_new_library(workspace, posix_os):
    """被补上 copied 标记的记录若仍指向新图库之外，清理必须停止。"""
    root, source = workspace
    resolved = source.resolve()
    legacy_original = resolved / "photos" / "copied.jpg"
    legacy_original.parent.mkdir(parents=True)
    legacy_original.write_bytes(b"legacy-copied")

    _write_photos_db(resolved / "data" / "trailsnap.sqlite", [
        ("copied-1", 1, str(legacy_original)),
    ])
    # 新图库里的记录仍指向旧图库 —— 复制没有落到 userdata 内部。
    _write_photos_db(root / "userdata" / "data" / "trailsnap.sqlite", [
        ("copied-1", 1, str(legacy_original)),
    ])

    _journal(root, source, phase="validated", files=[], media=[
        {"id": "copied-1", "sha256": file_hash(legacy_original)},
    ])

    with pytest.raises(ValueError, match="复制后的照片路径超出新图库"):
        upgrade.finish(root, "cleanup")

    assert legacy_original.exists()


def test_finish_rejects_cleanup_paths_containing_links(workspace, posix_os):
    """清理路径是符号链接时必须拒绝删除，避免顺着链接删掉外部数据。"""
    root, source = workspace
    resolved = source.resolve()
    payload = resolved / "data" / "real.bin"
    payload.parent.mkdir(parents=True)
    payload.write_bytes(b"legacy-payload")
    link = resolved / "data" / "linked.bin"
    try:
        os.symlink(payload, link)
    except (OSError, NotImplementedError):
        pytest.skip("符号链接不可用")

    _journal(root, source, phase="validated",
             files=[{"path": "data/linked.bin", "sha256": file_hash(payload), "cleanup": True}],
             media=[])

    with pytest.raises(ValueError, match="含链接"):
        upgrade.finish(root, "cleanup")

    assert link.exists() and payload.exists()


def test_finish_reclaims_stage_directory_after_cleanup(workspace, posix_os):
    """清理完成后回收 stage 目录与其 owner 文件。"""
    root, source = workspace
    job = _journal(root, source, phase="validated", files=[], media=[])
    stage = root.resolve().parent / (".trailsnap-auto-" + job["id"])
    stage.mkdir()
    write_json(stage / "automatic-upgrade-owner.json", {"operationId": job["id"]})

    out = upgrade.finish(root, "cleanup")

    assert out["phase"] == "completed"
    assert not (stage / "automatic-upgrade-owner.json").exists()
    assert not stage.exists()


def test_finish_keeps_stage_directory_that_still_holds_files(workspace, posix_os):
    """stage 目录里仍有其他文件时只回收 owner 文件，目录保留且不抛异常。"""
    root, source = workspace
    job = _journal(root, source, phase="validated", files=[], media=[])
    stage = root.resolve().parent / (".trailsnap-auto-" + job["id"])
    stage.mkdir()
    write_json(stage / "automatic-upgrade-owner.json", {"operationId": job["id"]})
    (stage / "keep.txt").write_text("still running", encoding="utf-8")

    out = upgrade.finish(root, "cleanup")

    assert out["phase"] == "completed"
    assert not (stage / "automatic-upgrade-owner.json").exists()
    assert stage.exists()
    assert (stage / "keep.txt").read_text(encoding="utf-8") == "still running"
