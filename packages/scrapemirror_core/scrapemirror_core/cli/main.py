#!/usr/bin/env python3
"""
ScrapeMirror CLI — Typer-based command line interface.

Usage examples:
    sm scrape https://example.com
    sm list-templates
    sm run-workflow workflow.yaml
    sm proxy-status
    sm health
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Optional

try:
    import typer
    from rich.console import Console
    from rich.table import Table
    from rich.progress import Progress
    from rich import print as rprint
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False
    typer = None
    Console = None

app = typer.Typer(help="ScrapeMirror CLI — free, scalable web scraping framework")
console = Console()
log = logging.getLogger(__name__)


@app.command()
def scrape(
    url: str = typer.Argument(..., help="URL to scrape"),
    template: Optional[str] = typer.Option(None, "--template", "-t", help="Template ID to use"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Output file (default: stdout)"),
    format: str = typer.Option("json", "--format", "-f", help="Output format: json, jsonl, csv"),
    headless: bool = typer.Option(True, "--headless/--visible", help="Run browser in headless mode"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Verbose output"),
):
    """Scrape a URL and print extracted data."""
    if verbose:
        logging.basicConfig(level=logging.INFO)

    async def _scrape():
        try:
            from ..core.scraper import ScrapeMirror
            sm = ScrapeMirror()
            result = await sm.scrape(url, template_id=template, headless=headless)
            await sm.close()

            if output:
                Path(output).write_text(result.to_json() if format == "json" else str(result))
                console.print(f"[green]Saved to {output}[/green]")
            else:
                console.print_json(data=result.to_dict())
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            raise typer.Exit(1)

    asyncio.run(_scrape())


@app.command()
def templates(
    category: Optional[str] = typer.Option(None, "--category", help="Filter by category"),
    search: Optional[str] = typer.Option(None, "--search", help="Search templates"),
):
    """List available built-in templates."""
    from ..core.templates.built_in import BUILT_IN_TEMPLATES

    table = Table(title="ScrapeMirror Templates")
    table.add_column("ID", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Category", style="yellow")
    table.add_column("Tags", style="dim")

    templates_list = list(BUILT_IN_TEMPLATES.values())
    if category:
        templates_list = [t for t in templates_list if t.category == category]
    if search:
        q = search.lower()
        templates_list = [t for t in templates_list
                          if q in t.name.lower() or q in t.description.lower()
                          or any(q in tag for tag in t.tags)]

    for t in templates_list:
        table.add_row(t.id, t.name, t.category, ", ".join(t.tags[:5]))

    console.print(table)


@app.command()
def proxy_status():
    """Show current proxy pool status."""
    async def _status():
        try:
            from ..core.proxy_scraper import FreeProxyRotator
            rotator = FreeProxyRotator()
            await rotator.initialize()
            stats = rotator.stats
            await rotator.stop()

            table = Table(title="Proxy Pool Status")
            table.add_column("Metric", style="cyan")
            table.add_column("Value", style="green")
            for k, v in stats.items():
                table.add_row(k, str(v))
            console.print(table)
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")

    asyncio.run(_status())


@app.command()
def workflow(
    file: str = typer.Argument(..., help="Workflow YAML/JSON file"),
    data: Optional[str] = typer.Option(None, "--data", "-d", help="JSON initial data"),
):
    """Run a workflow from a YAML/JSON file."""
    async def _run():
        from ..core.events.workflow import WorkflowEngine, WorkflowStep
        from ..core.templates.schema import TemplateSchema

        path = Path(file)
        if path.suffix in (".yaml", ".yml"):
            import yaml
            config = yaml.safe_load(path.read_text())
        else:
            config = json.loads(path.read_text())

        steps = [WorkflowStep(**s) for s in config.get("steps", [])]
        initial = json.loads(data) if data else {}

        engine = WorkflowEngine()
        result = await engine.execute(steps, initial)

        console.print(f"[green]Workflow {result.id} — {result.status}[/green]")
        if result.error:
            console.print(f"[red]Error: {result.error}[/red]")

    asyncio.run(_run())


@app.command()
def health():
    """Check ScrapeMirror health — dependencies, services, connectivity."""
    checks = []

    # Python version
    checks.append(("Python version", sys.version_info >= (3, 9), sys.version.split()[0]))

    # Key imports
    for module, name in [
        ("httpx", "httpx"),
        ("playwright", "playwright"),
        ("apscheduler", "APScheduler"),
        ("beautifulsoup4", "BeautifulSoup"),
        ("pydantic", "pydantic"),
    ]:
        try:
            __import__(module)
            checks.append((name, True, "installed"))
        except ImportError:
            checks.append((name, False, "missing"))

    # Ollama
    try:
        import httpx
        resp = httpx.get("http://localhost:11434/api/tags", timeout=5)
        checks.append(("Ollama", resp.status_code == 200, f"HTTP {resp.status_code}"))
    except Exception as e:
        checks.append(("Ollama", False, f"offline — {e}"))

    # Browser
    try:
        from playwright.async_api import async_playwright
        checks.append(("Playwright", True, "available"))
    except Exception:
        checks.append(("Playwright", False, "not installed"))

    table = Table(title="ScrapeMirror Health Check")
    table.add_column("Component", style="cyan")
    table.add_column("Status", style="green")
    table.add_column("Details", style="dim")
    for name, ok, detail in checks:
        status = "[green]OK[/green]" if ok else "[red]FAIL[/red]"
        table.add_row(name, status, str(detail))

    console.print(table)


@app.command()
def init(
    project: str = typer.Argument(".", help="Project directory to initialize"),
):
    """Initialize ScrapeMirror in a project directory."""
    project_path = Path(project)
    project_path.mkdir(parents=True, exist_ok=True)

    # Create config directory structure
    (project_path / "templates").mkdir(exist_ok=True)
    (project_path / "workflows").mkdir(exist_ok=True)
    (project_path / "output").mkdir(exist_ok=True)

    # Create config file
    config = {
        "scrapemirror_version": "1.0.0",
        "default_output_dir": "./output",
        "templates_dir": "./templates",
        "workflows_dir": "./workflows",
        "proxy": {
            "enabled": True,
            "rotation": "random",
            "max_latency_ms": 5000,
            "scrape_interval_minutes": 30,
        },
        "stealth": {
            "rotate_user_agent": True,
            "randomize_viewport": True,
            "use_stealth_js": True,
        },
        "rate_limit": {
            "requests_per_second": 1.0,
        },
    }

    config_path = project_path / "scrapemirror.yaml"
    config_path.write_text(json.dumps(config, indent=2))
    console.print(f"[green]Initialized ScrapeMirror at {project_path}[/green]")
    console.print(f"Config: {config_path}")


def run():
    app()


if __name__ == "__main__":
    run()
