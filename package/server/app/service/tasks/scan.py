from app.service.task_strategy import BaseTaskStrategy, TaskStrategyFactory
from app.db.models.task import TaskType, DEFAULT_PRIORITIES
from typing import Any, Callable, List, Dict, Set, Optional
import asyncio
import logging
import os
import re
import concurrent.futures
from functools import lru_cache
from sqlalchemy.orm import Session
from sqlalchemy import or_

from app.db.models.task import Task, TaskStatus
from app.db.models.photo import Photo, FileType
from app.db.models.index_log import IndexLog
from app.db.models.user import User
from app.core.config_manager import config_manager
from app.service.live_photo import live_photo_service
from app.utils.image_loading import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from app.service.disk_budget import disk_budget, media_io
from app.service.gallery_availability import directory_identity, gallery_mounts, mount_inventory, unavailable_mounts


async def _warm_paths(paths, resolve: Callable[[str], str], worker=None):
    """Resolve remote paths off the event loop, with cancellation between batches."""
    def warm(batch):
        for path in batch:
            resolve(path)

    total = len(paths)
    for offset in range(0, total, 1000):
        if worker is not None:
            worker.scan_status['message'] = f"正在核对图库路径 {offset}/{total}"
            if offset % 10000 == 0:
                logging.info("Checking gallery paths: %d/%d", offset, total)
        await asyncio.to_thread(warm, paths[offset:offset + 1000])
    if worker is not None:
        worker.scan_status['message'] = f"已核对图库路径 {total}/{total}"
        logging.info("Checked gallery paths: %d/%d", total, total)


def _within_roots(path: str, roots: List[str]) -> bool:
    """Containment of already canonical keys; no filesystem access."""
    for root in roots:
        if os.path.splitdrive(root)[0] != os.path.splitdrive(path)[0]:
            continue
        try:
            if os.path.commonpath([root, path]) == root:
                return True
        except ValueError:
            continue
    return False


def _scan_filter(roots: List[str], resolve: Callable[[str], str]) -> Callable[[str], bool]:
    root_keys = [resolve(root) for root in roots]

    @lru_cache(maxsize=None)
    def in_scope(key):
        return _within_roots(key, root_keys)

    return lambda path: in_scope(resolve(path))


def _compile_folder_patterns(patterns: Optional[List[str]]) -> List[re.Pattern]:
    """Compile valid folder-name exclusion patterns (regex)."""
    compiled = []
    for p in patterns or []:
        if not p:
            continue
        try:
            compiled.append(re.compile(p))
        except re.error:
            pass  # Ignore invalid regex
    return compiled

def _is_folder_excluded(name: str, compiled_patterns: List[re.Pattern]) -> bool:
    """Return True if a folder name matches any compiled exclusion pattern."""
    if not compiled_patterns:
        return False
    for cp in compiled_patterns:
        if cp.search(name):
            return True
    return False

@media_io('path')
def scan_directory_recursive(path: str, exts: Set[str], filter_settings: Optional[Dict] = None, exclude_folder_patterns: Optional[List[re.Pattern]] = None, *, recursive: bool = True, strict: bool = False, skip_mounts: frozenset[str] = frozenset()) -> Set[str]:
    found = set()
    try:
        with os.scandir(path) as it:
            for entry in it:
                if skip_mounts and os.path.normcase(entry.path) in skip_mounts:
                    continue
                if entry.is_file(follow_symlinks=False):
                    if os.path.splitext(entry.name)[1].lower() in exts:
                        # Apply filters
                        if filter_settings and filter_settings.get('enable'):
                            # Filename patterns
                            patterns = filter_settings.get('filename_patterns', [])
                            should_skip = False
                            for pattern in patterns:
                                if not pattern:
                                    continue
                                try:
                                    if re.search(pattern, entry.name):
                                        should_skip = True
                                        break
                                except re.error:
                                    pass # Ignore invalid regex

                            if should_skip:
                                continue

                            # File size
                            min_size = filter_settings.get('min_size_kb', 0) * 1024
                            if min_size > 0 and entry.stat().st_size < min_size:
                                continue

                        found.add(entry.path)
                elif recursive and entry.is_dir(follow_symlinks=False):
                    # Skip excluded folders (e.g. NAS @eaDir / #recycle) regardless of filter enable
                    if _is_folder_excluded(entry.name, exclude_folder_patterns or []):
                        continue
                    found.update(scan_directory_recursive(entry.path, exts, filter_settings, exclude_folder_patterns,
                                                          strict=strict, skip_mounts=skip_mounts))
    except OSError:
        from app.service.storage_paths import portable_enabled
        if strict or portable_enabled():
            raise
        pass
    return found

