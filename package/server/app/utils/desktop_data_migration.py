"""Offline desktop data migration; runs before either sidecar starts."""

from __future__ import annotations

import json
import hashlib
from contextlib import closing
import errno
import os
from pathlib import Path
import shutil
import stat
import sqlite3
import tempfile
import time
from typing import Any, Callable
from app.utils.windows_paths import filesystem_path, publish_directory

MARKER = ".trailsnap-migration.json"
CHUNK_SIZE = 1024 * 1024

_NETWORK_FS_TYPES: dict[str, str] = {
    "smbfs": "SMB 网络共享盘",
    "cifs": "SMB 网络共享盘",
    "smb": "SMB 网络共享盘",
    "smb2": "SMB 网络共享盘",
    "smb3": "SMB 网络共享盘",
    "nfs": "NFS 网络共享盘",
    "nfs3": "NFS 网络共享盘",
    "nfs4": "NFS 网络共享盘",
    "afpfs": "AFP 网络共享盘",
    "afp": "AFP 网络共享盘",
    "webdav": "WebDAV 网络盘",
    "davfs": "WebDAV 网络盘",
    "davfs2": "WebDAV 网络盘",
    "sshfs": "网络挂载盘",
    "fuse.sshfs": "网络挂载盘",
    "osxfuse_sshfs": "网络挂载盘",
    "macfuse_sshfs": "网络挂载盘",
    "fuse.rclone": "网络挂载盘",
    "9p": "网络挂载盘",
    "ncpfs": "网络挂载盘",
    "afs": "网络挂载盘",
}

_IGNORED_COPYSTAT_ERRNOS = {
    errno.ENOTSUP,
    getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
    errno.EPERM,
    errno.EACCES,
    errno.EINVAL,
    errno.ENOSYS,
}


def network_target_error(kind: str) -> str:
    return (
        f"数据目录包含 SQLite 数据库与本地 AI 模型，不支持放在{kind}上（易导致迁移卡死或数据库锁死损坏）。"
        "请改选本机磁盘或 USB/雷电外接移动硬盘；若需管理 NAS 或共享盘上的原照片，"
        "请前往“设置 → 照片目录”直接添加共享文件夹。"
    )


def classify_network_filesystem(fstype: str | None, opts: str | None = None, *, is_unc_or_remote: bool = False) -> str | None:
    if is_unc_or_remote:
        return "SMB/UNC 网络共享盘"
    normalized = (fstype or "").strip().lower()
    if normalized in _NETWORK_FS_TYPES:
        return _NETWORK_FS_TYPES[normalized]
    option_tokens = {token.strip().lower() for token in (opts or "").split(",") if token.strip()}
    if "remote" in option_tokens:
        return "网络共享盘"
    return None


def _is_windows_unc_or_remote_drive(path: Path) -> bool:
    if os.name != "nt":
        return False
    raw = str(path)
    if raw.startswith("\\\\?\\UNC\\"):
        return True
    stripped = raw[4:] if raw.startswith("\\\\?\\") else raw
    if stripped.startswith("\\\\"):
        return True
    drive = Path(stripped).drive
    if drive:
        try:
            import ctypes
            drive_root = drive.rstrip("\\/") + "\\"
            if ctypes.windll.kernel32.GetDriveTypeW(drive_root) == 4:  # DRIVE_REMOTE
                return True
        except Exception:
            pass
    return False


def detect_network_filesystem(target: Path) -> str | None:
    """Return a human-readable network mount label if *target* lives on remote storage."""
    if _is_windows_unc_or_remote_drive(target):
        return classify_network_filesystem(None, is_unc_or_remote=True)
    ancestor = target.absolute()
    while not ancestor.exists() and ancestor.parent != ancestor:
        ancestor = ancestor.parent
    try:
        resolved = ancestor.resolve()
    except OSError:
        resolved = ancestor
    if _is_windows_unc_or_remote_drive(resolved):
        return classify_network_filesystem(None, is_unc_or_remote=True)
    try:
        import psutil
        partitions = psutil.disk_partitions(all=True)
    except Exception:
        return None
    norm = (lambda s: s.replace("\\", "/").rstrip("/").casefold()) if os.name == "nt" else (lambda s: s.rstrip("/") or "/")
    target_norm = norm(str(resolved))
    best_match = None
    best_len = -1
    for part in partitions:
        mount = norm(part.mountpoint or "")
        if not mount:
            continue
        if target_norm == mount or target_norm.startswith(("" if mount == "/" else mount) + "/"):
            if len(mount) > best_len:
                best_len = len(mount)
                best_match = part
    if best_match is None:
        return None
    return classify_network_filesystem(best_match.fstype, best_match.opts)


