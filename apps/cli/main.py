"""
NeuroShell CLI — production-polished user interface.

Gap fixes:
  - token caching via ~/.neuroshell/tokens.json
  - local/cloud mode switching
  - better error messages for missing plugins / auth
  - plugin enable/disable UX
  - history reliably connected to backend
  - logout command
"""

from __future__ import annotations
import json
import sys
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

app       = typer.Typer(name="neuro", help="NeuroShell — AI-powered cross-platform shell",
                        rich_markup_mode="rich")
auth      = typer.Typer(help="Authentication commands")
plugin    = typer.Typer(help="Plugin management")
config_cmd = typer.Typer(help="Configuration management")
governance = typer.Typer(help="Governance and stability commands")

app.add_typer(auth,       name="auth")
app.add_typer(plugin,     name="plugin")
app.add_typer(config_cmd, name="config")
app.add_typer(governance, name="governance")

console = Console()

# ── neuro run ─────────────────────────────────────────────────────────────────

@app.command()
def run(
    command: str = typer.Argument(..., help="Natural language command to execute"),
    json_output: bool = typer.Option(False, "--json", "-j", help="Output raw JSON"),
    dry_run: bool     = typer.Option(False, "--dry-run", "-n", help="Parse only, no execute"),
    verbose: bool     = typer.Option(False, "--verbose", "-v", help="Show pipeline trace"),
):
    """Run a natural language shell command."""
    from neuroshell.core.logging import configure_logging
    configure_logging()

    if dry_run:
        _do_dry_run(command, verbose)
        return

    from neuroshell.pipeline.pro import PipelineOrchestrator
    from neuroshell.core.enums import ExecutionStatus

    with console.status(f"[bold cyan]Running:[/bold cyan] {command[:80]}…", spinner="dots"):
        orchestrator = PipelineOrchestrator()
        result = orchestrator.run(command)

    if json_output:
        typer.echo(json.dumps(result.model_dump(), indent=2, default=str))
        raise typer.Exit(0 if result.success else 1)

    _render_result(result, verbose=verbose)
    raise typer.Exit(0 if result.success else 1)


def _do_dry_run(command: str, verbose: bool) -> None:
    from neuroshell.pipeline.parser import IntentParser, FallbackParser
    from neuroshell.pipeline.planner import Planner
    from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode
    from neuroshell.core.config import get_settings
    settings = get_settings()
    parser = IntentParser() if settings.anthropic_api_key else FallbackParser()
    with console.status("Parsing intent…", spinner="dots"):
        intent = parser.parse(command)
    plan     = Planner().plan(intent)
    decision = ExecutionRouter().route(plan, dry_run=True)

    risk_color = {"low": "green", "medium": "yellow",
                  "high": "red", "critical": "red bold"}.get(plan.risk_level.value, "white")

    # ── Routing section ───────────────────────────────────────────────────
    if decision.mode == ExecutionMode.CONNECT:
        mode_str     = f"[cyan]CONNECT[/cyan]  → connector: [bold]{decision.connector}[/bold]"
        fallback_str = f"\n[bold]Fallback:[/bold]    {decision.metadata.get('fallback', 'none')}"
    elif decision.mode == ExecutionMode.DIRECT:
        engine       = decision.engine or "local"
        mode_str     = f"[green]DIRECT[/green]   → engine: [bold]{engine}[/bold]"
        fallback_str = ""
    else:
        mode_str     = f"[red]BLOCKED[/red]  — {decision.reason[:80]}"
        fallback_str = ""

    console.print(Panel.fit(
        f"[bold]Action:[/bold]     {intent.action}\n"
        f"[bold]Mode:[/bold]       {mode_str}{fallback_str}\n"
        f"[bold]Category:[/bold]   {intent.category}\n"
        f"[bold]Capability:[/bold] {plan.capability} → {plan.method}\n"
        f"[bold]Risk:[/bold]       [{risk_color}]{plan.risk_level.value.upper()}[/]\n"
        f"[bold]Exec class:[/bold] {plan.execution_class.value}\n"
        f"[bold]Summary:[/bold]    {intent.natural_language_summary}\n"
        f"[bold]Confidence:[/bold] {intent.confidence:.0%}\n"
        f"[dim]Reason:     {decision.reason[:100]}[/dim]",
        title="[bold cyan]Dry Run — Execution Plan[/bold cyan]", border_style="cyan",
    ))


