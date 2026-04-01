"""Tests for workflow engine."""
import pytest
from scrapemirror_core.core.events.workflow import (
    WorkflowEngine, WorkflowStep, StepType
)


class TestWorkflowEngine:
    @pytest.mark.asyncio
    async def test_simple_scrape_step_placeholder(self):
        """Workflow engine should execute a scrape step with context."""
        engine = WorkflowEngine()

        async def fake_fetcher(url):
            return {"content": f"scraped: {url}", "status": 200}

        steps = [
            WorkflowStep(
                id="1",
                type=StepType.SCRAPE,
                config={"url": "https://example.com"},
                next_step_id=None,
            )
        ]

        execution = await engine.execute(
            steps,
            initial_data={"urls": ["https://example.com"]},
            context={"fetcher": type("obj", (object,), {"fetch": fake_fetcher})()},
        )

        assert execution.status == "completed"
        assert execution.steps_run >= 1

    @pytest.mark.asyncio
    async def test_delay_step(self):
        """Delay step should pause execution."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(id="1", type=StepType.DELAY, config={"seconds": 0.05}, next_step_id=None)
        ]
        execution = await engine.execute(steps)
        assert execution.status == "completed"

    @pytest.mark.asyncio
    async def test_http_request_step(self):
        """HTTP request step should make requests."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(
                id="1",
                type=StepType.HTTP_REQUEST,
                config={
                    "url": "https://httpbin.org/get",
                    "method": "GET",
                },
                next_step_id=None,
            )
        ]
        execution = await engine.execute(steps)
        assert execution.status == "completed"
        assert "http_status" in execution.data

    @pytest.mark.asyncio
    async def test_webhook_step(self):
        """Webhook step should send to URL (will fail but shouldn't crash)."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(
                id="1",
                type=StepType.WEBHOOK,
                config={"url": "https://httpbin.org/post"},
                next_step_id=None,
            )
        ]
        execution = await engine.execute(steps)
        assert execution.status in ("completed", "failed")
        # Should have attempted the webhook
        assert "webhook_status" in execution.data or "error" in execution.data

    @pytest.mark.asyncio
    async def test_filter_step(self):
        """Filter step should filter items by condition."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(
                id="1",
                type=StepType.FILTER,
                config={
                    "items": "items",
                    "condition": "active==true",
                },
                next_step_id=None,
            )
        ]
        items = [
            {"name": "A", "active": True},
            {"name": "B", "active": False},
            {"name": "C", "active": True},
        ]
        execution = await engine.execute(
            steps,
            initial_data={"items": items}
        )
        assert execution.data["count"] == 2

    @pytest.mark.asyncio
    async def test_transform_step(self):
        """Transform step should extract data paths."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(
                id="1",
                type=StepType.TRANSFORM,
                config={
                    "source": "scrape_result",
                    "path": "$.data.items[*].name",
                },
                next_step_id=None,
            )
        ]
        execution = await engine.execute(
            steps,
            initial_data={
                "scrape_result": {
                    "data": {
                        "items": [
                            {"name": "Alice"},
                            {"name": "Bob"},
                        ]
                    }
                }
            }
        )
        # Transform should have extracted names
        assert execution.data.get("transformed") is not None

    @pytest.mark.asyncio
    async def test_loop_step(self):
        """Loop step should iterate over items."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(
                id="1",
                type=StepType.LOOP,
                config={"items": "urls", "var": "url"},
                next_step_id=None,
            )
        ]
        execution = await engine.execute(
            steps,
            initial_data={"urls": ["https://a.com", "https://b.com"]}
        )
        assert execution.data["loop_count"] == 2

    @pytest.mark.asyncio
    async def test_email_step_with_no_config(self):
        """Email step should handle missing config gracefully."""
        engine = WorkflowEngine()
        steps = [
            WorkflowStep(
                id="1",
                type=StepType.EMAIL,
                config={"to": "test@example.com", "smtp_host": "invalid-host"},
                next_step_id=None,
            )
        ]
        execution = await engine.execute(steps)
        # Should complete even with bad SMTP (will error but not crash)
        assert execution.steps_run == 1