def ensure_local_migration_target(target: Path) -> None:
    kind = detect_network_filesystem(target)
    if kind:
        raise ValueError(network_target_error(kind))


def _safe_copystat(source: str, target: str) -> None:
    try:
        shutil.copystat(source, target)
    except OSError as error:
        if error.errno not in _IGNORED_COPYSTAT_ERRNOS:
            raise
        try:
            stat_result = os.stat(source)
            os.utime(target, ns=(stat_result.st_atime_ns, stat_result.st_mtime_ns))
        except OSError:
            pass


def rebase_value(value: Any, source: Path, target: Path) -> Any:
    """Rewrite only complete paths beneath the old root, including JSON values."""
    if isinstance(value, dict):
        return {key: rebase_value(item, source, target) for key, item in value.items()}
    if isinstance(value, list):
        return [rebase_value(item, source, target) for item in value]
    if not isinstance(value, str):
        return value
    normalized = value.replace("\\", "/")
    old = source.as_posix().rstrip("/")
    compare = str.casefold if os.name == "nt" else str
    if compare(normalized) == compare(old) or compare(normalized).startswith(compare(old) + "/"):
        suffix = normalized[len(old):].lstrip("/")
        return str(target / suffix) if suffix else str(target)
    return value


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _rewrite_database(database: Path, source: Path, target: Path) -> None:
    with closing(sqlite3.connect(database)) as db, db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError(f"数据库校验失败：{database.name}")
        tables = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
        for (table,) in tables:
            columns = db.execute(f"PRAGMA table_info({_quote(table)})").fetchall()
            for _, column, kind, *_ in columns:
                is_json = kind.upper() == "JSON" or (table == "system_state" and column == "value")
                is_path = column.endswith(("_path", "_directory", "_root"))
                if not (is_json or is_path):
                    continue
                field = _quote(column)
                # Fetch bounded batches so large photo libraries do not fill memory.
                cursor = db.execute(f"SELECT rowid, {field} FROM {_quote(table)} WHERE typeof({field})='text'")
                while rows := cursor.fetchmany(1000):
                    updates = []
                    for rowid, raw in rows:
                        if is_json:
                            try:
                                value = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            rewritten = rebase_value(value, source, target)
                            result = json.dumps(rewritten, ensure_ascii=False) if rewritten != value else raw
                        else:
                            result = rebase_value(raw, source, target)
                        if result != raw:
                            updates.append((result, rowid))
                    db.executemany(f"UPDATE {_quote(table)} SET {field}=? WHERE rowid=?", updates)
        db.commit()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _wait_for_sidecars(source: Path) -> None:
    """An orphan's parent watcher may need two seconds after a shell crash."""
    import psutil

    # A dead parent is precisely the orphan case this wait handles; the
    # parent chain must not crash the scan when the launcher already exited.
    try:
        parent_pids = [process.pid for process in psutil.Process().parents()]
    except psutil.NoSuchProcess:
        parent_pids = []
    excluded = {os.getpid(), *parent_pids}
    deadline = time.monotonic() + 5
    while True:
        running = False
        for process in psutil.process_iter(["pid", "name", "cwd"]):
            try:
                info = process.info
                if info["pid"] in excluded or not (info["name"] or "").lower().startswith(("trailsnap-serv", "trailsnap-ai")):
                    continue
                if info["cwd"] and Path(info["cwd"]).resolve() in (source, source / "data"):
                    running = True
                    break
            except (psutil.Error, OSError):
                continue
        if not running:
            return
        if time.monotonic() >= deadline:
            raise ValueError("旧目录仍有后台服务运行，请完全退出其他行影集客户端后重试")
        time.sleep(0.2)


def remove_staging_directory(path: Path) -> None:
    """Remove only an owned scratch tree, including read-only copied files."""
    if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
        raise ValueError('迁移临时目录含链接，未清理')
    root = Path(filesystem_path(path)).resolve(strict=True)
    def retry_readonly(function, filename, error):
        target = Path(filename).resolve()
        if (not isinstance(error[1], PermissionError) or function not in {os.unlink, os.remove, os.rmdir}
                or not target.is_relative_to(root)):
            raise error[1]
        os.chmod(filename, stat.S_IREAD | stat.S_IWRITE)
        function(filename)
    shutil.rmtree(filesystem_path(path), onerror=retry_readonly)


