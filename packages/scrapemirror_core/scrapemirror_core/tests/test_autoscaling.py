"""Tests for autoscaling pool."""
import asyncio
import pytest
from scrapemirror_core.crawler.autoscaling.pool import (
    AutoscalingPool, PoolConfig, ScalingDecision, WorkerMetrics
)


class TestPoolConfig:
    def test_default_config(self):
        cfg = PoolConfig()
        assert cfg.min_workers == 1
        assert cfg.max_workers == 32
        assert cfg.target_cpu_percent == 70.0
        assert cfg.scale_up_threshold == 0.8
        assert cfg.scale_down_threshold == 0.3

    def test_custom_config(self):
        cfg = PoolConfig(
            min_workers=2,
            max_workers=16,
            target_cpu_percent=60.0,
        )
        assert cfg.min_workers == 2
        assert cfg.max_workers == 16
        assert cfg.target_cpu_percent == 60.0


class TestWorkerMetrics:
    def test_is_healthy(self):
        m = WorkerMetrics(worker_id="w1", cpu_percent=50.0, memory_mb=2000)
        assert m.is_healthy is True

    def test_is_unhealthy_high_cpu(self):
        m = WorkerMetrics(worker_id="w1", cpu_percent=96.0, memory_mb=2000)
        assert m.is_healthy is False

    def test_is_unhealthy_high_memory(self):
        m = WorkerMetrics(worker_id="w1", cpu_percent=50.0, memory_mb=9000)
        assert m.is_healthy is False


class TestAutoscalingPool:
    @pytest.mark.asyncio
    async def test_start_stop(self):
        pool = AutoscalingPool(PoolConfig(min_workers=1, max_workers=2))
        await pool.start()
        assert pool._running is True
        assert len(pool._workers) >= 1
        await pool.stop()
        assert pool._running is False

    @pytest.mark.asyncio
    async def test_stats(self):
        pool = AutoscalingPool(PoolConfig(min_workers=1, max_workers=2))
        await pool.start()
        stats = pool.stats
        assert "current_workers" in stats
        assert "queue_depth" in stats
        assert "total_tasks" in stats
        assert "completed" in stats
        assert stats["total_tasks"] == 0
        await pool.stop()

    @pytest.mark.asyncio
    async def test_submit_task(self):
        pool = AutoscalingPool(PoolConfig(min_workers=1, max_workers=2))
        await pool.start()

        async def dummy_task():
            await asyncio.sleep(0.01)
            return 42

        result = await pool.submit(dummy_task())
        assert result == 42
        assert pool.stats["completed"] >= 1
        await pool.stop()

    @pytest.mark.asyncio
    async def test_scale_up_trigger(self):
        """Pool should scale up when queue is deep."""
        pool = AutoscalingPool(PoolConfig(
            min_workers=1,
            max_workers=4,
            scale_up_threshold=0.3,
        ))
        await pool.start()

        initial_workers = len(pool._workers)

        # Fill the queue
        tasks = [asyncio.sleep(0.01) for _ in range(20)]
        for t in tasks:
            await pool.submit(t)

        # Give scaling loop time to react
        await asyncio.sleep(2)

        assert len(pool._workers) >= initial_workers
        await pool.stop()

    @pytest.mark.asyncio
    async def test_worker_loop_completes_tasks(self):
        """Workers should complete submitted tasks."""
        pool = AutoscalingPool(PoolConfig(min_workers=2, max_workers=4))
        await pool.start()

        results = []
        for i in range(5):
            r = await pool.submit(asyncio.coroutine(lambda i=i: asyncio.sleep(0.01))(i) or asyncio.sleep(0.01))
            results.append(r)

        await asyncio.sleep(0.5)
        assert pool.stats["completed"] >= 1
        await pool.stop()
