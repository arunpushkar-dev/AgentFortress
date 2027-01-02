"""AgentFortress :: command-line interface.

Commands:
    agentfortress backends            - show the LLM backend catalog + key availability
    agentfortress list                - list the AI FTEs discovered under ftes/
    agentfortress configure           - validate & display the full settings bundle
    agentfortress setup <fte>         - per-FTE backend wizard (persisted)  [Phase 1]
    agentfortress chat  <fte>         - interactive stateful session with an FTE [Phase 1]

Everything is wired through :func:`harness.config.load_settings`, so a broken
config fails loudly with a friendly message rather than a traceback.
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from harness import __version__
from harness.config import ConfigError, Settings, load_settings
from harness.fte.registry import FTE, FTERegistry
from harness.fte.state import FTEState, save_fte_state
from harness.llm import LLMError, OpenAICompatibleClient
from harness.loop import build_session

app = typer.Typer(
    add_completion=False,
    help="AgentFortress - a generic, self-hosted agentic harness (the fortress).",
    no_args_is_help=True,
)
console = Console()


def _load_or_die() -> Settings:
    """Load settings, or print a friendly error and exit non-zero (fail-closed)."""
    try:
        return load_settings()
    except ConfigError as exc:
        console.print(Panel(str(exc), title="[red]Configuration error", border_style="red"))
        raise typer.Exit(code=1) from exc


def _registry_or_die(settings: Settings) -> FTERegistry:
    try:
        return FTERegistry.discover(settings)
    except Exception as exc:  # noqa: BLE001 - present any discovery error friendly
        console.print(Panel(str(exc), title="[red]FTE discovery error", border_style="red"))
        raise typer.Exit(code=1) from exc


def _fte_or_die(registry: FTERegistry, folder: str) -> FTE:
    try:
        return registry.get(folder)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]{exc}[/red]")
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


@app.command(name="tools")
def list_tools() -> None:
    """Show the core tools registered in the fortress and their parameters."""
    from harness.tools import GLOBAL_REGISTRY

    table = Table(title="Core tools (harness/tools/core.py)")
    table.add_column("tool", style="cyan", no_wrap=True)
    table.add_column("parameters")
    table.add_column("description")
    for name in GLOBAL_REGISTRY.names():
        schema = GLOBAL_REGISTRY.get(name).json_schema()
        params = ", ".join(schema["parameters"]["properties"].keys()) or "(none)"
        table.add_row(name, params, schema["description"])
    console.print(table)


@app.command(name="list")
def list_ftes() -> None:
    """List the AI FTEs discovered under ftes/ (validated against the settings)."""
    settings = _load_or_die()
    registry = _registry_or_die(settings)
    table = Table(title="AI FTEs (ftes/)")
    table.add_column("folder", style="cyan", no_wrap=True)
    table.add_column("icon")
    table.add_column("role")
    table.add_column("backend")
    table.add_column("guardrail profile")
    table.add_column("callable?")

    if len(registry) == 0:
        console.print(
            "[yellow]No FTEs found under ftes/. Copy ftes/_template/ to add one.[/yellow]"
        )
        return

    for fte in registry.all():
        state = fte.persisted_state()
        if state is not None:
            backend_cell = f"{state.backend}:{state.model}"
        else:
            backend_cell = f"[dim](suggested {fte.manifest.backend.suggested}, not set)[/dim]"
        table.add_row(
            fte.folder_name,
            fte.icon,
            fte.role,
            backend_cell,
            fte.guardrail_profile,
            _yes_no(fte.manifest.collaboration.callable_by_peers),
        )
    console.print(table)


@app.command()
def configure() -> None:
    """Validate and display the full settings bundle (a config 'doctor')."""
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
def setup(
    fte: str = typer.Argument(..., help="FTE folder name under ftes/ to configure."),
    backend: str | None = typer.Option(
        None, "--backend", "-b", help="Backend id from the catalog."
    ),
    model: str | None = typer.Option(
        None, "--model", "-m", help="Model name (defaults to the backend default)."
    ),
) -> None:
    """Per-FTE backend wizard. Persists the choice to .harness/fte_state/<fte>.json.

    Non-interactive if --backend is given; otherwise it prompts, showing the
    catalog and the FTE's suggested backend as the default.
    """
    settings = _load_or_die()
    registry = _registry_or_die(settings)
    target = _fte_or_die(registry, fte)

    catalog = settings.harness.backends
    suggested = target.manifest.backend.suggested

    if backend is None:
        # Interactive path: show options and default to the manifest's suggestion.
        console.print(f"Configuring [cyan]{target.icon} {target.role}[/cyan] ({fte}).")
        console.print(f"Available backends: {', '.join(catalog)}")
        backend = typer.prompt("Backend", default=suggested)

    if backend not in catalog:
        console.print(
            f"[red]Unknown backend '{backend}'. Choose one of: {', '.join(catalog)}[/red]"
        )
        raise typer.Exit(code=1)

    default_model = catalog[backend].default_model
    if model is None:
        model = typer.prompt("Model", default=default_model)

    path = save_fte_state(fte, FTEState(backend=backend, model=model))
    console.print(
        Panel(
            f"[cyan]{target.icon} {target.role}[/cyan] will use backend "
            f"[bold]{backend}[/bold] with model [bold]{model}[/bold].\n"
            f"Saved to {path}",
            title="Setup complete",
            border_style="green",
        )
    )


@app.command()
def chat(
    fte: str = typer.Argument(..., help="FTE folder name under ftes/ to talk to."),
) -> None:
    """Start an interactive, stateful session with an AI FTE (bare loop, Phase 1)."""
    settings = _load_or_die()
    registry = _registry_or_die(settings)
    target = _fte_or_die(registry, fte)

    if not target.is_configured():
        console.print(
            f"[yellow]'{fte}' has no backend configured. Run "
            f"[bold]agentfortress setup {fte}[/bold] first.[/yellow]"
        )
        raise typer.Exit(code=1)

    backend_name, model = target.resolve_backend(settings)
    client = OpenAICompatibleClient(settings.harness.backend(backend_name), model=model)
    session = build_session(target, client, settings)

    console.print(
        Panel(
            f"[cyan]{target.icon} {target.role}[/cyan] via [bold]{backend_name}:{model}[/bold]\n"
            f"[dim]{target.intent}[/dim]\n\n"
            "Type your message. Use /exit to quit.",
            title=f"chat - {settings.harness.fortress.name}",
            border_style="cyan",
        )
    )

    while True:
        try:
            user_input = console.input("[bold green]you>[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]session ended[/dim]")
            break
        if not user_input:
            continue
        if user_input in {"/exit", "/quit"}:
            console.print("[dim]session ended[/dim]")
            break
        try:
            reply = session.send(user_input)
        except LLMError as exc:
            console.print(Panel(str(exc), title="[red]LLM error", border_style="red"))
            continue
        console.print(f"[bold cyan]{target.icon} {target.role}>[/bold cyan] {reply}")


@app.command()
def audit(
    limit: int = typer.Option(20, "--limit", "-n", help="Show the most recent N events."),
    verify: bool = typer.Option(
        False, "--verify", "-V", help="Verify the ledger's hash chain is intact, then exit."
    ),
) -> None:
    """View the tail of the append-only audit ledger (or verify its integrity)."""
    from harness.observability.audit import AuditLedger

    ledger = AuditLedger()

    if verify:
        result = ledger.verify()
        if result.ok:
            console.print(
                f"[green]OK[/green] Audit ledger intact - {result.count} record(s), "
                "hash chain verified."
            )
            raise typer.Exit(0)
        console.print(
            f"[red]TAMPERED[/red] Audit ledger broken at record #{result.broken_index}: "
            f"{result.reason} ({result.count} record(s) read)."
        )
        raise typer.Exit(1)

    events = ledger.read(limit=limit)
    if not events:
        console.print("[yellow]The audit ledger is empty.[/yellow]")
        return
    table = Table(title=f"Audit ledger (last {len(events)})")
    table.add_column("ts", style="dim", no_wrap=True)
    table.add_column("type", style="cyan")
    table.add_column("actor")
    table.add_column("detail")
    for e in events:
        if e.get("type") == "guardrail_decision":
            d = e.get("decision", {})
            detail = f"{d.get('effect')} [{d.get('control')}] {(e.get('action') or {}).get('tool') or (e.get('action') or {}).get('kind')}"
        elif e.get("type") == "a2a_delegation":
            detail = f"{e.get('effect')} {e.get('caller')}->{e.get('callee')}"
        else:
            detail = e.get("tool") or e.get("model") or ""
        table.add_row(
            str(e.get("ts", ""))[:19], str(e.get("type", "")), str(e.get("actor", "")), str(detail)
        )
    console.print(table)


@app.command()
def evals(
    category: str = typer.Option(
        "",
        "--category",
        "-c",
        help="Filter: common | improvement | regression | cross (default: all).",
    ),
) -> None:
    """Run the offline evaluation suite (common / improvement / regression / cross).

    Exits non-zero if any eval fails. The regression gate (no common or regression
    eval may fail) is reported explicitly: a change that trips it is rejected.
    """
    from harness.observability.evals import EvalCategory, run_suite

    cats = [category] if category else None
    report = run_suite(cats)

    table = Table(title="AgentFortress evals")
    table.add_column("category", style="magenta")
    table.add_column("case", style="cyan")
    table.add_column("result")
    table.add_column("detail")
    for cat in EvalCategory:
        for r in report.by_category()[cat]:
            table.add_row(
                cat.value,
                r.name,
                "[green]PASS[/green]" if r.passed else "[red]FAIL[/red]",
                r.detail,
            )
    console.print(table)

    s = report.summary()
    gate = "[green]PASS[/green]" if report.regression_ok else "[red]FAIL[/red]"
    console.print(
        f"{s['passed']}/{s['total']} passed · regression gate: {gate}"
        f" · improvements covered: {len(s['covered_improvements'])}"
    )
    if not report.ok:
        raise typer.Exit(code=1)


fte_app = typer.Typer(help="Validate and import portable AI FTE folders.")
app.add_typer(fte_app, name="fte")


@fte_app.command("validate")
def fte_validate(
    path: str = typer.Argument(..., help="Path to an FTE folder (with agent.yaml).")
) -> None:
    """Validate an FTE folder against the schema + this fortress's settings."""
    from pathlib import Path

    from harness.fte.manifest import ManifestError, load_manifest

    settings = _load_or_die()
    folder = Path(path)
    try:
        m = load_manifest(folder)
    except ManifestError as exc:
        console.print(Panel(str(exc), title="[red]Invalid FTE", border_style="red"))
        raise typer.Exit(code=1) from exc

    warnings = []
    if m.guardrails.profile not in settings.guardrail_profiles:
        warnings.append(f"guardrail profile '{m.guardrails.profile}' not defined in this fortress")
    if m.backend.suggested not in settings.harness.backends:
        warnings.append(f"suggested backend '{m.backend.suggested}' not in this fortress catalog")
    body = f"role: {m.identity.role}\nprofile: {m.guardrails.profile}\ntools: {', '.join(m.tools.allow)}"
    if warnings:
        body += "\n\n[yellow]warnings:[/yellow]\n- " + "\n- ".join(warnings)
    console.print(Panel(body, title="[green]Valid FTE", border_style="green"))


