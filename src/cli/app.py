"""Command-line interface.

Sub-commands:
    generate    build a test from one or more JIRA keys
    run         execute tests (by JIRA key / marker / path)
    sync-jira   dry-run: fetch a JIRA ticket and display parsed DSL
    cache       manage the AI cache (clear/list)
    validate    parse+transform without writing files
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.ai.cache.ai_cache import AICache
from src.config import get_settings
from src.core.errors import IntelliQAError
from src.core.logger import get_logger, init_logging
from src.generator.orchestrator import GeneratorOrchestrator
from src.jira.client import JiraClient

app = typer.Typer(
    add_completion=False,
    help="IntelliQA -- enterprise Playwright + AI test automation.",
    no_args_is_help=True,
)
cache_app = typer.Typer(help="Manage the AI/code cache.", no_args_is_help=True)
app.add_typer(cache_app, name="cache")

console = Console()


# =============================================================================
# generate
# =============================================================================
@app.command("generate")
def generate(
    jira_keys: list[str] = typer.Argument(..., help="One or more JIRA/RTM keys."),
) -> None:
    """Generate Python Playwright tests from JIRA tickets."""
    init_logging()
    orch = GeneratorOrchestrator()
    log = get_logger("cli.generate")

    table = Table(title="Generation results", show_lines=True)
    table.add_column("JIRA", style="cyan", no_wrap=True)
    table.add_column("Strategy", style="magenta")
    table.add_column("Provider", style="yellow")
    table.add_column("File")
    table.add_column("Status")

    exit_code = 0
    for key in jira_keys:
        try:
            report = orch.generate(key)
            status = "OK" if report.validation.ok else "NEEDS REVIEW"
            table.add_row(
                key,
                report.strategy,
                report.provider,
                str(report.file.relative_to(get_settings().project_root)),
                status,
            )
            if report.validation.warnings:
                log.warning(f"{key} warnings: {report.validation.warnings}")
        except IntelliQAError as exc:
            exit_code = 1
            table.add_row(key, "-", "-", "-", f"FAILED: {exc}")
        except Exception as exc:  # noqa: BLE001
            exit_code = 1
            log.exception(f"Unexpected error generating {key}")
            table.add_row(key, "-", "-", "-", f"CRASH: {exc}")

    console.print(table)
    raise typer.Exit(code=exit_code)


# =============================================================================
# run
# =============================================================================
@app.command("run")
def run(
    jira_key: str | None = typer.Argument(None, help="Run tests tagged with this JIRA key."),
    suite: str | None = typer.Option(None, "--suite", help="pytest marker, e.g. smoke / regression."),
    path: str | None = typer.Option(None, "--path", help="Restrict test discovery to a path."),
    headed: bool = typer.Option(False, "--headed", help="Force headed browser for this run."),
    extra: list[str] = typer.Option([], "--pytest-arg", "-k", help="Extra raw pytest args."),
) -> None:
    """Execute tests through pytest (deterministic -- no AI at runtime)."""
    init_logging()
    settings = get_settings()

    cmd: list[str] = [sys.executable, "-m", "pytest"]

    if path:
        cmd.append(path)
    if suite:
        cmd.extend(["-m", suite])
    if jira_key:
        # Keyword match on the JIRA id -- generated filenames always contain
        # it, and the @pytest.mark.jira("...") id is visible to -k as well.
        cmd.extend(["-k", jira_key.replace("-", "_")])

    cmd.extend(extra)

    env_overrides = {}
    if headed:
        env_overrides["HEADLESS"] = "false"

    console.print(Panel.fit(" ".join(cmd), title="pytest", border_style="cyan"))
    import os
    env = {**os.environ, **env_overrides}
    result = subprocess.run(cmd, env=env, cwd=str(settings.project_root))
    raise typer.Exit(code=result.returncode)


# =============================================================================
# sync-jira
# =============================================================================
@app.command("sync-jira")
def sync_jira(jira_key: str = typer.Argument(..., help="JIRA key to inspect.")) -> None:
    """Fetch a JIRA ticket and print the DSL that would be produced (dry-run)."""
    init_logging()
    orch = GeneratorOrchestrator()
    try:
        dsl = orch.validate_only(jira_key)
    except IntelliQAError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    console.print(
        Panel.fit(
            json.dumps(dsl.model_dump(mode="json"), indent=2),
            title=f"{jira_key} DSL  (deterministic={dsl.deterministic()})",
            border_style="green" if dsl.deterministic() else "yellow",
        )
    )


# =============================================================================
# validate
# =============================================================================
@app.command("validate")
def validate(jira_key: str = typer.Argument(..., help="JIRA key.")) -> None:
    """Validate that a JIRA ticket can be transformed into a DSL."""
    init_logging()
    orch = GeneratorOrchestrator()
    try:
        dsl = orch.validate_only(jira_key)
    except IntelliQAError as exc:
        console.print(f"[red]INVALID:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]OK[/green] -- {len(dsl.steps)} steps, deterministic={dsl.deterministic()}")


# =============================================================================
# jira health
# =============================================================================
@app.command("jira-check")
def jira_check() -> None:
    """Verify JIRA credentials/connectivity."""
    init_logging()
    client = JiraClient()
    ok = client.health_check()
    if ok:
        console.print("[green]JIRA reachable[/green]")
    else:
        console.print("[yellow]JIRA not configured -- operating in stub mode[/yellow]")


# =============================================================================
# cache sub-commands
# =============================================================================
@cache_app.command("clear")
def cache_clear() -> None:
    """Remove every cached AI/generator entry."""
    init_logging()
    removed = AICache().clear()
    console.print(f"[green]cleared {removed} entries[/green]")


@cache_app.command("list")
def cache_list() -> None:
    """List cache entries."""
    init_logging()
    cache = AICache()
    entries = sorted(Path(cache.root).glob("*.json"))
    if not entries:
        console.print("[yellow]cache empty[/yellow]")
        return
    table = Table(title="AI cache")
    table.add_column("Key", style="cyan")
    table.add_column("JIRA", style="magenta")
    table.add_column("Provider")
    table.add_column("Created")
    for p in entries:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            table.add_row(
                data["key"][:12] + "...",
                data.get("jira_key", ""),
                data.get("provider", ""),
                data.get("created_at", ""),
            )
        except Exception:  # noqa: BLE001
            continue
    console.print(table)