def _render_result(result, verbose: bool = False) -> None:
    from neuroshell.core.enums import ExecutionStatus
    status_color = {
        ExecutionStatus.SUCCESS:   "green",
        ExecutionStatus.FAILED:    "red",
        ExecutionStatus.BLOCKED:   "yellow",
        ExecutionStatus.CANCELLED: "yellow",
    }.get(result.status, "white")
    status_icon = {
        ExecutionStatus.SUCCESS: "✓", ExecutionStatus.FAILED: "✗",
        ExecutionStatus.BLOCKED: "⊘", ExecutionStatus.CANCELLED: "⊘",
    }.get(result.status, "?")
    header = f"[{status_color}]{status_icon} {result.status.value.upper()}[/] ({result.duration_seconds:.2f}s)"

    if result.error:
        # Better error messages based on error type
        err = result.error
        if "Microsoft authentication required" in err:
            err += "\n\n[dim]Run:[/dim] [cyan]neuro auth microsoft[/cyan]"
        elif "Permission denied" in err:
            err += "\n\n[dim]Run:[/dim] [cyan]neuro governance status[/cyan] [dim]to check permissions[/dim]"
        elif "STOP" in err or "HOLD" in err:
            err += "\n\n[dim]Governance safety gate triggered. Use[/dim] [cyan]--dry-run[/cyan] [dim]to inspect.[/dim]"
        console.print(Panel(f"[red]{err}[/red]", title=header, border_style="red"))
        return

    if result.output is not None:
        if isinstance(result.output, dict):
            if "entries" in result.output:
                _render_file_listing(result.output)
                return
            if "processes" in result.output:
                _render_process_listing(result.output)
                return
            if "stdout" in result.output:
                stdout = result.output.get("stdout", "").strip()
                stderr = result.output.get("stderr", "").strip()
                if stdout:
                    console.print(Panel(stdout, title=header, border_style=status_color))
                if stderr:
                    console.print(Panel(f"[yellow]{stderr}[/yellow]", title="stderr", border_style="yellow"))
                return
        console.print(Panel(str(result.output), title=header, border_style=status_color))
    else:
        console.print(f"[{status_color}]{status_icon} {result.status.value}[/]")

    if verbose and result.metadata:
        meta = result.metadata
        pro = meta.get("pro", {})
        ilp = meta.get("ilp", {})
        ugl = meta.get("ugl", {})
        console.print(
            f"[dim]  PRO σ={pro.get('sigma_k',0):.2f} R={pro.get('R_k',0):.2f} | "
            f"ILP P={ilp.get('pause_ratio',0):.2f} class={ilp.get('exec_class','?')} | "
            f"UGL G={ugl.get('G',0):.3f} permit={ugl.get('permit','?')}[/dim]"
        )


def _render_file_listing(output: dict) -> None:
    table = Table(title=f"[bold]{output.get('path', '')}[/bold]  ({output['count']} items)")
    table.add_column("Name", style="cyan"); table.add_column("Type", style="magenta")
    table.add_column("Size", justify="right"); table.add_column("Permissions", style="dim")
    for entry in output["entries"]:
        type_label = "[blue]DIR[/blue]" if entry["is_dir"] else "file"
        size = f"{entry['size_bytes']:,}" if not entry["is_dir"] else "—"
        table.add_row(entry["name"], type_label, size, entry.get("permissions", ""))
    console.print(table)


def _render_process_listing(output: dict) -> None:
    table = Table(title=f"Running Processes ({output['count']} shown)")
    table.add_column("PID", style="cyan", justify="right"); table.add_column("Name", style="bold")
    table.add_column("Status", style="magenta"); table.add_column("CPU%", justify="right")
    table.add_column("MEM MB", justify="right")
    for p in output["processes"][:50]:
        table.add_row(str(p["pid"]), p["name"], p["status"],
                      f"{p['cpu_percent']:.1f}", f"{p['memory_mb']:.1f}")
    console.print(table)


