"""Autoscaling pool — dynamically adjusts concurrency based on CPU/memory/queue depth."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine, Optional

log = logging.getLogger(__name__)


class ScalingDecision(str, Enum):
    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    HOLD = "hold"


@dataclass
class WorkerMetrics:
    worker_id: str
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    tasks_completed: int = 0
    tasks_failed: int = 0
    avg_latency_ms: float = 0.0
    last_sample: float = field(default_factory=time.time)

    @property
    def is_healthy(self) -> bool:
        return self.cpu_percent < 95 and self.memory_mb < 8000


@dataclass
class PoolConfig:
    """Autoscaling pool configuration."""
    min_workers: int = 1
    max_workers: int = 32
    target_cpu_percent: float = 70.0
    target_memory_mb: float = 6000.0
    max_queue_size: int = 1000
    scale_up_threshold: float = 0.8
    scale_down_threshold: float = 0.3
    scale_up_cooldown_seconds: float = 30.0
    scale_down_cooldown_seconds: float = 120.0
    metrics_interval_seconds: float = 5.0
    max_tasks_per_worker: int = 500


class AutoscalingPool:
    """
    CPU/memory-aware task scheduler inspired by Crawlee's AutoScaler.

    Dynamically adjusts the number of concurrent workers based on:
    - System CPU usage
    - Available memory
    - Task queue depth
    - Per-worker health and throughput

    No external dependencies — pure asyncio + psutil.
    """

    def __init__(self, config: Optional[PoolConfig] = None):
        self.config = config or PoolConfig()
        self._workers: dict[int, asyncio.Task] = {}
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=self.config.max_queue_size)
        self._metrics: dict[int, WorkerMetrics] = {}
        self._lock = asyncio.Lock()
        self._running = False
        self._current_workers = 0
        self._total_tasks = 0
        self._completed_tasks = 0
        self._failed_tasks = 0
        self._last_scale_action = 0.0
        self._last_scale_direction: Optional[ScalingDecision] = None
        self._task_semaphore: Optional[asyncio.Semaphore] = None
        self._psutil_available = None

    async def start(self) -> None:
        """Start the autoscaling pool."""
        self._running = True
        self._task_semaphore = asyncio.Semaphore(self.config.min_workers)
        await self._ensure_workers(self.config.min_workers)
        asyncio.create_task(self._scaling_loop())
        asyncio.create_task(self._metrics_collector())
        log.info(f"autoscaling_pool: started with {self.config.min_workers} workers")

    async def stop(self) -> None:
        """Stop the pool gracefully."""
        self._running = False
        async with self._lock:
            for task in list(self._workers.values()):
                task.cancel()
            self._workers.clear()
        log.info(f"autoscaling_pool: stopped. Total: {self._completed_tasks} done, {self._failed_tasks} failed")

    async def submit(self, coro: Coroutine) -> Any:
        """Submit a task to the pool."""
        if not self._running:
            raise RuntimeError("Pool not running")

        await self._queue.put(coro)
        self._total_tasks += 1

        # Trigger scaling check
        await self._maybe_scale()

        try:
            result = await asyncio.wait_for(
                self._task_semaphore.acquire(),
                timeout=60.0,
            )
            self._task_semaphore.release()
            return result
        except asyncio.TimeoutError:
            raise RuntimeError("Pool queue full, task timed out waiting for slot")

    async def _worker_loop(self, worker_id: int) -> None:
        """Each worker continuously pulls tasks from the queue."""
        local_completed = 0
        local_failed = 0

        while self._running:
            try:
                # Wait for available slot
                async with self._lock:
                    pass

                # Get next task
                try:
                    coro = await asyncio.wait_for(self._queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    continue

                start = time.time()
                try:
                    result = await coro
                    local_completed += 1
                    self._completed_tasks += 1
                    latency_ms = (time.time() - start) * 1000

                    async with self._lock:
                        if worker_id in self._metrics:
                            m = self._metrics[worker_id]
                            m.tasks_completed += 1
                            n = m.tasks_completed
                            m.avg_latency_ms = (m.avg_latency_ms * (n - 1) + latency_ms) / n

                except Exception as e:
                    local_failed += 1
                    self._failed_tasks += 1
                    log.warning(f"autoscaling_pool: worker {worker_id} task failed — {e}")

                self._queue.task_done()

                # Check if worker should retire
                if local_completed + local_failed >= self.config.max_tasks_per_worker:
                    log.info(f"autoscaling_pool: worker {worker_id} reached max_tasks, retiring")
                    break

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"autoscaling_pool: worker {worker_id} error — {e}")

        async with self._lock:
            self._workers.pop(worker_id, None)
            self._metrics.pop(worker_id, None)
        log.info(f"autoscaling_pool: worker {worker_id} exited ({local_completed} done, {local_failed} failed)")

    async def _ensure_workers(self, count: int) -> None:
        """Ensure we have exactly `count` workers running."""
        async with self._lock:
            while len(self._workers) < count:
                worker_id = len(self._workers)
                task = asyncio.create_task(self._worker_loop(worker_id))
                self._workers[worker_id] = task
                self._metrics[worker_id] = WorkerMetrics(worker_id=str(worker_id))

    async def _maybe_scale(self) -> None:
        """Check metrics and scale if needed."""
        now = time.time()

        # Respect cooldown
        cooldown = (
            self.config.scale_down_cooldown_seconds
            if self._last_scale_direction == ScalingDecision.SCALE_DOWN
            else self.config.scale_up_cooldown_seconds
        )
        if now - self._last_scale_action < cooldown:
            return

        decision, target = await self._compute_scaling()

        if decision != ScalingDecision.HOLD:
            self._last_scale_action = now
            self._last_scale_direction = decision
            self._task_semaphore = asyncio.Semaphore(target)
            await self._ensure_workers(target)
            log.info(f"autoscaling_pool: {decision.value} — {target} workers")

    async def _compute_scaling(self) -> tuple[ScalingDecision, int]:
        """Compute the next scaling action based on current metrics."""
        # Get system metrics
        cpu, mem = await self._get_system_metrics()
        queue_depth = self._queue.qsize()

        # Average worker metrics
        avg_cpu = sum(m.cpu_percent for m in self._metrics.values()) / max(len(self._metrics), 1)
        total_tasks_inflight = self._total_tasks - self._completed_tasks - self._failed_tasks

        # Decision logic
        cpu_ratio = avg_cpu / 100.0
        mem_ratio = mem / self.config.target_memory_mb
        queue_ratio = queue_depth / max(self.config.max_queue_size, 1)

        current = len(self._workers)

        # Scale up conditions
        if (
            (cpu_ratio > self.config.scale_up_threshold) or
            (queue_ratio > self.config.scale_up_threshold) or
            (queue_depth > current * 5 and current < self.config.max_workers)
        ):
            new_count = min(current + max(1, current // 4), self.config.max_workers)
            return ScalingDecision.SCALE_UP, new_count

        # Scale down conditions
        if (
            cpu_ratio < self.config.scale_down_threshold and
            queue_depth < current * 2 and
            current > self.config.min_workers
        ):
            new_count = max(current - max(1, current // 4), self.config.min_workers)
            return ScalingDecision.SCALE_DOWN, new_count

        return ScalingDecision.HOLD, current

    async def _get_system_metrics(self) -> tuple[float, float]:
        """Get current CPU and memory usage."""
        if self._psutil_available is None:
            try:
                import psutil
                self._psutil_available = True
            except ImportError:
                self._psutil_available = False

        if self._psutil_available:
            try:
                import psutil
                return psutil.cpu_percent(interval=0.1), psutil.virtual_memory().used / (1024 ** 2)
            except Exception:
                pass

        # Fallback: estimate from queue depth
        cpu_estimate = min(90.0, (self._queue.qsize() / max(self.config.max_queue_size, 1)) * 100)
        return cpu_estimate, 0.0

    async def _scaling_loop(self) -> None:
        """Periodically re-evaluate scaling."""
        while self._running:
            await asyncio.sleep(self.config.metrics_interval_seconds)
            if self._running:
                await self._maybe_scale()

    async def _metrics_collector(self) -> None:
        """Periodically collect worker metrics."""
        while self._running:
            await asyncio.sleep(self.config.metrics_interval_seconds)
            if not self._running:
                break

            if self._psutil_available is None:
                try:
                    import psutil
                    self._psutil_available = True
                except ImportError:
                    self._psutil_available = False

            if self._psutil_available:
                try:
                    import psutil
                    overall_cpu = psutil.cpu_percent(interval=0.1)
                    overall_mem = psutil.virtual_memory().used / (1024 ** 2)
                    for mid, m in self._metrics.items():
                        m.cpu_percent = overall_cpu / max(len(self._metrics), 1)
                        m.memory_mb = overall_mem / max(len(self._metrics), 1)
                        m.last_sample = time.time()
                except Exception:
                    pass

    @property
    def stats(self) -> dict:
        return {
            "current_workers": len(self._workers),
            "queue_depth": self._queue.qsize(),
            "total_tasks": self._total_tasks,
            "completed": self._completed_tasks,
            "failed": self._failed_tasks,
            "in_flight": self._total_tasks - self._completed_tasks - self._failed_tasks,
            "last_scale": self._last_scale_direction.value if self._last_scale_direction else "none",
        }