def _prepare_local_databases(
    source: Path,
    logical_source: Path,
    target: Path,
    files: list[Path],
    temp_root: Path,
    checkpoint: Callable[[], None] | None,
) -> tuple[list[Path], dict[Path, Path]]:
    """Checkpoint WAL and rebase SQLite paths on local storage before copying to target."""
    db_rel_paths = [
        path.relative_to(source)
        for path in files
        if path.relative_to(source).parent == Path("data") and path.suffix.lower() == ".sqlite"
    ]
    if not db_rel_paths:
        return files, {}

    skipped_sidecars: set[Path] = set()
    prepared: dict[Path, Path] = {}
    for rel in db_rel_paths:
        if checkpoint:
            checkpoint()
        src_db = source / rel
        local_db = temp_root / rel.name
        with open(filesystem_path(src_db), "rb") as src_stream, open(filesystem_path(local_db), "wb") as dst_stream:
            while chunk := src_stream.read(CHUNK_SIZE):
                if checkpoint:
                    checkpoint()
                dst_stream.write(chunk)
        for suffix in ("-wal", "-journal"):
            sidecar_rel = rel.with_name(rel.name + suffix)
            sidecar_src = source / sidecar_rel
            if sidecar_src.is_file():
                local_sidecar = temp_root / sidecar_rel.name
                with open(filesystem_path(sidecar_src), "rb") as src_stream, open(filesystem_path(local_sidecar), "wb") as dst_stream:
                    while chunk := src_stream.read(CHUNK_SIZE):
                        if checkpoint:
                            checkpoint()
                        dst_stream.write(chunk)
        for suffix in ("-wal", "-shm", "-journal"):
            skipped_sidecars.add(rel.with_name(rel.name + suffix))

        _rewrite_database(local_db, logical_source, target)
        if source != logical_source:
            _rewrite_database(local_db, source, target)
        for suffix in ("-wal", "-shm", "-journal"):
            leftover = temp_root / (rel.name + suffix)
            if leftover.exists():
                leftover.unlink()
        prepared[rel] = local_db

    filtered_files = [path for path in files if path.relative_to(source) not in skipped_sidecars]
    return filtered_files, prepared


