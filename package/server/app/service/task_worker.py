import os
import asyncio
import logging
import concurrent.futures
import json
import time
from re import S
from typing import List, Dict, Set, Any, Tuple
from uuid import UUID
from datetime import datetime, timedelta
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.db.models.task import (
    Task,
    TaskType,
    TaskStatus,
    DEFAULT_PRIORITIES,
    INTERACTIVE_TASK_PRIORITY,
)
from app.db.models.system import SystemState
from app.core.system_config import _available_cpu_cores, resolve_concurrency_level, system_config
from app.crud.task import DEFAULT_SCAN_STATUS
from app.crud import task as crud_task

from app.service.task_strategy import TaskStrategyFactory
from app.service.ai_model_state import (
    AI_SERVICE_RETRY_PREFIX,
    INFERENCE_TIMEOUT_PREFIX,
    WAIT_PREFIX,
    inference_timeout_error,
    inference_timeout_message,
    is_payload_limit_error,
)
from app.service.adaptive_limiter import AdaptiveResourceLimiter
from app.service.task_runtime import await_owned
from app.service.disk_budget import disk_budget
# Import tasks to register strategies
from app.service.tasks import thumbnail, metadata, album, scan, face, face_cluster, ocr, classification, image_embedding, image_score, visual_description, basic, duplicate, similar, tickets, organize, rename, time_from_filename, emotion, chapter_discovery, journey
from app.service.tasks import clip_classification
from app.service.tasks import daily_frame, gallery_removal, panorama
from app.service.tasks.ci_limit import is_ci

MAX_EXTERNAL_VISUAL_REQUESTS = 16

class CompletionContext:
    """Stage callback counters until the completion transaction commits."""
    def __init__(self, worker):
        self.worker = worker
        self.before = dict(worker.scan_status)
        self.scan_status = dict(self.before)

    def __getattr__(self, name):
        return getattr(self.worker, name)

    def apply(self):
        for key, value in self.scan_status.items():
            previous = self.before.get(key, 0)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                self.worker.scan_status[key] = self.worker.scan_status.get(key, 0) + value - previous
            elif value != self.before.get(key):
                self.worker.scan_status[key] = value

class TaskQueueManager:
    def __init__(self):
        # Priority queue structure: (priority, counter, batch)
        # We use a counter to prevent comparing dicts when priorities are equal
        self.queues = {
            'CPU': asyncio.PriorityQueue(),
            'IO': asyncio.PriorityQueue(),
            'AI': asyncio.PriorityQueue()
        }
        import itertools
        self._counters = {
            'CPU': itertools.count(),
            'IO': itertools.count(),
            'AI': itertools.count()
        }
        self._item_counts = {category: 0 for category in self.queues}

    async def put_batch(self, category: str, batch: List[Dict], priority: int = 1):
        if category in self.queues:
            # priority is inverted because PriorityQueue retrieves lowest first
            count = next(self._counters[category])
            await self.queues[category].put((-priority, count, batch))
            self._item_counts[category] += len(batch)

    async def get_batch(self, category: str) -> List[Dict]:
        if category in self.queues:
            item = await self.queues[category].get()
            self._item_counts[category] = max(0, self._item_counts[category] - len(item[2]))
            return item[2]
        return []

    def qsize(self, category: str) -> int:
        if category in self.queues:
            return self.queues[category].qsize()
        return 0

    async def get_available_ai_batch(self, available) -> List[Dict]:
        queue = self.queues['AI']
        while True:
            # Resource saturation must never allow a lower-priority model to
            # overtake the head. The producer admits only one AI type per phase.
            if not queue.empty():
                item = queue.get_nowait()
                if available(item[2]):
                    self._item_counts['AI'] -= len(item[2])
                    return item[2]
                queue.put_nowait(item)
                queue.task_done()
            await asyncio.sleep(0.05)

    def item_count(self, category: str) -> int:
        return self._item_counts.get(category, 0)

    def get_lowest_priority(self, category: str) -> int:
        if category in self.queues and self.queues[category]._queue:
            try:
                # Elements are (-priority, count, batch)
                # max(-priority) gives the lowest priority
                return -max(item[0] for item in self.queues[category]._queue)
            except ValueError:
                pass
        return -9999

    def task_done(self, category: str):
        if category in self.queues:
            self.queues[category].task_done()

    def drain_queued(self, category: str) -> List[Dict]:
        """Withdraw only queued batches, on the owning event loop."""
        queue = self.queues[category]
        tasks = []
        while not queue.empty():
            _, _, batch = queue.get_nowait()
            tasks.extend(batch)
            self._item_counts[category] -= len(batch)
            queue.task_done()
        return tasks


def get_chunk_size(task_type):
    level = resolve_concurrency_level(system_config.config.task.concurrency_level)
    chunk_size = 8 if level == 'high' else 4
    if task_type == TaskType.VISUAL_DESCRIPTION:
        chunk_size = 1
    elif task_type == TaskType.OCR or task_type == TaskType.RECOGNIZE_TICKET:
        chunk_size = 2 if level == 'high' else 1
    elif task_type == TaskType.RECOGNIZE_FACE:
        # AI 侧每张图独立线程推理（ONNX 默认线程池吃满物理核），
        # 批内并发是吞吐主通道；小批会闲置 CPU（4 张实测只有 8 张的 ~1/3）。
        chunk_size = 8 if level == 'high' else 4
    elif task_type == TaskType.CLUSTER_FACES:
        # One whole-library pass per batch. Batching several owners together
        # would serialise their clustering inside a single timeout window.
        chunk_size = 1
    elif task_type == TaskType.DISCOVER_CHAPTERS:
        chunk_size = 1
    elif task_type == TaskType.PROCESS_BASIC:
        chunk_size = 4
    elif task_type == TaskType.EXTRACT_METADATA:
        chunk_size = 16
    elif task_type == TaskType.CLASSIFY_IMAGE:
        chunk_size = 8
    elif task_type in (TaskType.CLASSIFY_IMAGE_CLIP, TaskType.IMAGE_SCORE):
        chunk_size = 256
    elif task_type == TaskType.IMAGE_EMBEDDING:
        chunk_size = 8
    return chunk_size


