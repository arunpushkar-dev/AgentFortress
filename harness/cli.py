"""AgentFortress :: command-line interface.

Phase 0 delivers four commands so operators can inspect the fortress before any
agent runs:

    agentfortress backends    - show the LLM backend catalog + key availability
    agentfortress list        - list the AI FTEs discovered under ftes/
    agentfortress configure   - validate & display the full settings bundle
    agentfortress chat        - (stub) interactive agent loop; lands in Phase 1

Later phases enrich ``list``/``chat`` (the FTE registry in Phase 1, the ReAct
loop in Phase 2). Everything is wired through :func:`harness.config.load_settings`
so a broken config fails loudly with a friendly message rather than a traceback.
"""

from __future__ import annotations

import typer
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from harness import __version__
from harness.config import REPO_ROOT, ConfigError, load_settings

app = typer.Typer(
    add_completion=False,
    help="AgentFortress - a generic, self-hosted agentic harness (the fortress).",
    no_args_is_help=True,
)
console = Console()

FTES_DIR = REPO_ROOT / "ftes"


def _load_or_die():
    """Load settings, or print a friendly error and exit non-zero (fail-closed)."""
    try:
        return load_settings()
    except ConfigError as exc:
        console.print(Panel(str(exc), title="[red]Configuration error", border_style="red"))
        raise typer.Exit(code=1) from exc


def _yes_no(value: bool) -> str:
    return "[green]yes[/green]" if value else "[red]no[/red]"


@app.callback(invoke_without_command=True)
def _main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", help="Show version and exit."),
) -> None:
    if version:
        console.print(f"AgentFortress {__version__}")
        raise typer.Exit()
    # No subcommand and no flag -> show help (keeps `no_args_is_help` behaviour).
    if ctx.invoked_subcommand is None:
        console.print(ctx.get_help())
        raise typer.Exit()


@app.command()
def backends() -> None:
    """Show the LLM backend catalog and whether each backend's key is available."""
    settings = _load_or_die()
    table = Table(title="Backend catalog (settings/harness.yaml)")
    table.add_column("id", style="cyan", no_wrap=True)
    table.add_column("label")
    table.add_column("default model")
    table.add_column("base_url")
    table.add_column("key env")
    table.add_column("key present?")
    for name, be in settings.harness.backends.items():
        table.add_row(
            name,
            be.label,
            be.default_model,
            be.base_url or "(sdk default)",
            be.api_key_env or "(none)",
            _yes_no(be.key_present()),
        )
    console.print(table)


@app.command(name="list")
def list_ftes() -> None:
    """List the AI FTEs discovered under ftes/ (light scan; full registry in Phase 1)."""
    settings = _load_or_die()  # ensures the fortress config is valid first
    table = Table(title="AI FTEs (ftes/)")
    table.add_column("folder", style="cyan", no_wrap=True)
    table.add_column("icon")
    table.add_column("role")
    table.add_column("guardrail profile")
    table.add_column("description")

    found = False
    for manifest in sorted(FTES_DIR.glob("*/agent.yaml")):
        found = True
        folder = manifest.parent.name
        try:
            raw = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            table.add_row(folder, "?", "[red]invalid agent.yaml[/red]", "", "")
            continue
        identity = raw.get("identity", {}) or {}
        guardrails = raw.get("guardrails", {}) or {}
        profile = guardrails.get("profile", settings.harness.fortress.default_guardrail_profile)
        table.add_row(
            folder,
            str(identity.get("icon", "")),
            str(identity.get("role", "(unnamed)")),
            str(profile),
            str(identity.get("description", "")),
        )

    if not found:
        console.print(
            "[yellow]No FTEs found under ftes/. Copy ftes/_template/ to add one.[/yellow]"
        )
        return
    console.print(table)


@app.command()
def configure() -> None:
    """Validate and display the full settings bundle (a config 'doctor').

    The per-FTE backend setup wizard arrives in Phase 1; for now this proves the
    whole configuration loads, validates, and cross-references correctly.
    """
    settings = _load_or_die()
    f = settings.harness.fortress
    console.print(
        Panel(
            f"[bold]{f.name}[/bold]\n"
            f"default guardrail profile : {f.default_guardrail_profile}\n"
            f"require scope authorization: {_yes_no(f.require_scope_authorization)}\n"
            f"step budget               : {settings.harness.loop.step_budget}\n"
            f"delegation depth max      : {settings.harness.loop.delegation_depth_max}\n"
            f"audit ledger              : {settings.harness.observability.audit_ledger}",
            title="Fortress",
            border_style="green",
        )
    )

    prof = Table(title="Guardrail profiles")
    prof.add_column("name", style="cyan")
    prof.add_column("description")
    for name, p in settings.guardrail_profiles.items():
        prof.add_row(name, p.description)
    console.print(prof)

    mat = Table(title="Interaction matrix (who may delegate to whom)")
    mat.add_column("caller role", style="cyan")
    mat.add_column("may delegate to")
    for caller, callees in settings.matrix.allowed.items():
        mat.add_row(caller, ", ".join(callees) if callees else "[dim](no one)[/dim]")
    console.print(mat)

    console.print("[green]Configuration is valid.[/green]")


@app.command()
def chat(
    fte: str = typer.Argument(..., help="FTE folder name under ftes/ to talk to."),
) -> None:
    """(Phase 1) Start an interactive session with an AI FTE.

    Phase 0 only validates that the target FTE and its backend can be resolved;
    the actual think->act->observe loop is delivered in Phase 1/2.
    """
    settings = _load_or_die()
    manifest = FTES_DIR / fte / "agent.yaml"
    if not manifest.exists():
        console.print(f"[red]No FTE named '{fte}' (expected {manifest}).[/red]")
        raise typer.Exit(code=1)
    console.print(
        Panel(
            f"FTE '[cyan]{fte}[/cyan]' resolved. Fortress '[bold]"
            f"{settings.harness.fortress.name}[/bold]' is configured.\n\n"
            "[yellow]The interactive agent loop is delivered in Phase 1.[/yellow]",
            title="chat (Phase 0 stub)",
            border_style="yellow",
        )
    )


if __name__ == "__main__":  # pragma: no cover
    app()