def migrate_data_directory(source: Path, target: Path, *, skip_browser_state: bool = False,
                           excluded_entries: frozenset[str] = frozenset(), progress=None,
                           checkpoint=None, byte_progress=None, stage_progress=None,
                           staging_callback=None) -> None:
    logical_source = source.absolute()
    ensure_local_migration_target(target)
    source, target = source.resolve(strict=True), target.resolve()
    ensure_local_migration_target(target)
    if source == target or source in target.parents or target in source.parents:
        raise ValueError("新旧数据目录不能相同或互相包含")
    completed = {"source": str(source), "target": str(target)}
    marker = target / MARKER
    # A process may have exited after publishing the copy but before saving config.
    if marker.is_file() and json.loads(marker.read_text(encoding="utf-8")) == completed:
        return
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError("请选择空文件夹，避免覆盖已有文件")
    _wait_for_sidecars(source)
    if stage_progress:
        stage_progress("scanning")
    files = []
    directories = []
    def raise_walk_error(error: OSError) -> None:
        raise error

    io_source = Path(filesystem_path(source))
    for current, dirs, names in os.walk(io_source, onerror=raise_walk_error):
        if checkpoint:
            checkpoint()
        current = source / Path(current).relative_to(io_source)
        dirs[:] = [name for name in dirs if (current / name).relative_to(source).as_posix() not in excluded_entries]
        names[:] = [name for name in names if (current / name).relative_to(source).as_posix() not in excluded_entries]
        if skip_browser_state and current == source:
            # The current UI still owns its WebView profile while the native
            # command copies the library. The new instance authenticates afresh.
            dirs[:] = [name for name in dirs if name != "webview" and not name.startswith("webview-backup-")]
            names[:] = [name for name in names if name != "webview-context.json"]
        for name in dirs + names:
            path = Path(filesystem_path(current / name))
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                raise ValueError(f"数据目录中含有链接，请先处理后再迁移：{path}")
        directories.extend(current / name for name in dirs)
        files.extend(current / name for name in names if current != source or name not in {MARKER, ".instance.lock", ".desktop-migration-ready"})
    target.parent.mkdir(parents=True, exist_ok=True)
    raw_required = sum(os.stat(filesystem_path(path)).st_size for path in files)
    if shutil.disk_usage(target.parent).free < raw_required + 64 * 1024 * 1024:
        raise ValueError("目标磁盘可用空间不足（需额外保留 64 MB）")

    with tempfile.TemporaryDirectory(prefix="trailsnap-db-prep-") as local_prep_dir:
        if stage_progress:
            stage_progress("database")
        files, prepared_databases = _prepare_local_databases(
            source, logical_source, target, files, Path(local_prep_dir), checkpoint
        )
        required = sum(
            os.stat(filesystem_path(prepared_databases.get(path.relative_to(source), path))).st_size
            for path in files
        )
        if shutil.disk_usage(target.parent).free < required + 64 * 1024 * 1024:
            raise ValueError("目标磁盘可用空间不足（需额外保留 64 MB）")

        staging = Path(tempfile.mkdtemp(prefix=".trailsnap-migration-", dir=target.parent))
        if staging_callback:
            staging_callback(staging)
        processed = 0
        total_work_bytes = max(required * 2, 1)

        def copied_chunk(size: int) -> None:
            nonlocal processed
            if checkpoint:
                checkpoint()
            processed += size
            if byte_progress:
                byte_progress(processed, total_work_bytes)

        def digest_checked(stream) -> bytes:
            digest = hashlib.sha256()
            while chunk := stream.read(CHUNK_SIZE):
                copied_chunk(len(chunk))
                digest.update(chunk)
            return digest.digest()

        try:
            if stage_progress:
                stage_progress("copying")
            for directory in directories:
                Path(filesystem_path(staging / directory.relative_to(source))).mkdir(parents=True, exist_ok=True)
            for index, path in enumerate(files, 1):
                rel = path.relative_to(source)
                actual_source = prepared_databases.get(rel, path)
                copied = staging / rel
                if not directories:
                    Path(filesystem_path(copied.parent)).mkdir(parents=True, exist_ok=True)
                else:
                    Path(filesystem_path(copied.parent)).mkdir(parents=True, exist_ok=True)
                src_fs = filesystem_path(actual_source)
                dst_fs = filesystem_path(copied)
                if checkpoint or byte_progress:
                    source_digest = hashlib.sha256()
                    with open(src_fs, "rb") as source_file, open(dst_fs, "wb") as target_file:
                        while chunk := source_file.read(CHUNK_SIZE):
                            copied_chunk(len(chunk))
                            source_digest.update(chunk)
                            target_file.write(chunk)
                        target_file.flush()
                        os.fsync(target_file.fileno())
                    _safe_copystat(filesystem_path(path), dst_fs)
                    with open(dst_fs, "rb") as target_file:
                        if source_digest.digest() != digest_checked(target_file):
                            raise ValueError(f"复制文件校验失败：{path}")
                else:
                    with open(src_fs, "rb") as source_file, open(dst_fs, "wb") as target_file:
                        while chunk := source_file.read(CHUNK_SIZE):
                            target_file.write(chunk)
                        target_file.flush()
                        os.fsync(target_file.fileno())
                    _safe_copystat(filesystem_path(path), dst_fs)
                    with open(src_fs, "rb") as source_file, open(dst_fs, "rb") as target_file:
                        if hashlib.file_digest(source_file, "sha256").digest() != hashlib.file_digest(target_file, "sha256").digest():
                            raise ValueError(f"复制文件校验失败：{path}")
                if progress:
                    progress(index, len(files))
            # JSON configuration may contain local model paths and per-user settings.
            configs = [staging / "ai-config.json", *staging.glob("data/**/config/*.json"), *staging.glob("data/*config*.json")]
            for config in configs:
                if not config.is_file():
                    continue
                value = json.loads(config.read_text(encoding="utf-8"))
                rewritten = rebase_value(rebase_value(value, logical_source, target), source, target)
                if rewritten != value:
                    config.write_text(json.dumps(rewritten, ensure_ascii=False, indent=2), encoding="utf-8")
            if stage_progress:
                stage_progress("publishing")
            (staging / MARKER).write_text(json.dumps(completed, ensure_ascii=False), encoding="utf-8")
            if target.exists():
                target.rmdir()  # Fails safely if another process put files here.
            publish_directory(staging, target)
        finally:
            if staging.exists():
                remove_staging_directory(staging)