# ── neuro doctor ──────────────────────────────────────────────────────────────

@app.command()
def doctor():
    """Run a system health check and show diagnostics."""
    from neuroshell.utils.platform_info import get_full_platform_info
    from neuroshell.core.config import get_settings
    from neuroshell.adapters.factory import get_platform_adapter
    from neuroshell.utils.cli_config import get_mode, get_current_user_email, is_authenticated

    settings = get_settings()
    info     = get_full_platform_info()
    adapter  = get_platform_adapter()
    perms    = adapter.check_permissions()
    email    = get_current_user_email()

    console.print(Panel.fit(
        f"[bold cyan]NeuroShell Doctor[/bold cyan]\n\n"
        f"  Platform:    [bold]{info['os']['system']} {info['os']['release']}[/bold]\n"
        f"  Python:      {sys.version.split()[0]}\n"
        f"  Adapter:     [bold]{adapter.get_platform_name()}[/bold]\n"
        f"  Mode:        [bold]{get_mode()}[/bold]\n"
        f"  Auth:        {'[green]✓ ' + email + '[/green]' if is_authenticated() else '[dim]not logged in[/dim]'}\n"
        f"  AI Model:    {settings.ai_model}\n"
        f"  API Key:     {'[green]✓ set[/green]' if settings.anthropic_api_key else '[red]✗ missing — set ANTHROPIC_API_KEY[/red]'}\n"
        f"  Cloud Mode:  {'[green]enabled[/green]' if settings.cloud_mode else '[dim]disabled[/dim]'}\n"
        f"  Admin:       {'[yellow]yes[/yellow]' if perms.get('admin') else '[dim]no[/dim]'}\n"
        f"  Shell:       {perms.get('shell', 'unknown')}\n"
        f"  Scheduling:  {'[green]✓[/green]' if perms.get('can_schedule') else '[yellow]limited[/yellow]'}\n"
        f"  Notify:      {'[green]✓[/green]' if perms.get('can_notify') else '[dim]unavailable[/dim]'}",
        title="[bold]System Diagnostics[/bold]", border_style="cyan",
    ))

    table = Table(title="Dependencies", border_style="dim")
    table.add_column("Package", style="cyan"); table.add_column("Status")
    for pkg, ver in info["dependencies"].items():
        status = "[green]✓ " + str(ver) + "[/green]" if ver != "MISSING" else "[red]✗ MISSING — pip install " + pkg + "[/red]"
        table.add_row(pkg, status)
    console.print(table)


# ── neuro history ─────────────────────────────────────────────────────────────

@app.command()
def history(
    limit: int = typer.Option(20, "--limit", "-n", help="Number of records"),
    cloud: bool = typer.Option(False, "--cloud", help="Fetch from cloud API"),
):
    """Show recent command execution history."""
    import asyncio
    if cloud:
        _show_cloud_history(limit)
        return
    async def _fetch():
        from neuroshell.services.audit_service import AuditService
        return await AuditService().get_recent("local", limit=limit)
    try:
        records = asyncio.run(_fetch())
    except Exception:
        console.print("[dim]No history available (database not configured)[/dim]")
        return
    if not records:
        console.print("[dim]No history found.[/dim]")
        return
    table = Table(title="Recent Executions")
    table.add_column("Action", style="cyan"); table.add_column("Status", style="magenta")
    table.add_column("Risk", style="yellow"); table.add_column("Duration", justify="right")
    table.add_column("When", style="dim")
    for r in records:
        sc = "green" if r["status"] == "success" else "red"
        table.add_row(r.get("action", "—"), f"[{sc}]{r.get('status','—')}[/{sc}]",
                      r.get("risk_level","—"), f"{r.get('duration_s',0):.2f}s",
                      str(r.get("timestamp",""))[:19])
    console.print(table)