class TaskWorker:
    """
    Task Consumer / Worker (Runs in Background Process)
    Responsible for:
    1. Monitoring task queue
    2. Executing tasks
    3. Managing resources (pools)
    4. Updating system status
    """
    _instance = None

    @property
    def CPU_TASKS(self):
        return TaskStrategyFactory.get_tasks_by_category('CPU')

    @property
    def IO_TASKS(self):
        return TaskStrategyFactory.get_tasks_by_category('IO')

    @property
    def AI_TASKS(self):
        return TaskStrategyFactory.get_tasks_by_category('AI')

    def __init__(self):
        self.running = False
        self.worker_task = None
        self.result_task = None
        self.cpu_consumer_task = None
        self.io_consumer_task = None
        self.ai_consumer_task = None
        self.process_pool = None
        self.thread_pool = None
        self.batch_pool = None
        self.result_queue = asyncio.Queue(maxsize=256)
        self._pending_results = []
        self._flushing_results = False
        self._wake_event = asyncio.Event()
        self._loop = None
        self.queue_manager = TaskQueueManager()
        self.scan_status = DEFAULT_SCAN_STATUS.copy()

        # Will be initialized in _sync_system_state_if_needed
        self.paused_categories = set()
        self.fast_mode = False

        # Maintain a map of Future/Task -> TaskType to track running tasks
        self.active_task_map: Dict[asyncio.Future, TaskType] = {}
        self.last_active_time: Dict[TaskType, datetime] = {}
        # Multiprocessing queue back to the API process for SSE events
        self.event_queue = None
        # Rows remain PENDING while prefetched. This in-memory reservation set
        # prevents the producer from selecting the same row twice.
        self.reserved_task_ids: Set[UUID] = set()
        self.ai_phase_type = None
        self.ai_phase_yield_requested = False
        self.resource_limiters: Dict[str, AdaptiveResourceLimiter] = {}
        self.adaptive_limits: Dict[str, int] = {}
        self.pressure_task = None
        self.import_priority_active = False
        self.system_pressure = {"cpu": 0.0, "memory": 0.0}
        self.accepting_tasks = True

    def wake(self):
        """Wake the producer from either the worker loop or a batch thread."""
        loop = getattr(self, '_loop', None)
        event = getattr(self, '_wake_event', None)
        if event is None:
            return
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass  # Shutdown can close the loop between the two operations.
        else:
            event.set()

    def set_event_queue(self, queue):
        self.event_queue = queue

    def _publish(self, event: str, data: Dict[str, Any]):
        if self.event_queue is None:
            return
        try:
            self.event_queue.put_nowait({'event': event, 'data': data})
        except Exception:
            # Queue full or closed; drop the event silently.
            pass

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = TaskWorker()
        return cls._instance

    def _save_system_state(self, key: str, value: Any):
        db = SessionLocal()
        try:
            state = db.query(SystemState).filter(SystemState.key == key).first()
            if not state:
                state = SystemState(key=key)
                db.add(state)

            if isinstance(value, (set, list, dict)):
                state.value = json.dumps(value, default=str)
            else:
                state.value = str(value)
            db.commit()
        except Exception as e:
            logging.error(f"Failed to save system state {key}: {e}")
        finally:
            db.close()

    def _load_system_state(self, key: str, default: Any = None):
        db = SessionLocal()
        try:
            state = db.query(SystemState).filter(SystemState.key == key).first()
            if state:
                try:
                    return json.loads(state.value)
                except:
                    return state.value
            return default
        except Exception as e:
            # logging.error(f"Failed to load system state {key}: {e}")
            return default
        finally:
            db.close()

    def _get_concurrency_settings(self):
        level = resolve_concurrency_level(system_config.config.task.concurrency_level)
        cpu_count = _available_cpu_cores()
        if level == "high":
            return {
                # Keep at least one logical core available to the API process.
                "process_pool": max(1, cpu_count - 1),
                "thread_pool": 16,
                "cpu_consumer": min(16, max(1, cpu_count - 1)),
                "io_consumer": 8,
                "ai_consumer": 8
            }
        elif level == "low":
            return {
                "process_pool": max(1, cpu_count // 4),
                "thread_pool": 4,
                "cpu_consumer": min(4, max(1, cpu_count // 4)),
                "io_consumer": 2,
                "ai_consumer": 2
            }
        else: # medium
            return {
                "process_pool": max(1, cpu_count // 2),
                "thread_pool": 8,
                "cpu_consumer": min(8, max(1, cpu_count // 2)),
                "io_consumer": 4,
                "ai_consumer": 5
            }

    def _get_resource_limits(self) -> Dict[str, int]:
        level = resolve_concurrency_level(system_config.config.task.concurrency_level)
        limits = {
            "classification": 1,
            "ocr": 1,
            "face": 1,
            # Own slot so clustering never competes with recognition. Kept at 1
            # on every level: the pass is single-threaded CPU work and running
            # several at once would starve the rest of the pipeline.
            "face_cluster": 1,
            "embedding": 1,
            "clip_classification": 1,
            "tickets": 1,
            "visual_llm": 1,
            "local_llm": 1,
            "cpu": self._get_concurrency_settings()["cpu_consumer"],
            "io": self._get_concurrency_settings()["io_consumer"],
        }
        if level == "medium":
            limits.update({"face": 2, "embedding": 2, "visual_llm": 2})
        elif level == "high":
            limits.update({
                "classification": 2,
                "ocr": 2,
                "face": 2,
                "embedding": 2,
                "tickets": 2,
                "visual_llm": 4,
            })
        return limits

    def _resource_limiter(self, resource_key: str) -> AdaptiveResourceLimiter:
        limiter = self.resource_limiters.get(resource_key)
        if limiter is None:
            if resource_key.startswith('external_visual:'):
                limiter = AdaptiveResourceLimiter(
                    resource_key, MAX_EXTERNAL_VISUAL_REQUESTS, MAX_EXTERNAL_VISUAL_REQUESTS
                )
            else:
                ceiling = self._get_resource_limits().get(resource_key, 1)
                limiter = self._make_resource_limiter(resource_key, ceiling, None)
            self.resource_limiters[resource_key] = limiter
        return limiter

    def _make_resource_limiter(
        self, resource_key: str, ceiling: int, persisted: Any
    ) -> AdaptiveResourceLimiter:
        task_config = system_config.config.task
        default_initial = max(1, (ceiling + 1) // 2)
        try:
            initial = int(persisted)
        except (TypeError, ValueError):
            initial = default_initial
        if not task_config.adaptive_concurrency:
            initial = ceiling
        return AdaptiveResourceLimiter(
            resource_key,
            initial_limit=initial,
            max_limit=ceiling,
            success_threshold=task_config.aimd_success_threshold,
            cooldown_seconds=task_config.aimd_cooldown_seconds,
            on_change=self._on_resource_limit_change,
        )

    def _on_resource_limit_change(
        self, resource_key: str, limit: int, reason: str
    ) -> None:
        self.adaptive_limits[resource_key] = limit
        self.wake()
        snapshot = dict(self.adaptive_limits)
        def persist():
            self._save_system_state("adaptive_resource_limits", snapshot)
            self._save_system_state("adaptive_resource_limits_updated_at", time.time())
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            persist()
        else:
            loop.create_task(asyncio.to_thread(persist))
        self._publish("task.concurrency", {
            "resource_key": resource_key,
            "limit": limit,
            "reason": reason,
        })
        logging.info(
            "Adaptive concurrency changed: resource=%s limit=%s reason=%s",
            resource_key, limit, reason,
        )

    def _import_cpu_floor(self) -> int:
        # Admission still bounds RAM/IO; protect a small import lane from AI
        # driven CPU pressure. Memory pressure always takes precedence.
        if self.system_pressure['memory'] >= system_config.config.task.memory_high_watermark:
            return 1
        return min(4, self._get_resource_limits()['cpu'])

    def _is_system_overloaded(self) -> bool:
        config = system_config.config.task
        return (
            self.system_pressure["cpu"] >= config.cpu_high_watermark
            or self.system_pressure["memory"] >= config.memory_high_watermark
        )

    async def _pressure_monitor_loop(self) -> None:
        try:
            import psutil

            psutil.cpu_percent(interval=None)
            while self.running:
                await asyncio.sleep(2)
                cpu = float(psutil.cpu_percent(interval=None))
                memory = float(psutil.virtual_memory().percent)
                # A short EMA avoids reacting to one noisy scheduler sample.
                self.system_pressure["cpu"] = (
                    self.system_pressure["cpu"] * 0.6 + cpu * 0.4
                )
                self.system_pressure["memory"] = (
                    self.system_pressure["memory"] * 0.6 + memory * 0.4
                )
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logging.warning("System pressure monitor stopped: %s", exc)

    def _prefetch_limit(self, category: str, task_type=None) -> int:
        if task_type == TaskType.VISUAL_DESCRIPTION:
            # Fill one wave at 16 external requests with eight images each.
            return 128
        settings = self._get_concurrency_settings()
        concurrency = settings[f"{category.lower()}_consumer"]
        if task_type is not None:
            strategy = TaskStrategyFactory.get_strategy(task_type)
            if strategy is not None:
                concurrency = min(concurrency, self._get_resource_limits().get(strategy.resource_key, 1))
            chunk_size = get_chunk_size(task_type)
        else:
            chunk_size = max((get_chunk_size(t) for t in TaskStrategyFactory.get_tasks_by_category(category)), default=1)
        # Two batches per admission slot, with a hard cap on queued row count.
        return min(512 if task_type in (TaskType.CLASSIFY_IMAGE_CLIP, TaskType.IMAGE_SCORE) else 128, max(2, concurrency * chunk_size * 2))

    def start(self):
        if self.running:
            return
        self.running = True
        self.accepting_tasks = True
        self._loop = asyncio.get_running_loop()
        self._wake_event = asyncio.Event()
        level = resolve_concurrency_level(system_config.config.task.concurrency_level)
        disk_budget.configure(system_config.config.task.disk_concurrency or {'low': 1, 'medium': 2, 'high': 4}[level])
        self._recover_unfinished_tasks()

        # Load fast_mode state
        self.fast_mode = self._load_system_state('fast_mode', False)
        settings = self._get_concurrency_settings()
        persisted_limits = self._load_system_state('adaptive_resource_limits', {})
        if not isinstance(persisted_limits, dict):
            persisted_limits = {}
        updated_at = self._load_system_state('adaptive_resource_limits_updated_at', 0)
        if not isinstance(updated_at, (int, float)) or not 0 <= time.time() - updated_at < 60:
            persisted_limits = {}
        self.adaptive_limits = {}
        self.resource_limiters = {
            key: self._make_resource_limiter(
                key, limit, persisted_limits.get(key)
            )
            for key, limit in self._get_resource_limits().items()
        }
        self.adaptive_limits = {
            key: limiter.current_limit
            for key, limiter in self.resource_limiters.items()
        }
        self.process_pool = concurrent.futures.ProcessPoolExecutor(max_workers=settings['process_pool'])
        self.thread_pool = concurrent.futures.ThreadPoolExecutor(max_workers=settings['thread_pool']) # More threads for IO
        self.batch_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=settings['cpu_consumer'] + settings['io_consumer'] + MAX_EXTERNAL_VISUAL_REQUESTS,
            thread_name_prefix='task-batch',
        )

        self.worker_task = asyncio.create_task(self.worker_loop())
        self.result_task = asyncio.create_task(self.result_loop())
        self.cpu_consumer_task = asyncio.create_task(self.consumer_loop('CPU'))
        self.io_consumer_task = asyncio.create_task(self.consumer_loop('IO'))
        self.ai_consumer_task = asyncio.create_task(self.consumer_loop('AI'))
        self.pressure_task = asyncio.create_task(self._pressure_monitor_loop())
        logging.info(f"TaskWorker started. Fast Mode: {self.fast_mode}")

    def request_drain(self) -> None:
        """Stop fetching new rows while allowing queued/running batches to finish."""
        if not self.accepting_tasks:
            return
        self.accepting_tasks = False
        self.wake()
        self._publish("task.worker", {"status": "draining"})
        logging.info("TaskWorker is draining before applying new settings")

    def is_drained(self) -> bool:
        active = any(not future.done() for future in self.active_task_map)
        queued = any(self.queue_manager.item_count(category) for category in ("CPU", "IO", "AI"))
        return (not active and not queued and not self.reserved_task_ids
                and self.result_queue.empty() and not self._pending_results and not self._flushing_results)

    def stop(self):
        self.running = False
        if getattr(self, 'batch_pool', None):
            self.batch_pool.shutdown(wait=False)
            self.batch_pool = None
        if self.worker_task:
            self.worker_task.cancel()
        if self.result_task:
            self.result_task.cancel()
        if self.cpu_consumer_task:
            self.cpu_consumer_task.cancel()
        if self.io_consumer_task:
            self.io_consumer_task.cancel()
        if self.ai_consumer_task:
            self.ai_consumer_task.cancel()
        if getattr(self, 'pressure_task', None):
            self.pressure_task.cancel()
        if self.process_pool:
            self.process_pool.shutdown(wait=False)
            self.process_pool = None
        if self.thread_pool:
            self.thread_pool.shutdown(wait=False)
            self.thread_pool = None

        # Save final status
        self.scan_status['fast_mode'] = self.fast_mode
        self._save_system_state('scan_status', self.scan_status)
        logging.info("TaskWorker stopped")

    def release_resources(self):
        """Release all resources"""
        if self.process_pool:
            logging.info("Shutting down process pool to release resources")
            self.process_pool.shutdown(wait=False)
            self.process_pool = None
        if self.thread_pool:
            logging.info("Shutting down thread pool to release resources")
            self.thread_pool.shutdown(wait=False)
            self.thread_pool = None
        TaskStrategyFactory.release_all_resources()

    def check_task_for_release(self):
        # Check for Module Resources
        idle_types = []
        for task_type in TaskType:
            if task_type not in self.last_active_time:
                continue

            last_run = self.last_active_time[task_type]
            active = task_type in getattr(self, 'active_task_map', {}).values()
            if not active and (datetime.now() - last_run).total_seconds() > 300:
                idle_types.append(task_type)
                
        if idle_types:
            TaskStrategyFactory.release_idle_resources(idle_types)
            for t in idle_types:
                del self.last_active_time[t]

    def _sync_system_state_if_needed(self) -> None:
        now = datetime.now()
        if not hasattr(self, '_last_sync'):
            self._last_sync = datetime.min
        if (now - self._last_sync).total_seconds() > 5:
            self._save_system_state('scan_status', self.scan_status)
            paused_list = self._load_system_state('paused_categories', [])
            self.paused_categories = set(paused_list)
            self.fast_mode = self._load_system_state('fast_mode', False)
            self._last_sync = now

    def _manage_pool_lifecycle(self):
        active_count = len(self.active_task_map)
        # Check for CPU Pool
        active_cpu_count = sum(1 for t in self.active_task_map.values() if TaskStrategyFactory.get_strategy(t).task_category == 'CPU')
        if active_cpu_count == 0 and self.process_pool:
            # CPU tasks run in process pool currently, but we are migrating to thread pool for simplification if needed
            # For now keep as is. We need to check all CPU tasks.
            cpu_tasks = [t for t in TaskType if TaskStrategyFactory.get_strategy(t).task_category == 'CPU']
            last_cpu_run = max([self.last_active_time.get(t, datetime.min) for t in cpu_tasks], default=datetime.min)
            if (datetime.now() - last_cpu_run).total_seconds() > 300:
                self.process_pool.shutdown(wait=False)
                self.process_pool = None

        # Check for IO Pool
        active_io_count = sum(1 for t in self.active_task_map.values() if TaskStrategyFactory.get_strategy(t).task_category == 'IO')
        if active_io_count == 0 and active_cpu_count == 0 and self.thread_pool:
            io_tasks = [t for t in TaskType if TaskStrategyFactory.get_strategy(t).task_category == 'IO']
            last_io_run = max([self.last_active_time.get(t, datetime.min) for t in io_tasks], default=datetime.min)
            if (datetime.now() - last_io_run).total_seconds() > 300:
                self.thread_pool.shutdown(wait=False)
                self.thread_pool = None

        self.check_task_for_release()

        # Ensure pools exist
        if active_count > 0:
            settings = self._get_concurrency_settings()
            if active_cpu_count > 0 and self.process_pool is None:
                logging.info(f"Restarting process pool")
                self.process_pool = concurrent.futures.ProcessPoolExecutor(max_workers=settings['process_pool'])
            if self.thread_pool is None and (active_io_count > 0 or active_cpu_count > 0):
                logging.info(f"Restarting thread pool")
                self.thread_pool = concurrent.futures.ThreadPoolExecutor(max_workers=settings['thread_pool'])

    def _calculate_allowed_task_types(self) -> List[str]:
        allowed_types = []
        # In queue architecture, active_count is the number of active task *batches* running
        # We should rely more on queue depth rather than active count to fetch tasks
        # But we still check system limits to avoid flooding DB
        if self.fast_mode:
            allowed_types.extend([t for t in TaskType if TaskStrategyFactory.get_strategy(t).task_category == 'CPU'])
            allowed_types.extend([t for t in TaskType if TaskStrategyFactory.get_strategy(t).task_category == 'IO'])
            allowed_types.extend([t for t in TaskType if TaskStrategyFactory.get_strategy(t).task_category == 'AI'])
            other_types = [t for t in TaskType if TaskStrategyFactory.get_strategy(t).task_category not in ['CPU', 'IO', 'AI']]
            allowed_types.extend(other_types)
        else:
            allowed_types = [t for t in TaskType]
        # Filter out paused categories
        allowed_types = [t for t in allowed_types if t.value not in self.paused_categories]
        return allowed_types

    def _fetch_tasks_to_queues_sync(self, allowed_types: List[str], current_item_counts: Dict[str, int], lowest_priorities: Dict[str, int] = None, reserved_task_ids: Set[UUID] = None) -> List[Tuple[str, List[Dict]]]:
        from app.core.config_manager import config_manager
        db = SessionLocal()
        if lowest_priorities is None:
            lowest_priorities = {'CPU': -9999, 'IO': -9999, 'AI': -9999}
        reserved_task_ids = reserved_task_ids or set()
        try:
            importing = db.query(Task.id).filter(
                Task.type.in_([TaskType.SCAN_FOLDER, TaskType.PROCESS_BASIC]),
                or_(Task.status == TaskStatus.PROCESSING,
                    (Task.status == TaskStatus.PENDING)
                    & or_(Task.next_retry_at.is_(None), Task.next_retry_at <= datetime.now())
                    & Task.type.notin_(list(self.paused_categories))),
            ).first() is not None
            if importing != self.import_priority_active:
                logging.info('Import priority changed: active=%s', importing)
            self.import_priority_active = importing
            # 每个 category 的内存队列一次只放入「一种」任务类型的任务。
            # 同类型连续处理以减少模型切换；AI 遇到更高优先级任务时，
            # 停止预取并等待在途批次及结果提交结束后让出阶段。
            FETCH_BATCH_SIZE = 128

            chunked_batches = []
            for cat in ['CPU', 'IO', 'AI']:
                cat_types = [t for t in allowed_types if TaskStrategyFactory.get_strategy(t) and TaskStrategyFactory.get_strategy(t).task_category == cat]
                # A category pause disables automatic pipeline work, not an
                # operation the user explicitly started from the lightbox.
                # Include paused types as candidates here; the SQL eligibility
                # filter below admits only their interactive-priority rows.
                cat_types.extend([
                    t for t in TaskType
                    if t.value in self.paused_categories
                    and TaskStrategyFactory.get_strategy(t)
                    and TaskStrategyFactory.get_strategy(t).task_category == cat
                ])
                if TaskType.SCAN_FOLDER in cat_types and db.query(Task.id).filter(
                    Task.type == TaskType.SCAN_FOLDER,
                    or_(Task.status == TaskStatus.PROCESSING, Task.id.in_(reserved_task_ids)),
                ).first() is not None:
                    cat_types = [task_type for task_type in cat_types if task_type != TaskType.SCAN_FOLDER]
                if not cat_types:
                    continue

                queued_items = current_item_counts.get(cat, 0)
                prefetch_limit = self._prefetch_limit(cat)
                if cat != 'AI' and queued_items >= prefetch_limit:
                    continue
                candidate_types = cat_types

                if not candidate_types:
                    continue

                # 选出候选类型中优先级最高、且尚有 PENDING 任务的那一种
                top_query = (db.query(Task.type, Task.priority, Task.created_at)
                         .filter(Task.status == TaskStatus.PENDING)
                         .filter(or_(Task.next_retry_at.is_(None), Task.next_retry_at <= datetime.now()))
                         .filter(or_(
                             Task.type.notin_(list(self.paused_categories)),
                             Task.priority >= INTERACTIVE_TASK_PRIORITY,
                         ))
                          .order_by(Task.priority.desc(), Task.created_at.asc()))
                if cat == 'AI' and importing:
                    top_query = top_query.filter(Task.priority >= INTERACTIVE_TASK_PRIORITY)
                if reserved_task_ids:
                    top_query = top_query.filter(Task.id.notin_(list(reserved_task_ids)))
                # Equality on each type lets the dispatch index supply the
                # mixed-direction ordering without sorting an entire category.
                heads = [top_query.filter(Task.type == task_type).first()
                         for task_type in dict.fromkeys(candidate_types)]
                top = min((head for head in heads if head is not None),
                          key=lambda head: (-head[1], head[2]), default=None)
                if cat == 'AI' and importing and top is None:
                    self.ai_phase_yield_requested = True
                    continue
                if cat == 'AI' and self.ai_phase_type is not None:
                    phase_query = db.query(Task.priority).filter(Task.type == self.ai_phase_type)
                    # Keep the phase during ordinary retry backoff. Model waits
                    # and inference timeouts release it until their retry is due.
                    phase_head = phase_query.filter(or_(
                        Task.status == TaskStatus.PROCESSING,
                        Task.id.in_(reserved_task_ids),
                        (Task.status == TaskStatus.PENDING) & or_(
                            Task.type.notin_(list(self.paused_categories)),
                            Task.priority >= INTERACTIVE_TASK_PRIORITY,
                        ) & or_(
                            Task.error.is_(None),
                            ~(
                                Task.error.startswith(WAIT_PREFIX)
                                | Task.error.startswith(AI_SERVICE_RETRY_PREFIX)
                                | Task.error.startswith(INFERENCE_TIMEOUT_PREFIX)
                            ),
                            Task.next_retry_at.is_(None),
                            Task.next_retry_at <= datetime.now(),
                        ),
                    )).order_by(Task.priority.desc(), Task.created_at.asc()).first()
                    higher_priority = (
                        top is not None and top[0] != self.ai_phase_type
                        and (phase_head is None or top[1] > phase_head.priority)
                    )
                    self.ai_phase_yield_requested = bool(higher_priority)
                    if higher_priority:
                        # Reservations cover dequeued batches not yet claimed;
                        # PROCESSING also covers results awaiting persistence.
                        in_flight = phase_query.filter(or_(
                            Task.status == TaskStatus.PROCESSING,
                            Task.id.in_(reserved_task_ids),
                        )).first()
                        if queued_items or in_flight is not None:
                            continue
                        logging.info('AI phase yielding: type=%s next=%s', self.ai_phase_type, top[0])
                        self.ai_phase_type = None
                    elif phase_head is not None or queued_items:
                        top = top_query.filter(Task.type == self.ai_phase_type).first()
                    else:
                        logging.info('AI phase completed: type=%s', self.ai_phase_type)
                        self.ai_phase_type = None
                if not top:
                    continue
                chosen_type = top[0]
                top_priority = top[1]
                prefetch_limit = self._prefetch_limit(cat, chosen_type)
                if queued_items >= prefetch_limit:
                    continue
                if cat == 'AI' and self.ai_phase_type is None:
                    self.ai_phase_type = chosen_type
                    self.ai_phase_yield_requested = False
                    logging.info('AI phase started: type=%s', chosen_type)

                # 只取这一种类型的任务，按创建时间顺序最多取 FETCH_BATCH_SIZE 条
                query = (db.query(Task)
                           .filter(Task.status == TaskStatus.PENDING)
                           .filter(Task.type == chosen_type)
                           .filter(or_(Task.next_retry_at.is_(None), Task.next_retry_at <= datetime.now()))
                           .filter(or_(
                               Task.type.notin_(list(self.paused_categories)),
                               Task.priority >= INTERACTIVE_TASK_PRIORITY,
                           )))
                if cat == 'AI' and importing:
                    query = query.filter(Task.priority >= INTERACTIVE_TASK_PRIORITY)
                if reserved_task_ids:
                    query = query.filter(Task.id.notin_(list(reserved_task_ids)))
                fetch_limit = min(512 if chosen_type in (TaskType.CLASSIFY_IMAGE_CLIP, TaskType.IMAGE_SCORE) else FETCH_BATCH_SIZE,
                                  prefetch_limit - queued_items)
                if chosen_type == TaskType.SCAN_FOLDER:
                    fetch_limit = 1
                tasks = (query.order_by(Task.priority.desc(), Task.created_at.asc())
                              .limit(fetch_limit)
                              .all())
                if not tasks:
                    continue

                # 按 (任务类型, 实际目标 category) 分组，保留 AI->IO 的重定向语义
                tasks_by_cat: Dict[str, List[Dict]] = {}
                external_groups = {}
                visual_settings = {}
                ci_mode = is_ci()
                for task in tasks:
                    actual_cat = cat
                    strategy = TaskStrategyFactory.get_strategy(task.type)
                    resource_key = strategy.resource_key
                    if task.type == TaskType.VISUAL_DESCRIPTION and task.owner_id:
                        if task.owner_id not in visual_settings:
                            visual_settings[task.owner_id] = config_manager.get_user_config(task.owner_id, db).ai
                        ai = visual_settings[task.owner_id]
                        if ai.analysis_connection_id == 'builtin':
                            resource_key = 'local_llm'
                        elif ai.analysis_connection_id:
                            payload = task.payload or {}
                            can_batch = payload.get('photo_id') and not payload.get(visual_description.VISUAL_SINGLE_REQUEST_KEY)
                            batch_size = ai.analysis_images_per_request if can_batch else 1
                            if ci_mode:
                                batch_size = 1
                            info = {
                                'id': task.id,
                                'type': task.type,
                                'priority': task.priority,
                                'resource_key': f'external_visual:{task.owner_id}',
                                'request_concurrency': 1 if ci_mode else ai.analysis_concurrency,
                                'request_images': 1 if ci_mode else ai.analysis_images_per_request,
                            }
                            group = external_groups.setdefault((task.owner_id, task.priority, batch_size), [])
                            group.append(info)
                            continue
                    tasks_by_cat.setdefault(actual_cat, []).append(
                        {
                            'id': task.id,
                            'type': task.type,
                            'priority': task.priority,
                            'resource_key': resource_key,
                        }
                    )

                for (_, _, batch_size), group in external_groups.items():
                    for i in range(0, len(group), batch_size):
                        chunked_batches.append((cat, group[i:i + batch_size]))

                # 拆分成更小的批次放入对应 category 的队列
                for actual_cat, task_list in tasks_by_cat.items():
                    # Keep interactive work in one-item batches. Besides giving
                    # the viewer a prompt response, this prevents seven older
                    # background photos of the same type from hitching a ride in
                    # the high-priority batch.
                    interactive = [t for t in task_list if t['priority'] >= INTERACTIVE_TASK_PRIORITY]
                    background = [t for t in task_list if t['priority'] < INTERACTIVE_TASK_PRIORITY]
                    for task_info in interactive:
                        chunked_batches.append((actual_cat, [task_info]))

                    chunk_size = get_chunk_size(chosen_type)
                    for i in range(0, len(background), chunk_size):
                        chunk = background[i:i + chunk_size]
                        chunked_batches.append((actual_cat, chunk))
            return chunked_batches
        except Exception as e:
            logging.error(f"Error fetching tasks: {e}")
            return []
        finally:
            db.close()

    def _withdraw_ai_prefetch(self) -> None:
        """Release queued reservations without changing persisted task state."""
        tasks = self.queue_manager.drain_queued('AI')
        self.reserved_task_ids.difference_update(task['id'] for task in tasks)
        if tasks:
            self.wake()

    async def consumer_loop(self, category: str):
        logging.info(f"TaskWorker {category} consumer loop started")

        # Configure max concurrency per consumer category based on system settings
        # or Fast Mode. Using Semaphores to allow multiple batches to run concurrently.
        settings = self._get_concurrency_settings()
        max_concurrency = 1
        if category == 'CPU':
            max_concurrency = settings['cpu_consumer']
        elif category == 'IO':
            max_concurrency = settings['io_consumer']
        elif category == 'AI':
            max_concurrency = MAX_EXTERNAL_VISUAL_REQUESTS

        semaphore = asyncio.Semaphore(max_concurrency)

        while self.running:
            try:
                # 必须先获取 semaphore 才能从队列拿任务，防止由于并发超限导致高优先级任务被取出后隐藏在内存中
                await semaphore.acquire()

                # 为了防止被无限期阻塞导致无法响应停止信号（self.running=False）
                # 我们使用 wait_for，并设置一个较短的超时时间
                try:
                    if category == 'AI':
                        def available(batch):
                            if self.import_priority_active and batch[0]['priority'] < INTERACTIVE_TASK_PRIORITY:
                                return False
                            if self.ai_phase_yield_requested:
                                return False
                            limiter = self._resource_limiter(batch[0].get('resource_key', 'ai'))
                            return limiter.has_capacity(batch[0].get('request_concurrency'))
                        batch = await asyncio.wait_for(self.queue_manager.get_available_ai_batch(available), timeout=1.0)
                    else:
                        batch = await asyncio.wait_for(self.queue_manager.get_batch(category), timeout=1.0)
                    # logging.error(f'{category} {batch}')
                except asyncio.TimeoutError:
                    semaphore.release()
                    continue

                if not batch:
                    semaphore.release()
                    continue

                self.wake()

                async def wrapper(b):
                    try:
                        future = asyncio.create_task(self.execute_batch_task_wrapper(b, category))
                        self.active_task_map[future] = b[0]['type']
                        await future
                    except Exception as e:
                        logging.error(f"Error executing batch in {category}: {e}")
                    finally:
                        self.queue_manager.task_done(category)
                        semaphore.release()
                        self.wake()

                # 放开后台任务执行
                asyncio.create_task(wrapper(batch))
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logging.error(f"Unexpected error in {category} consumer loop: {e}", exc_info=True)
                # Ensure semaphore is released on unexpected errors if we had acquired it
                try:
                    semaphore.release()
                except ValueError:
                    pass
                await asyncio.sleep(1)

    async def execute_batch_task_wrapper(self, task_infos: List[Dict], category: str):
        if not task_infos:
            return
        task_type = task_infos[0]['type']
        task_ids = [t['id'] for t in task_infos]
        limiter = self._resource_limiter(task_infos[0].get('resource_key', category.lower()))
        request_concurrency = task_infos[0].get('request_concurrency')
        outcome = None
        acquired = False
        try:
            if task_type == TaskType.PROCESS_BASIC:
                await limiter.ensure_capacity(self._import_cpu_floor())
            if request_concurrency is None:
                await limiter.acquire()
            else:
                await limiter.acquire(request_concurrency)
            acquired = True
            self.last_active_time[task_type] = datetime.now()
            # The thread creates, uses and closes every ORM session. Shielding
            # keeps admission occupied through cancellation and executor drain.
            future = asyncio.get_running_loop().run_in_executor(
                getattr(self, 'batch_pool', None), self._execute_batch_sync, task_infos
            )
            results, outcome = await await_owned(future)
            for result in results:
                await self.result_queue.put(result)
            if outcome == 'overload' and not results:
                await asyncio.sleep(0.5)
        except Exception as exc:
            logging.error("Error in task batch wrapper for %s", task_type, exc_info=True)
            for task_id in task_ids:
                await self.result_queue.put({'task_id': task_id, 'task_type': task_type,
                                             'status': TaskStatus.FAILED, 'error': str(exc)})
        finally:
            if acquired:
                await limiter.release()
            if request_concurrency is None and system_config.config.task.adaptive_concurrency:
                if outcome == 'overload':
                    await limiter.record_overload('transient_failure')
                elif outcome == 'success' and self._is_system_overloaded():
                    floor = self._import_cpu_floor() if task_type == TaskType.PROCESS_BASIC else 1
                    await limiter.record_overload('system_pressure', floor=floor)
                elif outcome == 'success':
                    await limiter.record_success()
            self.last_active_time[task_type] = datetime.now()
            self.reserved_task_ids.difference_update(task_ids)
            self.wake()

    def _execute_batch_sync(self, task_infos):
        """Run claim, strategy and retry writes away from the scheduling loop."""
        task_type = task_infos[0]['type']
        task_ids = [t['id'] for t in task_infos]
        db = SessionLocal()
        db.expire_on_commit = False
        claimed = False
        try:
            if task_type == TaskType.SCAN_FOLDER:
                crud_task.lock_gallery_scan_queue(db)
                if db.query(Task.id).filter(
                    Task.type == TaskType.SCAN_FOLDER, Task.status == TaskStatus.PROCESSING,
                ).first() is not None:
                    return [], None
                task_ids = task_ids[:1]
            tasks = [t for t in crud_task.get_tasks_by_ids(db, task_ids)
                     if t.status in {TaskStatus.PENDING, TaskStatus.PENDING.value}]
            if not tasks:
                return [], None
            strategy = TaskStrategyFactory.get_strategy(task_type)
            if strategy is None:
                raise ValueError(f'Strategy not found for task type: {task_type}')
            if (self.import_priority_active and strategy.task_category == 'AI'
                    and not all(t.priority >= INTERACTIVE_TASK_PRIORITY for t in tasks)):
                return [], None
            if task_type in self.paused_categories and not all(
                t.priority >= INTERACTIVE_TASK_PRIORITY for t in tasks
            ):
                return [], None
            from app.service.ai_model_state import DEPENDENCIES, get_model_wait_reason
            if task_type in DEPENDENCIES:
                from app.core.config_manager import config_manager
                available = []
                owner_reasons = {}
                waiting_owners = {t.owner_id for t in tasks
                                  if str(t.error or '').startswith(WAIT_PREFIX)}
                for task in tasks:
                    if task.owner_id not in owner_reasons:
                        config = config_manager.get_user_config(task.owner_id, db)
                        local_model = (task_type != TaskType.VISUAL_DESCRIPTION
                                       or config.ai.analysis_connection_id == 'builtin')
                        dispatch = task_infos[0]
                        if task_type == TaskType.VISUAL_DESCRIPTION and 'request_concurrency' in dispatch:
                            ai = config.ai
                            ci_mode = is_ci()
                            if (
                                not ai.analysis_connection_id or local_model
                                or dispatch['request_concurrency'] != (1 if ci_mode else ai.analysis_concurrency)
                                or dispatch['request_images'] != (1 if ci_mode else ai.analysis_images_per_request)
                            ):
                                # Leave rows pending so the producer can regroup with the new settings.
                                return [], None
                        owner_reasons[task.owner_id] = (
                            get_model_wait_reason((task.payload or {}).get('ai_api_url') or config.ai.ai_api_url,
                                                  task.type) if local_model else None
                        )
                        if owner_reasons[task.owner_id]:
                            # Defer this owner's backlog as one operation, so a
                            # large import does not repeatedly occupy AI dispatch.
                            db.query(Task).filter(
                                Task.owner_id == task.owner_id,
                                Task.type == task.type,
                                Task.status == TaskStatus.PENDING,
                            ).update({
                                Task.error: owner_reasons[task.owner_id],
                                Task.next_retry_at: datetime.now() + timedelta(seconds=30),
                            }, synchronize_session=False)
                        elif task.owner_id in waiting_owners:
                            # Waiting was recorded for the entire backlog. Clear
                            # it at the same scope when the model becomes ready,
                            # otherwise grouped status keeps showing old errors
                            # until the very last small batch has been claimed.
                            db.query(Task).filter(
                                Task.owner_id == task.owner_id,
                                Task.type == task.type,
                                Task.status == TaskStatus.PENDING,
                                Task.error.startswith(WAIT_PREFIX),
                            ).update({Task.error: None, Task.next_retry_at: None},
                                     synchronize_session=False)
                    model_reason = owner_reasons[task.owner_id]
                    if model_reason:
                        task.error = model_reason
                        task.next_retry_at = datetime.now() + timedelta(seconds=30)
                    else:
                        available.append(task)
                if len(available) != len(tasks):
                    db.commit()
                for task in tasks:
                    if task not in available:
                        self._publish_task_row(task)
                tasks = available
                if not tasks:
                    return [], 'waiting_for_model'
            for task in tasks:
                task.status = TaskStatus.PROCESSING
                task.error = None
                task.next_retry_at = None
            db.commit()
            claimed = True
            for task in tasks:
                self._publish_task_row(task)
            outcome = 'success'
            try:
                if strategy.resource_key in {'classification', 'ocr', 'face', 'embedding', 'clip_classification', 'visual_llm'} and isinstance(db, Session):
                    from app.service.tasks.ai_runtime import run_ai_batch
                    results = run_ai_batch(db.get_bind(), strategy, self, [t.id for t in tasks])
                else:
                    async def run():
                        return await asyncio.wait_for(strategy.process_batch(self, tasks, db), strategy.timeout)
                    # asyncio.run drains the default executor before closing the
                    # session. Explicit pool jobs use await_owned as well.
                    results = asyncio.run(run())
            except Exception as exc:
                db.rollback()
                error = str(exc)
                if strategy.task_category == 'AI':
                    timeout_error = inference_timeout_error(exc)
                    if type(exc) is TimeoutError:
                        timeout_error = inference_timeout_message(f"批次执行超过 {strategy.timeout} 秒")
                    error = timeout_error or error
                elif isinstance(exc, TimeoutError):
                    error = f'Task timeout after {strategy.timeout} seconds'
                results = [{'task_id': task.id, 'task_type': task_type,
                            'status': TaskStatus.FAILED, 'error': error}
                           for task in tasks]
            task_map = {task.id: task for task in tasks}
            terminal_results = []
            for result in results:
                task = task_map.get(result.get('task_id'))
                if result.get('status') == TaskStatus.FAILED:
                    error = result.get('error')
                    if task is not None and task_type == TaskType.VISUAL_DESCRIPTION and result.get('retry_as_single'):
                        next_payload = {**(task.payload or {}), visual_description.VISUAL_SINGLE_REQUEST_KEY: True}
                        retry_error = "批量回复缺失或格式有误，等待单张分析"
                        task.payload = next_payload
                        task.status = TaskStatus.PENDING
                        task.error = retry_error
                        try:
                            db.commit()
                            self._publish_task_row(task)
                        except Exception as commit_exc:
                            db.rollback()
                            if not self._is_retryable_error(commit_exc):
                                raise
                            terminal_results.append({
                                'task_id': task.id,
                                'task_type': task_type,
                                'status': TaskStatus.PENDING,
                                'payload': next_payload,
                                'attempt_count': task.attempt_count or 0,
                                'next_retry_at': None,
                                'error': retry_error,
                            })
                        continue
                    retryable = self._is_retryable_error(error)
                    if retryable:
                        outcome = 'waiting_for_model' if self._is_model_preparing_error(error) else 'overload'
                        if task is not None and self._is_model_preparing_error(error):
                            from app.core.config_manager import config_manager
                            from app.service.ai_model_state import invalidate_model_state
                            api_url = (task.payload or {}).get('ai_api_url') or config_manager.get_user_config(
                                task.owner_id, db).ai.ai_api_url
                            invalidate_model_state(api_url)
                        if task is not None and self._schedule_retry(
                            db, task, error, strategy.max_attempts, deferred_results=terminal_results
                        ):
                            continue
                        if task is not None:
                            result = {**result, 'attempt_count': (task.attempt_count or 0)}
                    else:
                        outcome = None
                    if task is not None and not retryable:
                        next_attempt = (task.attempt_count or 0) + 1
                        task.attempt_count = next_attempt
                        try:
                            db.commit()
                        except Exception as commit_exc:
                            db.rollback()
                            if not self._is_retryable_error(commit_exc):
                                raise
                            result = {**result, 'attempt_count': next_attempt}
                terminal_results.append(result)
            return terminal_results, outcome
        except Exception as exc:
            db.rollback()
            if not claimed and self._is_retryable_error(exc):
                logging.warning(
                    "Transient DB contention before claiming %s batch (%d tasks), deferring: %s",
                    task_type, len(task_ids), exc,
                )
                return [], 'overload'
            raise
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _publish_task_row(self, task: Task) -> None:
        self._publish('task.updated', {
            'id': str(task.id),
            'type': task.type,
            'status': task.status,
            'priority': task.priority,
            'total_items': task.total_items or 0,
            'processed_items': task.processed_items or 0,
            'error': task.error,
            'owner_id': str(task.owner_id) if task.owner_id else None,
            'created_at': task.created_at.isoformat() if task.created_at else None,
            'updated_at': task.updated_at.isoformat() if task.updated_at else None,
            'payload': task.payload or {},
            'attempt_count': task.attempt_count or 0,
            'next_retry_at': task.next_retry_at.isoformat() if task.next_retry_at else None,
        })

    @staticmethod
    def _is_retryable_error(error: Any) -> bool:
        message = str(error or '')
        if is_payload_limit_error(message):
            return False
        if message.startswith(INFERENCE_TIMEOUT_PREFIX):
            return True
        text = message.lower()
        markers = (
            'timeout', 'timed out', '429', '503', '502', 'connection',
            'temporarily unavailable', 'server disconnected', 'service busy',
            # Concurrent batches write in parallel sessions; transient PG lock
            # cycles and SQLite writer-lock timeouts are retried with backoff
            # instead of failing the tasks permanently.
            'deadlock detected', 'could not serialize access',
            'database is locked', 'database table is locked',
            '服务繁忙', 'try again later',
        )
        return TaskWorker._is_model_preparing_error(error) or any(marker in text for marker in markers)

    @staticmethod
    def _is_model_preparing_error(error: Any) -> bool:
        message = str(error or '')
        if message.startswith(INFERENCE_TIMEOUT_PREFIX) or is_payload_limit_error(message):
            return False
        text = message.lower()
        return (
            '等待 ai 模型：' in text
            or 'model_status=downloading' in text
            or 'model_status=pending' in text
            or '尚未就绪' in text
            or ('model' in text and 'not ready' in text)
        )

    def _schedule_retry(
        self,
        db: Session,
        task: Task,
        error: Any,
        max_attempts: int,
        *,
        deferred_results: List[Dict] | None = None,
    ) -> bool:
        from app.service.ai_model_state import AI_SERVICE_RETRY_PREFIX, MODEL_RETRY_REASON

        error_text = str(error)
        if self._is_model_preparing_error(error):
            delay = 60
            next_retry_at = datetime.now() + timedelta(seconds=delay)
            if 'model_status=' in error_text:
                retry_error = "AI 大模型正在下载，下载完成后将自动继续"
            elif error_text.startswith(AI_SERVICE_RETRY_PREFIX):
                retry_error = error_text
            else:
                retry_error = MODEL_RETRY_REASON
            task.status = TaskStatus.PENDING
            # Model downloads can take many minutes. Waiting for readiness is
            # not an inference attempt and must not exhaust max_attempts.
            task.next_retry_at = next_retry_at
            task.error = retry_error
            try:
                db.commit()
                self._publish_task_row(task)
            except Exception as commit_exc:
                db.rollback()
                if deferred_results is None or not self._is_retryable_error(commit_exc):
                    raise
                deferred_results.append({
                    'task_id': task.id,
                    'task_type': task.type,
                    'status': TaskStatus.PENDING,
                    'attempt_count': task.attempt_count or 0,
                    'next_retry_at': next_retry_at,
                    'error': retry_error,
                })
            logging.info(
                "Task %s waiting %ss for the selected AI model to become ready",
                task.id, delay,
            )
            return True

        attempt = (task.attempt_count or 0) + 1
        if attempt >= max_attempts:
            task.attempt_count = attempt
            try:
                db.commit()
            except Exception as commit_exc:
                db.rollback()
                if deferred_results is None or not self._is_retryable_error(commit_exc):
                    raise
            return False
        jitter = hash(str(task.id)) % 5
        delay = min(120, 5 * (3 ** (attempt - 1)) + jitter)
        next_retry_at = datetime.now() + timedelta(seconds=delay)
        reason = error_text if error_text.startswith(INFERENCE_TIMEOUT_PREFIX) else "设备繁忙"
        retry_error = f"{reason}，将在 {delay} 秒后自动重试（{attempt}/{max_attempts}）"
        task.status = TaskStatus.PENDING
        task.attempt_count = attempt
        task.next_retry_at = next_retry_at
        task.error = retry_error
        try:
            db.commit()
            self._publish_task_row(task)
        except Exception as commit_exc:
            db.rollback()
            if deferred_results is None or not self._is_retryable_error(commit_exc):
                raise
            deferred_results.append({
                'task_id': task.id,
                'task_type': task.type,
                'status': TaskStatus.PENDING,
                'attempt_count': attempt,
                'next_retry_at': next_retry_at,
                'error': retry_error,
            })
        logging.warning(
            "Task %s scheduled for retry in %ss after transient error: %s",
            task.id, delay, error,
        )
        return True

    async def worker_loop(self):
        logging.info("TaskWorker producer loop started")
        self._idle_start_time = None
        self._backoff_delay = 1.0

        while self.running:
            try:
                self._wake_event.clear()
                done_futures = [f for f in self.active_task_map.keys() if f.done()]
                for f in done_futures:
                    del self.active_task_map[f]
                active_count = len(self.active_task_map)

                await asyncio.to_thread(self._sync_system_state_if_needed)
                self._manage_pool_lifecycle()

                # logging.info(f"Active task count: {active_count}")
                if active_count > 0:
                    self.scan_status['running'] = True
                    self._idle_start_time = None
                    self._backoff_delay = 1.0
                else:
                    if self._idle_start_time is None:
                        self._idle_start_time = datetime.now()
                        self.scan_status['running'] = False
                        self.scan_status['message'] = "Idle"
                        await asyncio.to_thread(self._save_system_state, 'scan_status', dict(self.scan_status))

                allowed_types = self._calculate_allowed_task_types()

                current_item_counts = {
                    'CPU': self.queue_manager.item_count('CPU'),
                    'IO': self.queue_manager.item_count('IO'),
                    'AI': self.queue_manager.item_count('AI')
                }
                lowest_priorities = {
                    'CPU': self.queue_manager.get_lowest_priority('CPU'),
                    'IO': self.queue_manager.get_lowest_priority('IO'),
                    'AI': self.queue_manager.get_lowest_priority('AI')
                }

                chunked_batches = []
                if self.accepting_tasks:
                    chunked_batches = await asyncio.to_thread(
                        self._fetch_tasks_to_queues_sync,
                        allowed_types,
                        current_item_counts,
                        lowest_priorities,
                        set(self.reserved_task_ids),
                    )
                if self.ai_phase_yield_requested:
                    self._withdraw_ai_prefetch()
                dispatched_count = 0

                for cat, chunk in chunked_batches:
                    if chunk:
                        priority = max(task['priority'] for task in chunk)
                        await self.queue_manager.put_batch(cat, chunk, priority=priority)
                        self.reserved_task_ids.update(task['id'] for task in chunk)
                        dispatched_count += len(chunk)

                if dispatched_count == 0:
                    if self.is_drained() and self._idle_start_time:
                        idle_duration = (datetime.now() - self._idle_start_time).total_seconds()
                        if idle_duration > 300: # 5 minutes
                            logging.info("Worker idle for 5 minutes, exiting to release resources...")
                            self.running = False
                            import sys
                            sys.exit(0)
                    try:
                        await asyncio.wait_for(self._wake_event.wait(), self._backoff_delay)
                    except asyncio.TimeoutError:
                        pass
                    self._backoff_delay = min(self._backoff_delay * 1.5, 10.0)
                else:
                    self._backoff_delay = 1.0

            except asyncio.CancelledError:
                break
            except Exception as e:
                logging.error(f"Unexpected error in worker loop: {e}")
                await asyncio.sleep(1)

    async def result_loop(self):
        logging.info("TaskWorker result loop started")
        pending_items = self._pending_results
        last_flush = datetime.now()
        retry_delay = 0.1
        retrying = False
        while self.running:
            try:
                try:
                    # Collect items with short timeout
                    if not retrying:
                        item = await asyncio.wait_for(self.result_queue.get(), timeout=0.5)
                        pending_items.append(item)
                except asyncio.TimeoutError:
                    pass
                now = datetime.now()
                should_flush = retrying or len(pending_items) >= 50 or ((now - last_flush).total_seconds() > 1 and pending_items)
                if should_flush:
                    self._flushing_results = True
                    try:
                        await self._flush_results(pending_items)
                    finally:
                        self._flushing_results = False
                    for _ in pending_items:
                        self.result_queue.task_done()
                    pending_items.clear()
                    last_flush = now
                    retry_delay = 0.1
                    retrying = False
                    self.wake()
                    # Update status in DB
                    await asyncio.to_thread(self._save_system_state, 'scan_status', dict(self.scan_status))
            except asyncio.CancelledError:
                break
            except Exception as e:
                logging.error(f"Error in result loop: {e}")
                retrying = bool(pending_items)
                # Keep this batch and stop consuming new results until its
                # transaction succeeds. The bounded queue applies backpressure.
                await asyncio.sleep(retry_delay)
                retry_delay = min(5.0, retry_delay * 2)

    def _recover_unfinished_tasks(self):
        """启动时恢复未完成的任务：重置PROCESSING为PENDING，统计未完成任务数"""
        db = SessionLocal()
        try:
            # 1. 统计未完成任务（PENDING + PROCESSING）
            pending_tasks = crud_task.count_tasks_by_status(db, TaskStatus.PENDING)
            processing_tasks = crud_task.count_tasks_by_status(db, TaskStatus.PROCESSING)
            total_unfinished = pending_tasks + processing_tasks

            if total_unfinished == 0:
                logging.info("No unfinished tasks to recover")
                return

            # 2. 重置PROCESSING任务为PENDING（服务重启后，PROCESSING的任务已中断）
            if processing_tasks > 0:
                # 获取所有PROCESSING状态的任务
                processing_task_list = crud_task.get_tasks_by_status(db, TaskStatus.PROCESSING)
                for task in processing_task_list:
                    # 检查payload中是否包含force=True
                    if (task.type != TaskType.IMAGE_EMBEDDING
                            and task.payload and task.payload.get('force') is True):
                        # 如果是强制任务，重置时移除force标记，避免无限循环重复处理
                        new_payload = task.payload.copy()
                        new_payload['force'] = False
                        task.payload = new_payload
                        logging.info(f"Reset task {task.id} payload: removed force=True")
                    task.status = TaskStatus.PENDING
                db.commit()
                logging.info(f"Reset {processing_tasks} PROCESSING tasks to PENDING (recovered)")

            # 3. 初始化扫描状态（标记有未完成任务，更新统计）
            self.scan_status['running'] = True
            self.scan_status['message'] = f"Recovered {total_unfinished} unfinished tasks"
            self.scan_status['total_files'] = max(self.scan_status['total_files'], total_unfinished)
            logging.info(f"Recovered total {total_unfinished} unfinished tasks (pending: {pending_tasks}, processing: {processing_tasks})")
            self._save_system_state('scan_status', self.scan_status)
            paused_list = self._load_system_state('paused_categories', [])
            self.paused_categories = set(paused_list)

        except Exception as e:
            logging.error(f"Failed to recover unfinished tasks: {e}", exc_info=True)
            db.rollback()
        finally:
            db.close()

    async def _flush_results(self, items: List[Dict]):
        # Create, use and close the session in the same background thread. The
        # result loop awaits each flush, preserving a single completion writer.
        context, events = await await_owned(asyncio.to_thread(lambda: asyncio.run(self._flush_results_db(items))))
        context.apply()
        for event, data in events:
            self._publish(event, data)

    async def _flush_results_db(self, items: List[Dict]):
        db = SessionLocal()
        context = CompletionContext(self)
        events = []
        try:
            # A commit can succeed at the DB while its acknowledgement is lost.
            # Retrying must not run completion callbacks for already finished
            # or cancelled rows, or duplicate downstream tasks and counters.
            live_ids = {row.id for row in db.query(Task.id).filter(
                Task.id.in_([item['task_id'] for item in items]),
                Task.status.notin_([TaskStatus.COMPLETED, TaskStatus.CANCELLED]),
            ).all()}
            items = [item for item in items if item['task_id'] in live_ids]
            # Group items by task_type (deferred PENDING retries skip completion hooks)
            items_by_type = {}
            for item in items:
                if item['status'] == TaskStatus.PENDING:
                    continue
                t_type = item['task_type']
                if t_type not in items_by_type:
                    items_by_type[t_type] = []
                items_by_type[t_type].append(item)

            # Call handle_completion for each strategy
            for t_type, type_items in items_by_type.items():
                strategy = TaskStrategyFactory.get_strategy(t_type)
                if strategy:
                    await strategy.handle_completion(context, type_items, db)

            task_ids_completed = []
            task_ids_failed = []
            task_ids_pending = []
            completed_task_events = {}

            # Tasks that should be preserved in DB after completion.
            # Only reference real TaskType members here — a non-existent
            # member raises AttributeError and crashes completion cleanup.
            PRESERVED_TASK_TYPES = {TaskType.DISCOVER_CHAPTERS, TaskType.RENDER_DAILY_FRAME, TaskType.SCAN_FOLDER,
                                    TaskType.ASSOCIATE_JOURNEYS, TaskType.REMOVE_GALLERY}

            for item in items:
                if item['status'] == TaskStatus.COMPLETED:
                    if item['task_type'] in PRESERVED_TASK_TYPES:
                        db.query(Task).filter(Task.id == item['task_id']).update({
                            'status': TaskStatus.COMPLETED.value,
                            'result': item.get('result') or {},
                            'error': None,
                        }, synchronize_session=False)
                    # Only delete if not in preserved types
                    if item['task_type'] not in PRESERVED_TASK_TYPES:
                        task_ids_completed.append(item['task_id'])
                    else:
                        logging.info(f"Preserving completed task {item['task_id']} of type {item['task_type']}")
                elif item['status'] == TaskStatus.PENDING:
                    task_ids_pending.append(item['task_id'])
                else:
                    task_ids_failed.append(item['task_id'])

            # Completion events are emitted after the rows are deleted. Keep a
            # snapshot first so consumers still receive the task target (for
            # example SCAN_ALBUM's album_id) and can invalidate the right UI.
            if task_ids_completed:
                completed_rows = db.query(Task).filter(Task.id.in_(task_ids_completed)).all()
                completed_task_events = {
                    row.id: {
                        'id': str(row.id),
                        'type': row.type,
                        'status': TaskStatus.COMPLETED.value,
                        'priority': row.priority,
                        'total_items': row.total_items or 0,
                        'processed_items': row.processed_items or 0,
                        'error': None,
                        'owner_id': str(row.owner_id) if row.owner_id else None,
                        'created_at': row.created_at.isoformat() if row.created_at else None,
                        'updated_at': datetime.now().isoformat(),
                        'payload': row.payload or {},
                    }
                    for row in completed_rows
                }

            if task_ids_completed:
                crud_task.delete_tasks_by_ids(db, task_ids_completed)

            if task_ids_pending:
                pending_mappings = []
                for item in items:
                    if item['status'] == TaskStatus.PENDING:
                        mapping = {
                            'id': item['task_id'],
                            'status': TaskStatus.PENDING,
                            'error': item.get('error'),
                            'next_retry_at': item.get('next_retry_at'),
                        }
                        if 'attempt_count' in item:
                            mapping['attempt_count'] = item['attempt_count']
                        if 'payload' in item:
                            mapping['payload'] = item['payload']
                        pending_mappings.append(mapping)
                if pending_mappings:
                    db.bulk_update_mappings(Task, pending_mappings)
                    pending_rows = db.query(Task).filter(Task.id.in_(task_ids_pending)).all()
                    for row in pending_rows:
                        events.append(('task.updated', {
                            'id': str(row.id),
                            'type': row.type,
                            'status': row.status,
                            'priority': row.priority,
                            'total_items': row.total_items or 0,
                            'processed_items': row.processed_items or 0,
                            'error': row.error,
                            'owner_id': str(row.owner_id) if row.owner_id else None,
                            'created_at': row.created_at.isoformat() if row.created_at else None,
                            'updated_at': row.updated_at.isoformat() if row.updated_at else None,
                            'payload': row.payload or {},
                            'attempt_count': row.attempt_count or 0,
                            'next_retry_at': row.next_retry_at.isoformat() if row.next_retry_at else None,
                        }))

            if task_ids_failed:
                # Update failed tasks
                failed_mappings = []
                for item in items:
                    if item['status'] == TaskStatus.FAILED:
                        mapping = {
                            'id': item['task_id'],
                            'status': TaskStatus.FAILED,
                            'error': item.get('error'),
                        }
                        if 'attempt_count' in item:
                            mapping['attempt_count'] = item['attempt_count']
                        failed_mappings.append(mapping)
                if failed_mappings:
                    db.bulk_update_mappings(Task, failed_mappings)
                    # Re-read to capture updated_at and notify SSE subscribers.
                    failed_rows = db.query(Task).filter(Task.id.in_(task_ids_failed)).all()
                    for row in failed_rows:
                        events.append(('task.updated', {
                            'id': str(row.id),
                            'type': row.type,
                            'status': row.status,
                            'priority': row.priority,
                            'total_items': row.total_items or 0,
                            'processed_items': row.processed_items or 0,
                            'error': row.error,
                            'owner_id': str(row.owner_id) if row.owner_id else None,
                            'created_at': row.created_at.isoformat() if row.created_at else None,
                            'updated_at': row.updated_at.isoformat() if row.updated_at else None,
                            'payload': row.payload or {},
                        }))
            # Build event snapshots before commit; publish only after success.
            for item in items:
                if item.get('status') == TaskStatus.COMPLETED:
                    event_data = completed_task_events.get(item['task_id'], {
                        'id': str(item['task_id']),
                        'type': item.get('task_type'),
                        'status': TaskStatus.COMPLETED.value,
                        'priority': 0,
                        'total_items': 0,
                        'processed_items': 0,
                        'error': None,
                        'owner_id': None,
                        'created_at': None,
                        'updated_at': datetime.now().isoformat(),
                        'payload': {},
                    })
                    events.append(('task.updated', event_data))
            db.commit()
            return context, events
        except Exception as e:
            logging.error(f"Failed to flush results: {e}", exc_info=True)
            db.rollback()
            raise
        finally:
            db.close()

    def add_task(self, db: Session, type: str, payload: dict, priority: int = None, owner_id: UUID = None):
        task = crud_task.add_task(db, type, payload, priority, owner_id)
        self.wake()
        return task

    def add_tasks(self, db: Session, tasks_data: List[Dict], owner_id: UUID = None):
        """Batch add tasks"""
        crud_task.add_tasks(db, tasks_data, owner_id)
        self.wake()
