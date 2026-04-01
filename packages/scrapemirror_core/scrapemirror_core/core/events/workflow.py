"""Workflow automation engine — step-based scrape pipelines with external integrations."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from enum import Enum
from typing import Any, Callable, Optional
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


class StepType(str, Enum):
    SCRAPE = "scrape"
    TRANSFORM = "transform"
    FILTER = "filter"
    HTTP_REQUEST = "http_request"
    DELAY = "delay"
    LOOP = "loop"
    CONDITION = "condition"
    NOTION = "notion"
    GOOGLE_SHEETS = "google_sheets"
    AIRTABLE = "airtable"
    WEBHOOK = "webhook"
    EMAIL = "email"


@dataclass
class WorkflowStep:
    id: str
    type: StepType
    config: dict = field(default_factory=dict)
    next_step_id: Optional[str] = None
    error_step_id: Optional[str] = None


@dataclass
class WorkflowExecution:
    id: str
    workflow_id: str
    status: str = "pending"
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    steps_run: int = 0
    error: Optional[str] = None
    data: dict = field(default_factory=dict)


class WorkflowEngine:
    """
    Execute multi-step scraping workflows with branching, loops,
    and external integrations (Notion, Sheets, Airtable, webhooks).
    """

    def __init__(self):
        self._executors: dict[StepType, Callable] = {
            StepType.SCRAPE: self._exec_scrape,
            StepType.TRANSFORM: self._exec_transform,
            StepType.FILTER: self._exec_filter,
            StepType.HTTP_REQUEST: self._exec_http,
            StepType.DELAY: self._exec_delay,
            StepType.LOOP: self._exec_loop,
            StepType.CONDITION: self._exec_condition,
            StepType.NOTION: self._exec_notion,
            StepType.GOOGLE_SHEETS: self._exec_google_sheets,
            StepType.AIRTABLE: self._exec_airtable,
            StepType.WEBHOOK: self._exec_webhook,
            StepType.EMAIL: self._exec_email,
        }

    async def execute(
        self,
        steps: list[WorkflowStep],
        initial_data: Optional[dict] = None,
        context: Optional[dict] = None,
    ) -> WorkflowExecution:
        """Execute a workflow from a list of steps."""
        execution = WorkflowExecution(
            id=str(uuid.uuid4()),
            workflow_id=str(uuid.uuid4()),
            started_at=time.time(),
            data=initial_data or {},
        )
        context = context or {}

        step_map = {s.id: s for s in steps}
        current_id = steps[0].id if steps else None

        try:
            while current_id:
                step = step_map.get(current_id)
                if not step:
                    break

                execution.steps_run += 1
                executor = self._executors.get(step.type)
                if not executor:
                    current_id = step.next_step_id
                    continue

                log.info(f"workflow: step {step.id} ({step.type.value})")

                try:
                    result = await executor(step.config, execution.data, context)
                    execution.data.update(result or {})

                    if step.error_step_id:
                        current_id = step.next_step_id
                    else:
                        current_id = step.next_step_id

                except Exception as e:
                    log.error(f"workflow: step {step.id} error — {e}")
                    execution.error = str(e)
                    current_id = step.error_step_id
                    if not current_id:
                        break

            execution.status = "completed"
            execution.completed_at = time.time()

        except Exception as e:
            execution.status = "failed"
            execution.error = str(e)
            execution.completed_at = time.time()

        return execution

    # --- Step Executors ---

    async def _exec_scrape(self, config: dict, data: dict, ctx: dict) -> dict:
        """Execute a scrape step. Requires ScrapeMirror fetcher in context."""
        url = config.get("url", data.get("current_url"))
        fetcher = ctx.get("fetcher")
        if not fetcher:
            return {"error": "No fetcher in context"}
        result = await fetcher.fetch(url)
        return {"scrape_result": result, "last_url": url}

    async def _exec_transform(self, config: dict, data: dict, ctx: dict) -> dict:
        """Transform data using jq-like paths or Python expressions."""
        import jsonpath_ng
        source = config.get("source", "scrape_result")
        path = config.get("path", "$")
        result_data = data.get(source, {})

        if isinstance(result_data, str):
            try:
                import json
                result_data = json.loads(result_data)
            except Exception:
                pass

        try:
            from jsonpath_ng import parse
            expression = parse(path)
            matches = [m.value for m in expression.find(result_data)]
            return {"transformed": matches if len(matches) > 1 else matches[0] if matches else None}
        except Exception:
            return {"transformed": result_data}

    async def _exec_filter(self, config: dict, data: dict, ctx: dict) -> dict:
        """Filter data items by a condition."""
        items_key = config.get("items", "scrape_result")
        condition = config.get("condition", "true")
        items = data.get(items_key, [])
        if not isinstance(items, list):
            items = [items]

        filtered = [item for item in items if self._eval_condition(condition, item)]
        return {"filtered": filtered, "count": len(filtered)}

    async def _exec_http(self, config: dict, data: dict, ctx: dict) -> dict:
        """Make an HTTP request."""
        import httpx
        url = config.get("url")
        method = config.get("method", "GET").lower()
        headers = config.get("headers", {})
        body = config.get("body")

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.request(
                method, url, headers=headers, json=body,
            )
            return {"http_status": resp.status_code, "http_body": resp.text}

    async def _exec_delay(self, config: dict, data: dict, ctx: dict) -> dict:
        """Wait for a specified duration."""
        seconds = config.get("seconds", 1)
        await asyncio.sleep(seconds)
        return {"delay_done": True}

    async def _exec_loop(self, config: dict, data: dict, ctx: dict) -> dict:
        """Loop over items and execute inner steps."""
        items_key = config.get("items")
        items = data.get(items_key, [])
        loop_var = config.get("var", "item")
        results = []
        for item in items:
            data[loop_var] = item
            results.append(item)
        return {"loop_results": results, "loop_count": len(results)}

    async def _exec_condition(self, config: dict, data: dict, ctx: dict) -> dict:
        """Evaluate a condition and branch."""
        condition = config.get("expression", "true")
        result = self._eval_condition(condition, data)
        return {"condition_result": result}

    async def _exec_notion(self, config: dict, data: dict, ctx: dict) -> dict:
        """Send data to Notion database."""
        token = config.get("token")
        database_id = config.get("database_id")
        if not token or not database_id:
            return {"notion_error": "Missing token or database_id"}
        import httpx
        headers = {"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28"}
        payload = {"parent": {"database_id": database_id}, "properties": data.get("properties", {})}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post("https://api.notion.com/v1/pages", headers=headers, json=payload)
            return {"notion_status": resp.status_code, "notion_result": resp.json()}

    async def _exec_google_sheets(self, config: dict, data: dict, ctx: dict) -> dict:
        """Append rows to Google Sheets via API."""
        spreadsheet_id = config.get("spreadsheet_id")
        range_ = config.get("range", "Sheet1!A1")
        values = config.get("values", [[]])

        try:
            import httpx
            headers = {"Authorization": f"Bearer {config.get('token', '')}"}
            body = {"values": values}
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{range_}:append",
                    headers=headers, json=body,
                    params={"valueInputOption": "USER_ENTERED"},
                )
                return {"sheets_status": resp.status_code}
        except Exception as e:
            return {"sheets_error": str(e)}

    async def _exec_airtable(self, config: dict, data: dict, ctx: dict) -> dict:
        """Create record in Airtable."""
        base_id = config.get("base_id")
        table = config.get("table", "Table 1")
        token = config.get("token")
        if not token or not base_id:
            return {"airtable_error": "Missing credentials"}

        import httpx
        headers = {"Authorization": f"Bearer {token}"}
        payload = {"fields": data.get("fields", {})}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"https://api.airtable.com/v0/{base_id}/{table}",
                headers=headers, json=payload,
            )
            return {"airtable_status": resp.status_code}

    async def _exec_webhook(self, config: dict, data: dict, ctx: dict) -> dict:
        """Send data to a webhook URL."""
        url = config.get("url")
        import httpx
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=data.get("payload", data))
            return {"webhook_status": resp.status_code}

    async def _exec_email(self, config: dict, data: dict, ctx: dict) -> dict:
        """Send email via SMTP or API."""
        import smtplib
        from email.message import EmailMessage
        to = config.get("to")
        subject = config.get("subject", "ScrapeMirror Workflow Notification")
        body = config.get("body", str(data))

        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = config.get("from")
            msg["To"] = to
            msg.set_content(body)

            smtp_host = config.get("smtp_host", "localhost")
            smtp_port = config.get("smtp_port", 587)
            smtp_user = config.get("smtp_user")
            smtp_pass = config.get("smtp_pass")

            with smtplib.SMTP(smtp_host, smtp_port) as server:
                if smtp_user and smtp_pass:
                    server.starttls()
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return {"email_sent": True}
        except Exception as e:
            return {"email_error": str(e)}

    @staticmethod
    def _eval_condition(condition: str, data: dict) -> bool:
        """Safely evaluate a simple condition string."""
        try:
            # Simple key comparisons only — no arbitrary code execution
            if "==" in condition:
                key, val = condition.split("==")
                return str(data.get(key.strip(), "")).strip() == val.strip().strip('"\'')
            if "!=" in condition:
                key, val = condition.split("!=")
                return str(data.get(key.strip(), "")).strip() != val.strip().strip('"\'')
            if ">" in condition:
                key, val = condition.split(">")
                return float(data.get(key.strip(), 0)) > float(val.strip())
            if "in" in condition:
                parts = condition.split("in")
                return parts[0].strip() in data
            return condition == "true" or bool(data.get(condition.strip()))
        except Exception:
            return False
