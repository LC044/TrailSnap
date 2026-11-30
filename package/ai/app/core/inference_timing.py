import logging
from contextlib import contextmanager
from time import perf_counter

from app.config import settings

logger = logging.getLogger(__name__)


class InferenceTiming:
    def __init__(self):
        self.enabled = settings.AI_LOG_INFERENCE_TIMINGS and logger.isEnabledFor(logging.INFO)
        self.stages = {}

    @contextmanager
    def stage(self, name):
        if not self.enabled:
            yield
            return
        start = perf_counter()
        try:
            yield
        finally:
            self.stages[name] = self.stages.get(name, 0) + (perf_counter() - start) * 1000

    def log(self, task, items, **fields):
        if self.enabled:
            timings = {f"{name}_ms": round(value, 2) for name, value in self.stages.items()}
            logger.info("Inference timings task=%s items=%d stages=%s details=%s", task, items, timings, fields)