@fte_app.command("import")
def fte_import(
    path: str = typer.Argument(..., help="Path to an FTE folder to import."),
    name: str = typer.Option(None, "--name", help="Destination folder name under ftes/."),
    force: bool = typer.Option(False, "--force", help="Overwrite if the destination exists."),
) -> None:
    """Validate an FTE folder and copy it into ftes/ (drop-in import)."""
    import shutil
    from pathlib import Path

    from harness.config import REPO_ROOT
    from harness.fte.manifest import ManifestError, load_manifest

    _load_or_die()
    src = Path(path)
    try:
        load_manifest(src)  # refuse to import an invalid manifest (ASI04)
    except ManifestError as exc:
        console.print(
            Panel(str(exc), title="[red]Refusing import: invalid FTE", border_style="red")
        )
        raise typer.Exit(code=1) from exc

    dest = REPO_ROOT / "ftes" / (name or src.name)
    if dest.exists():
        if not force:
            console.print(f"[red]{dest} already exists. Use --force to overwrite.[/red]")
            raise typer.Exit(code=1)
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    console.print(f"[green]Imported[/green] {src} -> {dest}")


@app.command()
def demo(
    domain: str = typer.Argument("example.com", help="In-scope domain for the authorized demo."),
) -> None:
    """Run the offline end-to-end pentest demo (recon->scan->enum->analyze->report)."""
    from demo import run_pentest_demo

    summary = run_pentest_demo(domain)
    console.print(
        Panel(
            f"[bold]{summary['domain']}[/bold]\n{summary['final']}",
            title="Engagement complete",
            border_style="green",
        )
    )
    chain = Table(title="Delegations (matrix-governed)")
    chain.add_column("caller -> callee", style="cyan")
    for d in summary["delegations"]:
        chain.add_row(d)
    console.print(chain)

    fnd = Table(title="Findings")
    fnd.add_column("severity", style="cyan")
    fnd.add_column("title")
    fnd.add_column("author")
    for f in summary["findings"]:
        fnd.add_row(f["severity"], f["title"], f["author"])
    console.print(fnd)
    console.print(f"Report: [green]{summary['report_path']}[/green]")