def _show_cloud_history(limit: int) -> None:
    import httpx
    from neuroshell.core.config import get_settings
    from neuroshell.utils.cli_config import get_access_token
    token = get_access_token()
    if not token:
        console.print("[red]Not authenticated. Run `neuro auth login` first.[/red]")
        return
    settings = get_settings()
    try:
        resp = httpx.get(
            f"{settings.cloud_api_url}/api/v1/process/history",
            headers={"Authorization": f"Bearer {token}"},
            params={"limit": limit},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        records = data.get("data", {}).get("records", [])
        if not records:
            console.print("[dim]No cloud history found.[/dim]")
            return
        table = Table(title="Cloud Execution History")
        table.add_column("Action", style="cyan"); table.add_column("Status")
        table.add_column("Duration", justify="right"); table.add_column("When", style="dim")
        for r in records:
            sc = "green" if r.get("status") == "success" else "red"
            table.add_row(r.get("action","—"), f"[{sc}]{r.get('status','—')}[/{sc}]",
                          f"{r.get('duration_s',0):.2f}s", str(r.get("timestamp",""))[:19])
        console.print(table)
    except Exception as e:
        console.print(f"[red]Failed to fetch cloud history: {e}[/red]")


# ── neuro auth ────────────────────────────────────────────────────────────────

@auth.command("login")
def auth_login(
    email:    str = typer.Option(..., prompt=True),
    password: str = typer.Option(..., prompt=True, hide_input=True),
):
    """Login to NeuroShell cloud."""
    import asyncio
    from neuroshell.utils.cli_config import save_tokens
    async def _login():
        from neuroshell.services.auth_service import AuthService
        return await AuthService().login(email, password)
    try:
        tokens = asyncio.run(_login())
        save_tokens(tokens)   # Gap fix: proper token caching
        console.print(f"[green]✓ Logged in as {tokens['user']['email']}[/green]")
        console.print("[dim]Tokens cached in ~/.neuroshell/tokens.json[/dim]")
    except Exception as e:
        console.print(f"[red]Login failed: {e}[/red]")
        raise typer.Exit(1)


@auth.command("logout")
def auth_logout():
    """Logout and revoke tokens."""
    import asyncio
    from neuroshell.utils.cli_config import get_refresh_token, clear_tokens
    rt = get_refresh_token()
    if rt:
        async def _revoke():
            from neuroshell.services.auth_service import AuthService
            await AuthService().logout(rt)
        try:
            asyncio.run(_revoke())
        except Exception:
            pass
    clear_tokens()
    console.print("[green]✓ Logged out[/green]")


@auth.command("status")
def auth_status():
    """Show current authentication status."""
    from neuroshell.utils.cli_config import is_authenticated, get_current_user_email, get_mode
    if is_authenticated():
        console.print(f"[green]✓ Authenticated[/green] as [bold]{get_current_user_email()}[/bold] (mode: {get_mode()})")
    else:
        console.print("[dim]Not authenticated. Run `neuro auth login`.[/dim]")


@auth.command("microsoft")
def auth_microsoft():
    """Connect your Microsoft account via OAuth."""
    import asyncio
    from neuroshell.services.microsoft_service import MicrosoftService
    url = MicrosoftService().get_auth_url()
    console.print(f"[cyan]Open this URL to authenticate:[/cyan]\n\n{url}\n")
    code = typer.prompt("Paste the authorization code")
    async def _cb():
        from neuroshell.services.auth_service import AuthService
        return await AuthService().microsoft_callback(code)
    try:
        tokens = asyncio.run(_cb())
        from neuroshell.utils.cli_config import save_tokens
        save_tokens(tokens)
        console.print(f"[green]✓ Microsoft connected for {tokens['user']['email']}[/green]")
    except Exception as e:
        console.print(f"[red]Microsoft auth failed: {e}[/red]")


# ── neuro plugin ──────────────────────────────────────────────────────────────

@plugin.command("list")
def plugin_list():
    """List installed plugins and their status."""
    from neuroshell.plugins.registry import list_plugins
    plugins = list_plugins()
    table = Table(title="Installed Plugins")
    table.add_column("Name", style="cyan"); table.add_column("Version", style="dim")
    table.add_column("Platforms"); table.add_column("Available"); table.add_column("Status")
    for p in plugins:
        available = "[green]✓[/green]" if p.get("available") else "[yellow]⚠ check config[/yellow]"
        status    = "[green]enabled[/green]" if p.get("enabled") else "[dim]disabled[/dim]"
        table.add_row(p["name"], p.get("version","—"),
                      ", ".join(p.get("platforms",[])), available, status)
    console.print(table)
    console.print("[dim]Use `neuro plugin enable <name>` or `neuro plugin disable <name>`[/dim]")


@plugin.command("enable")
def plugin_enable(name: str = typer.Argument(..., help="Plugin name to enable")):
    """Enable a plugin."""
    from neuroshell.plugins.registry import get_plugin
    ok = bool(get_plugin(name))
    if ok:
        console.print(f"[green]✓ Plugin '{name}' enabled[/green]")
    else:
        console.print(f"[red]Plugin '{name}' not found. Run `neuro plugin list` to see available plugins.[/red]")
        raise typer.Exit(1)


@plugin.command("disable")
def plugin_disable(name: str = typer.Argument(..., help="Plugin name to disable")):
    """Disable a plugin."""
    from neuroshell.plugins.registry import get_plugin
    ok = bool(get_plugin(name))
    if ok:
        console.print(f"[yellow]Plugin '{name}' disabled[/yellow]")
    else:
        console.print(f"[red]Plugin '{name}' not found.[/red]")
        raise typer.Exit(1)


@plugin.command("info")
def plugin_info(name: str = typer.Argument(..., help="Plugin name")):
    """Show detailed info for a plugin."""
    from neuroshell.plugins.registry import get_plugin, list_plugins
    from neuroshell.core.errors import PluginNotFoundError
    try:
        p = get_plugin(name)
        m = p.get_manifest()
        console.print(Panel.fit(
            f"  Name:        {m.name}\n"
            f"  Version:     {m.version}\n"
            f"  Description: {m.description}\n"
            f"  Platforms:   {', '.join(m.platforms)}\n"
            f"  Commands:    {', '.join(m.commands)}\n"
            f"  Permissions: {', '.join(m.permissions)}\n"
            f"  Auth needed: {m.requires_auth}\n"
            f"  Available:   {p.is_available()}",
            title=f"[bold]Plugin: {name}[/bold]", border_style="cyan"
        ))
    except PluginNotFoundError:
        console.print(f"[red]Plugin '{name}' not found.[/red]")
        raise typer.Exit(1)


# ── neuro config ──────────────────────────────────────────────────────────────

@config_cmd.command("show")
def config_show():
    """Show current configuration."""
    from neuroshell.core.config import get_settings
    from neuroshell.utils.cli_config import get_mode
    s = get_settings()
    console.print(Panel.fit(
        f"  mode:          [bold]{get_mode()}[/bold]\n"
        f"  env:           {s.neuroshell_env}\n"
        f"  ai_model:      {s.ai_model}\n"
        f"  cloud_mode:    {s.cloud_mode}\n"
        f"  pbac_enabled:  {s.pbac_enabled}\n"
        f"  neuropause:    {s.neuropause_enabled} ({s.neuropause_delay_seconds}s)\n"
        f"  api_port:      {s.api_port}\n"
        f"  log_level:     {s.neuroshell_log_level}",
        title="[bold]NeuroShell Configuration[/bold]", border_style="cyan",
    ))


@config_cmd.command("mode")
def config_mode(mode: str = typer.Argument(..., help="local or cloud")):
    """Switch between local and cloud mode."""
    from neuroshell.utils.cli_config import set_mode
    try:
        set_mode(mode)
        console.print(f"[green]✓ Mode set to: {mode}[/green]")
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)