@TaskStrategyFactory.register(TaskType.SCAN_FOLDER)
class ScanFolderStrategy(BaseTaskStrategy):
    @property
    def timeout(self) -> int:
        # A whole network library can take longer than the default five minutes
        # even when the share is responding and every batch is making progress.
        return 60 * 60

    @property
    def task_category(self) -> str:
        return 'IO'

    async def process(self, worker, task: Task, db: Session):
        worker.scan_status['message'] = "Scanning folders..."
        scan_roots = task.payload.get('scan_roots')
        user_id = task.payload.get('user_id') or getattr(task, 'owner_id', None)

        users_to_process = []
        if user_id:
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                users_to_process.append((user, scan_roots))
        else:
            all_users = db.query(User).all()
            for user in all_users:
                users_to_process.append((user, scan_roots))

        total_new = 0
        total_deleted = 0
        skipped_roots = []

        for user, specific_roots in users_to_process:
            scan_options = {}
            roots = specific_roots
            if not roots:
                config = config_manager.get_user_config(user.id, db)
                roots = config.storage.external_directories
            
            if task.payload.get('reconcile'):
                # Always use the current DB configuration for a full scan,
                # including an empty list (which still needs orphan cleanup).
                from app.service.gallery_sync import active_removal_roots, lock_user, external_roots, managed_roots, path_key, owned_path_tasks, cancel_path_tasks, delete_index
                key = lru_cache(maxsize=None)(path_key)
                paths = [path for (path,) in db.query(Photo.file_path).filter(Photo.owner_id == user.id).all()]
                paths.extend(path for (path,) in owned_path_tasks(db, user.id).with_entities(
                    Task.payload['file_path'].as_string()).all() if path)
                db.commit()
                await _warm_paths(paths, key, worker)
                del paths
                scan_options['resolve'] = key
                user = lock_user(db, user.id)
                roots = external_roots(user)
                allowed_keys = [key(root) for root in roots + managed_roots(user)]
                cancel_path_tasks(db, user.id, lambda path: not _within_roots(key(path), allowed_keys))
                cleanup_keys = allowed_keys + active_removal_roots(db, user.id)
                orphaned = [p for p in db.query(Photo).filter(Photo.owner_id == user.id).all()
                            if not _within_roots(key(p.file_path), cleanup_keys)]
                total_deleted += delete_index(db, user.id, orphaned)
                db.commit()
            if not roots:
                continue
            
            watch_scopes = task.payload.get('watch_scopes')
            if task.payload.get('import_only'):
                scan_options['import_only'] = True
            elif watch_scopes:
                guards = task.payload.get('watch_guards') or {}
                scopes = {path: {**scope, **guards.get(scope['root'], {})} for path, scope in watch_scopes.items()}
                scan_options['watch_scopes'] = scopes
            res = await self._scan_for_user(worker, db, user, roots, **scan_options)
            total_new += res.get('new_files', 0)
            total_deleted += res.get('deleted_files', 0)
            skipped_roots.extend(res.get('skipped_roots', []))

        result = {'new_files': total_new, 'deleted_files': total_deleted}
        if skipped_roots:
            result['skipped_roots'] = skipped_roots
            worker.scan_status['message'] = f'扫描完成，{len(skipped_roots)} 个目录不可读取，已保留其照片记录'
        return result

    async def _scan_for_user(self, worker, db: Session, user: User, scan_roots: List[str], *,
                             watch_scopes=None, import_only=False, resolve=None) -> Dict[str, Any]:
        from app.service.gallery_sync import external_roots, lock_user, path_key as canonical_path, cancel_path_tasks
        path_key = resolve or lru_cache(maxsize=None)(canonical_path)
        def contains(root, path):
            root, path = path_key(root), path_key(path)
            try:
                return os.path.commonpath([root, path]) == root
            except ValueError:
                return False
        EXTS = set(IMAGE_EXTENSIONS + VIDEO_EXTENSIONS)
        loop = asyncio.get_running_loop()
        logging.info(f"Scanning roots for user {user.id}: {scan_roots}")

        # Read filter from merged config so defaults (e.g. excluded NAS folders) always apply
        merged_config = config_manager.get_user_config(user.id, db)
        filter_config = merged_config.filter.model_dump()
        exclude_folder_patterns = _compile_folder_patterns(filter_config.get('exclude_folders'))

        @lru_cache(maxsize=None)
        def watch_scope_error(root, expected_identity):
            try:
                if directory_identity(root) != expected_identity:
                    return 'registered gallery filesystem changed'
            except OSError as error:
                return str(error)

        def check_watch_scope(scope):
            reason = watch_scope_error(scope['root'], tuple(scope['identity']))
            if reason is not None:
                raise OSError(reason)

        def inspect_mounts(inventory, skipped, before=None, previous_identities=None):
            observed = {}
            unavailable = set()
            identities = {}
            for scope in (watch_scopes or {}).values():
                root = scope['root']
                if root in observed:
                    continue
                current = gallery_mounts(root, inventory)
                expected = {**((before or {}).get(root, {})), **(scope.get('mounts') or {})}
                unavailable.update(unavailable_mounts(root, expected, inventory))
                observed[root] = current
                root_key = path_key(root)
                # A newly mounted child may hide indexed files underneath it.
                # Wait for the watcher to record the new mount before reconciling it.
                unavailable.update(
                    mount for mount in current.keys() - (scope.get('mounts') or {})
                    if mount != root_key and _within_roots(mount, [root_key])
                )
                for mount in current:
                    if mount == root_key or mount in identities or mount in unavailable:
                        continue
                    if not _within_roots(mount, [root_key]):
                        continue
                    try:
                        identities[mount] = directory_identity(mount)
                    except OSError:
                        unavailable.add(mount)
                    else:
                        if mount in (previous_identities or {}) and identities[mount] != previous_identities[mount]:
                            unavailable.add(mount)
            for path in sorted(unavailable):
                if not any(item['path'] == path for item in skipped):
                    reason = 'registered gallery mount is unavailable'
                    logging.warning('Gallery scan skipped %s: %s', path, reason)
                    skipped.append({'path': path, 'reason': reason})
            return observed, identities, frozenset(unavailable)

        def parallel_scan_wrapper():
            found_files = set()
            readable = []
            skipped = []
            observed_mounts, mount_identities, offline_mounts = inspect_mounts(
                mount_inventory() if watch_scopes else {}, skipped,
            )
            roots = sorted(set(os.path.abspath(root) for root in scan_roots), key=len)
            unique_roots = []
            for root in roots:
                normalized = os.path.normcase(root)
                if not any(normalized == os.path.normcase(parent) or normalized.startswith(os.path.normcase(parent).rstrip(os.sep) + os.sep) for parent in unique_roots):
                    unique_roots.append(root)
            for root in unique_roots:
                try:
                    scope = (watch_scopes or {}).get(root)
                    if scope:
                        check_watch_scope(scope)
                        relative = os.path.relpath(root, scope['root'])
                        if relative != '.' and any(_is_folder_excluded(part, exclude_folder_patterns)
                                                   for part in relative.split(os.sep)):
                            continue
                    if any(contains(mount, root) for mount in offline_mounts):
                        continue
                    root_key = path_key(root)
                    skipped_mount_paths = frozenset(
                        os.path.normcase(os.path.join(root, os.path.relpath(mount, root_key)))
                        for mount in offline_mounts if _within_roots(mount, [root_key])
                    )
                    # Treat a failed subtree as a failed root. Never diff an
                    # incomplete listing against DB records as if it were empty.
                    root_files = scan_directory_recursive(
                        root, EXTS, filter_config, exclude_folder_patterns, recursive=False,
                        strict=True, skip_mounts=skipped_mount_paths,
                    )
                    work_items = []
                    with os.scandir(root) as it:
                        for entry in it:
                            if skipped_mount_paths and os.path.normcase(entry.path) in skipped_mount_paths:
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                # Skip excluded folders at the top level too
                                if _is_folder_excluded(entry.name, exclude_folder_patterns):
                                    continue
                                work_items.append(entry.path)
                    with concurrent.futures.ThreadPoolExecutor(max_workers=disk_budget.limit) as executor:
                        futures = [executor.submit(scan_directory_recursive, item, EXTS, filter_config,
                                                   exclude_folder_patterns, strict=True, skip_mounts=skipped_mount_paths)
                                   for item in set(work_items)]
                        for future in concurrent.futures.as_completed(futures):
                            root_files.update(future.result())
                    found_files.update(root_files)
                    readable.append(root)
                except OSError as error:
                    logging.warning('Gallery scan skipped %s: %s', root, error)
                    skipped.append({'path': root, 'reason': str(error)})
            return found_files, readable, skipped, observed_mounts, mount_identities, offline_mounts

        files_on_disk, readable, skipped, observed_mounts, mount_identities, offline_mounts = (
            await loop.run_in_executor(None, parallel_scan_wrapper)
        )

        # Removal may happen while filesystem work runs. Revalidate before any
        # enqueue or deletion, and release the lock before more filesystem work.
        current_roots = external_roots(user)
        scan_roots = [root for root in readable if any(contains(allowed, root) for allowed in current_roots)]
        if not scan_roots:
            db.commit()
            return {'new_files': 0, 'deleted_files': 0, 'skipped_roots': skipped}

        # Keep SQLAlchemy on the owning thread. One scan-local cache covers both
        # disk and database spellings, including aliases and Live Photo pairs.
        rows = db.query(Photo.file_path, Photo.file_type).filter(Photo.owner_id == user.id).all()
        db.commit()
        await _warm_paths(list(files_on_disk.union(row[0] for row in rows)), path_key, worker)

        def match_paths():
            in_scope = _scan_filter(scan_roots, path_key)
            matched = {path for path in files_on_disk if in_scope(path)}
            existing, live = self._get_existing_files(rows, in_scope)
            return matched, existing, live, {path_key(path) for path in existing}

        files_on_disk, existing_files, live_photo_to_add, existing_keys = await asyncio.to_thread(match_paths)
        del rows
        
        # Determine new and deleted
        disk_keys = {path_key(path) for path in files_on_disk}
        new_files = {path for path in files_on_disk if path_key(path) not in existing_keys}
        if import_only:
            # A readable mount placeholder can look like a complete listing.
            # A cold-start scan can import new paths without reconciling missing ones.
            await self._create_tasks_for_new_files(str(user.id), new_files, loop, db, resolve=path_key)
            worker.scan_status['total_files'] += len(new_files)
            result = {'new_files': len(new_files), 'deleted_files': 0}
            if skipped:
                result['skipped_roots'] = skipped
            return result

        deleted_files = {path for path in existing_files if path_key(path) not in disk_keys}

        live_stems = {}
        for lp in live_photo_to_add:
            live_stems.setdefault(os.path.splitext(lp)[0].lower(), []).append(lp)
        for lp in live_photo_to_add:
            if len(live_stems[os.path.splitext(lp)[0].lower()]) > 1:
                # Both halves are already listed (e.g. iPhone JPG + MOV): do
                # not guess the companion from the extension.
                new_files.add(lp)
                deleted_files.add(lp)
                continue
            if lp.endswith('.jpg'):
                deleted_files.add(lp[:-3] + 'mp4')
                new_files.add(lp[:-3] + 'mp4')
            elif lp.endswith('.mp4'):
                deleted_files.add(lp[:-3] + 'jpg')
                new_files.add(lp[:-3] + 'jpg')
            if lp.endswith('.HEIC'):
                deleted_files.add(lp[:-4] + 'MOV')
                new_files.add(lp[:-4] + 'MOV')
            elif lp.endswith('.MOV'):
                deleted_files.add(lp[:-3] + 'HEIC')
                new_files.add(lp[:-3] + 'HEIC')
            new_files.add(lp)
            deleted_files.add(lp)

        # Warm canonical keys outside the write transaction, then revalidate
        # roots under lock. Enumeration and path resolution must not block writes.
        cached_key = path_key
        file_path_col = Task.payload['file_path'].as_string()
        pending_paths = db.query(file_path_col).filter(
            file_path_col.isnot(None),
            or_(Task.owner_id == user.id, Task.payload['user_id'].as_string() == str(user.id)),
            Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING, TaskStatus.FAILED]),
        ).all()
        db.commit()
        await _warm_paths([path for (path,) in pending_paths if path], cached_key)
        unverified = set()
        if watch_scopes:
            # Probe once per registered root and outside the DB write lock.
            watch_scope_error.cache_clear()
            _, _, still_offline = inspect_mounts(mount_inventory(), skipped, observed_mounts, mount_identities)
            offline_mounts |= still_offline
            unverified = {
                path for scope in watch_scopes.values() if scope
                for path in scope.get('unverified', [])
            }
            online = []
            for root in scan_roots:
                scope = watch_scopes.get(root)
                try:
                    if scope:
                        check_watch_scope(scope)
                except OSError as error:
                    logging.warning('Gallery scan skipped %s: %s', root, error)
                    skipped.append({'path': root, 'reason': str(error)})
                else:
                    online.append(root)
            scan_roots = online

        def mount_is_available(path):
            return not _within_roots(cached_key(path), offline_mounts)

        user = lock_user(db, user.id)
        allowed_roots = [canonical_path(root) for root in external_roots(user)]
        def still_allowed(path):
            return _within_roots(cached_key(path), allowed_roots)

        if watch_scopes:
            scan_roots = [
                root for root in scan_roots
                if root not in watch_scopes or path_key(watch_scopes[root]['root']) in allowed_roots
            ]
            online_keys = [cached_key(root) for root in scan_roots]
            new_files = {path for path in new_files if _within_roots(cached_key(path), online_keys)
                         and mount_is_available(path)}
            # Tasks persisted by an older server have no mount evidence.
            if any('mounts' not in scope for scope in watch_scopes.values()):
                unverified.update(existing_keys)
            deleted_files = {path for path in deleted_files if _within_roots(cached_key(path), online_keys)
                             and cached_key(path) not in unverified and mount_is_available(path)}
        new_files = {path for path in new_files if still_allowed(path)}

        logging.info(f"Scan result for user {user.id}: {len(new_files)} new, {len(deleted_files)} deleted")
        worker.scan_status['message'] = f"Found {len(new_files)} new, {len(deleted_files)} deleted"
        worker.scan_status['total_files'] += len(new_files)

        # Cancel pending imports for missing/filtered files before releasing the
        # DB lock; completion also rechecks the filesystem and configured roots.
        scan_root_keys = [path_key(root) for root in scan_roots]
        cancel_path_tasks(db, user.id, lambda path: _within_roots(cached_key(path), scan_root_keys)
                          and cached_key(path) not in disk_keys and cached_key(path) not in unverified
                          and mount_is_available(path))
        db.commit()
        self._handle_deleted_files(str(user.id), deleted_files, db, worker)
        await self._create_tasks_for_new_files(str(user.id), new_files, loop, db, resolve=path_key)

        result = {'new_files': len(new_files), 'deleted_files': len(deleted_files)}
        if skipped:
            result['skipped_roots'] = skipped
        return result

    def _get_existing_files(self, rows, in_scope: Callable[[str], bool]) -> tuple[Set[str], Set[str]]:
        existing_files = set()
        live_photo_to_add = set()
        loose_jpgs = {}
        loose_movs = {}

        for p in rows:
            if not in_scope(p[0]):
                continue
            file_path = os.path.normpath(p[0]).lower()
            if p[1] == FileType.live_photo:
                if file_path.endswith('.jpg'):
                    existing_files.add(p[0][:-3] + 'mp4')
                    # iPhone JPG + MOV Live Photo: the clip sits beside the image.
                    for video_ext in ('.MOV', '.mov'):
                        sibling = os.path.splitext(p[0])[0] + video_ext
                        if os.path.exists(sibling):
                            existing_files.add(sibling)
                            break
                elif file_path.endswith('.heic'):
                    existing_files.add(p[0][:-4] + 'MOV')
            elif file_path.endswith('.jpg') and (p[0][:-3] + 'mp4' in existing_files):
                live_photo_to_add.add(p[0])
            elif file_path.endswith('.heic') and (p[0][:-4] + 'MOV' in existing_files):
                live_photo_to_add.add(p[0])
            elif file_path.endswith('.mp4') and (p[0][:-3] + 'jpg' in existing_files):
                live_photo_to_add.add(p[0])
            elif file_path.endswith('.mov') and (p[0][:-3] + 'HEIC' in existing_files):
                live_photo_to_add.add(p[0])
            if p[1] != FileType.live_photo:
                stem, ext = os.path.splitext(file_path)
                if ext in ('.jpg', '.jpeg'):
                    loose_jpgs[stem] = p[0]
                elif ext == '.mov':
                    loose_movs[stem] = p[0]
            existing_files.add(p[0])

        # iPhone JPG + MOV Live Photos imported as a separate image and video:
        # re-import both as one live photo when their Apple ContentIdentifier
        # matches (the same check the import uses, so this cannot loop).
        from app.service.live_photo.apple_cid import image_content_identifier, video_content_identifier
        for stem, image_path in loose_jpgs.items():
            video_path = loose_movs.get(stem)
            if not video_path or image_path in live_photo_to_add or video_path in live_photo_to_add:
                continue
            cid = image_content_identifier(image_path)
            if cid and cid == video_content_identifier(video_path):
                live_photo_to_add.add(image_path)
                live_photo_to_add.add(video_path)

        return existing_files, live_photo_to_add

    async def _create_tasks_for_new_files(self, user_id: str, new_files: Set[str], loop: asyncio.AbstractEventLoop, db: Session, *, resolve=None):
        new_tasks = []
        grouped_files = {}
        for fp in new_files:
            dirname, basename = os.path.split(fp)
            name, ext = os.path.splitext(basename)
            key = (dirname, name)
            if key not in grouped_files:
                grouped_files[key] = {}
            grouped_files[key][ext.lower()] = fp

        processed_paths = set()
        for key, files in grouped_files.items():
            image_path = None
            video_path = None

            if '.heic' in files:
                image_path = files['.heic']
            elif '.heif' in files:
                image_path = files['.heif']
            elif '.jpg' in files:
                image_path = files['.jpg']
            elif '.jpeg' in files:
                image_path = files['.jpeg']

            if '.mov' in files:
                video_path = files['.mov']
            elif '.mp4' in files:
                video_path = files['.mp4']

            is_live = False
            final_video_path = None

            try:
                if image_path and video_path:
                     @media_io('img')
                     def check_live_pair(img, vid):
                         return live_photo_service.is_live_pair(img, vid)

                     if await loop.run_in_executor(None, check_live_pair, image_path, video_path):
                         is_live = True
                         final_video_path = video_path

            except Exception as e:
                logging.error(f"Error checking live photo for {image_path}: {e}")

            if is_live:
                new_tasks.append(Task(
                    type=TaskType.PROCESS_BASIC,
                    payload={
                        'file_path': image_path,
                        'live_photo_video_path': final_video_path,
                        'is_live_photo': True,
                        'user_id': user_id
                    },
                    priority=DEFAULT_PRIORITIES[TaskType.PROCESS_BASIC],
                    status=TaskStatus.PENDING
                ))
                processed_paths.add(image_path)
                if final_video_path:
                    processed_paths.add(final_video_path)

            for ext, fp in files.items():
                if fp not in processed_paths:
                    new_tasks.append(Task(
                        type=TaskType.PROCESS_BASIC,
                        payload={'file_path': fp, 'user_id': user_id},
                        priority=DEFAULT_PRIORITIES[TaskType.PROCESS_BASIC],
                        status=TaskStatus.PENDING
                    ))
                    processed_paths.add(fp)

        if new_tasks:
            from app.service.gallery_sync import lock_user, external_roots, path_key, owned_path_tasks
            # Resolve filesystem aliases once, before acquiring SQLite's writer
            # lock. Canonical keys make simultaneous scans use the same identity.
            resolve = resolve or lru_cache(maxsize=None)(path_key)
            existing = [row[0] for row in db.query(Photo.file_path).filter(Photo.owner_id == user_id).all()]
            existing.extend(row[0] for row in owned_path_tasks(db, user_id).filter(
                Task.type == TaskType.PROCESS_BASIC,
                Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING, TaskStatus.FAILED]),
            ).with_entities(Task.payload['file_path'].as_string()).all() if row[0])
            db.commit()
            await _warm_paths(existing, resolve)
            await _warm_paths([t.payload['file_path'] for t in new_tasks], resolve)
            known = {resolve(path) for path in existing}
            canonical = {t.payload['file_path']: resolve(t.payload['file_path']) for t in new_tasks}
            chunk_size = 500
            for i in range(0, len(new_tasks), chunk_size):
                chunk = new_tasks[i:i + chunk_size]
                candidates = {canonical[t.payload['file_path']] for t in chunk} - known
                if not candidates:
                    continue
                user = lock_user(db, user_id)
                # Only roots (a handful), never every file, touch the filesystem
                # under the lock. Re-read configuration to respect removals.
                roots = [path_key(root) for root in external_roots(user)]
                def allowed(path):
                    return _within_roots(path, roots)
                # Check only this batch, including legacy owner-in-payload rows.
                raw_paths = [t.payload['file_path'] for t in chunk]
                known.update(row[1] or canonical.get(row[0], row[0]) for row in owned_path_tasks(db, user_id).filter(
                    Task.type == TaskType.PROCESS_BASIC,
                    Task.status.in_([TaskStatus.PENDING, TaskStatus.PROCESSING, TaskStatus.FAILED]),
                    or_(Task.payload['scan_path_key'].as_string().in_(candidates),
                        Task.payload['file_path'].as_string().in_(raw_paths + list(candidates))),
                ).with_entities(Task.payload['file_path'].as_string(), Task.payload['scan_path_key'].as_string()).all())
                known.update(canonical.get(row[0], row[0]) for row in db.query(Photo.file_path).filter(
                    Photo.owner_id == user.id, Photo.file_path.in_(raw_paths + list(candidates))).all())
                accepted = []
                for task in chunk:
                    path = canonical[task.payload['file_path']]
                    if path not in known and allowed(path):
                        task.owner_id = user.id
                        task.payload = dict(task.payload, scan_path_key=path, external_scan=True)
                        accepted.append(task)
                        known.add(path)
                db.bulk_save_objects(accepted)
                db.commit()

    def _handle_deleted_files(self, user_id: str, deleted_files: Set[str], db: Session, worker):
        if not deleted_files:
            return
            
        deleted_list = list(deleted_files)
        chunk_size = 500
        for i in range(0, len(deleted_list), chunk_size):
            chunk = deleted_list[i:i+chunk_size]
            photos_to_delete = db.query(Photo).filter(Photo.owner_id == user_id, Photo.file_path.in_(chunk)).all()
            photo_ids_to_delete = []
            for ph in photos_to_delete:
                photo_ids_to_delete.append(ph.id)
                db.add(IndexLog(action='deleted', file_path=ph.file_path, photo_id=ph.id, owner_id=user_id))
        
            if photo_ids_to_delete:
                from app.crud.photo import batch_delete_photos_db
                batch_delete_photos_db(db, photo_ids_to_delete, is_delete_file=False, user_id=user_id)
            
            db.commit()
            worker.scan_status['deleted'] += len(photos_to_delete)

def release_resources():
    pass