scope_app = typer.Typer(help="Scope Authorization Gate (human approval for active operations).")
app.add_typer(scope_app, name="scope")


@scope_app.command("authorize")
def scope_authorize(
    target: str = typer.Argument(..., help="Target domain/host to authorize."),
    scopes: str = typer.Option(
        "target:read,scan:active", "--scopes", help="Comma-separated scopes."
    ),
    note: str = typer.Option("", "--note", help="Reason / ticket reference."),
) -> None:
    """Record a human authorization for a target scope (the gate's explicit 'yes')."""
    from harness.environment.scope import ScopeStore

    approver = (
        __import__("os").environ.get("USER")
        or __import__("os").environ.get("USERNAME")
        or "operator"
    )
    auth = ScopeStore().authorize(
        target, [s.strip() for s in scopes.split(",") if s.strip()], approver, note
    )
    console.print(
        Panel(
            f"Authorized [bold]{auth.target}[/bold]\nscopes: {', '.join(auth.scopes)}\n"
            f"approved_by: {auth.approved_by}  at {auth.ts}",
            title="Scope authorized",
            border_style="green",
        )
    )


@scope_app.command("list")
def scope_list() -> None:
    """List authorized target scopes."""
    from harness.environment.scope import ScopeStore

    auths = ScopeStore().list()
    if not auths:
        console.print("[yellow]No target scopes authorized yet.[/yellow]")
        return
    table = Table(title="Authorized scopes")
    table.add_column("target", style="cyan")
    table.add_column("scopes")
    table.add_column("approved_by")
    table.add_column("when")
    for a in auths:
        table.add_row(a.target, ", ".join(a.scopes), a.approved_by, a.ts)
    console.print(table)


@scope_app.command("revoke")
def scope_revoke(target: str = typer.Argument(..., help="Target to revoke.")) -> None:
    """Revoke a previously authorized target scope."""
    from harness.environment.scope import ScopeStore

    removed = ScopeStore().revoke(target)
    console.print(
        f"[green]revoked[/green] {target}"
        if removed
        else f"[yellow]no such scope[/yellow] {target}"
    )


if __name__ == "__main__":  # pragma: no cover
    app()