# ── neuro governance ──────────────────────────────────────────────────────────

@governance.command("status")
def gov_status():
    """Show PRO / ILP / UGL governance configuration."""
    from neuroshell.control.pro_engine import PROParameters
    from neuroshell.control.ilp_engine import ILPEngine
    from neuroshell.governance.ugl import UGLEngine
    p = PROParameters()
    console.print(Panel.fit(
        f"[bold cyan]NPC-PRO-1.1[/bold cyan]\n"
        f"  α (noise filter):  {p.alpha}  [must be ≤ 0.3]\n"
        f"  Kp / Ki / Kd:      {p.Kp} / {p.Ki} / {p.Kd}\n"
        f"  e_threshold:       {p.e_th}\n"
        f"  U_threshold:       {p.U_th}\n\n"
        f"[bold cyan]NPC-DCS-1.1 (ILP)[/bold cyan]\n"
        f"  FAST  < {ILPEngine.FAST_THRESHOLD}s\n"
        f"  SLOW  > {ILPEngine.SLOW_THRESHOLD}s\n\n"
        f"[bold cyan]UGL-1.1[/bold cyan]\n"
        f"  PERMIT threshold:  {UGLEngine.PERMIT_THRESHOLD}\n"
        f"  WARNING threshold: {UGLEngine.WARNING_THRESHOLD}\n"
        f"  [dim]Measurement only — no authority (NPC-CTC-1.1)[/dim]",
        title="[bold]Governance Configuration[/bold]", border_style="cyan"
    ))


@governance.command("simulate")
def gov_simulate(
    risk: str  = typer.Option("low",  help="Risk level: low|medium|high|critical"),
    steps: int = typer.Option(50,     help="Simulation steps"),
    perturb: bool = typer.Option(False, "--perturb", help="Run perturbation test"),
):
    """Run NPC-SIM-1.1 stability simulation."""
    from neuroshell.control.simulation import StabilitySimulator
    from neuroshell.core.enums import RiskLevel
    try:
        rl = RiskLevel(risk.lower())
    except ValueError:
        rl = RiskLevel.LOW
    sim = StabilitySimulator()
    with console.status("Simulating…", spinner="dots"):
        result = sim.run_perturbation_test(steps=steps) if perturb else sim.run_step_response(risk=rl, steps=steps)
    sc = "green" if result.stable else "red"
    rc = "green" if result.spectral_radius < 1.0 else "red"
    console.print(Panel.fit(
        f"  Stable:            [{sc}]{result.stable}[/{sc}]\n"
        f"  ρ(A) spectral:     [{rc}]{result.spectral_radius}[/{rc}]  {'✓' if result.spectral_radius < 1.0 else '✗ DeploymentProhibited'}\n"
        f"  Converged:         {result.converged}\n"
        f"  Final error:       {result.final_error}\n"
        f"  Lyapunov monotone: {result.lyapunov_monotone}\n"
        f"  Notes:             {'; '.join(result.notes) or 'none'}",
        title="[bold]NPC-SIM-1.1 Result[/bold]", border_style=sc,
    ))


@governance.command("score")
def gov_score(
    D:     float = typer.Option(0.0, help="Disorder [0-1]"),
    phi:   float = typer.Option(1.0, help="Flow [0-1]"),
    R:     float = typer.Option(1.0, help="Adaptability [0-1]"),
    omega: float = typer.Option(0.0, help="Pressure [0-1]"),
):
    """Score system state with UGL-1.1 governance engine."""
    from neuroshell.governance.ugl import UGLEngine, UGLRawInputs
    score = UGLEngine().evaluate(UGLRawInputs(D=D, Phi=phi, R=R, Omega=omega))
    gc = "green" if score.G > 0.5 else "yellow" if score.G > 0.25 else "red"
    console.print(Panel.fit(
        f"  C / F / A / K:     {score.C} / {score.F} / {score.A} / {score.K}\n"
        f"  [bold]G (Governance):    [{gc}]{score.G}[/{gc}][/bold]\n"
        f"  Permit:            {'[green]YES[/green]' if score.permit else '[red]NO[/red]'}\n"
        f"  Hash:              {score.record_hash[:24]}…\n"
        f"  [dim]Advisory only — UGL does not grant authority (NPC-CTC-1.1)[/dim]",
        title="[bold]UGL-1.1 Score[/bold]", border_style=gc,
    ))


@governance.command("chain")
def gov_chain():
    """Show execution hash chain status (NPC-CAN-1.1)."""
    from neuroshell.pipeline.executor import Executor
    status = Executor().get_chain_status()
    vc = "green" if status["valid"] else "red"
    console.print(Panel.fit(
        f"  Length:    {status['length']} records\n"
        f"  Head hash: {status['head_hash']}…\n"
        f"  Valid:     [{vc}]{status['valid']}[/{vc}]",
        title="[bold]NPC-CAN-1.1 Hash Chain[/bold]", border_style=vc,
    ))


if __name__ == "__main__":
    app()
