"""
CLI run commands — colored output, Did you mean?, graceful failures.
"""
from __future__ import annotations
import json
from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console()


def execute_command(command: str, verbose: bool = False,
                    json_output: bool = False,
                    user_id: Optional[str] = None) -> int:
    from neuroshell.utils.cli_config import get_mode, is_authenticated
    mode = get_mode()
    result = None
    if mode == "cloud" and is_authenticated():
        result = _try_cloud(command, user_id)
        if result is None:
            console.print("[yellow]⚠  Cloud unavailable — running locally[/yellow]")
    if result is None:
        result = _run_local(command)

    if json_output:
        console.print_json(json.dumps(result.model_dump(), default=str))
        return 0 if result.success else 1

    _render(result, command=command, verbose=verbose)
    return 0 if result.success else 1


def _try_cloud(command: str, user_id: Optional[str]):
    try:
        import httpx
        from neuroshell.core.config import get_settings
        from neuroshell.utils.cli_config import get_access_token
        resp = httpx.post(
            f"{get_settings().cloud_api_url}/api/v1/process/run",
            headers={"Authorization": f"Bearer {get_access_token()}"},
            json={"command": command}, timeout=15,
        )
        resp.raise_for_status()
        from neuroshell.core.models import ExecutionResult
        from neuroshell.core.enums import ExecutionStatus, Platform
        rd = resp.json().get("data", {})
        return ExecutionResult(
            plan_id=rd.get("result_id", "cloud"),
            status=ExecutionStatus(rd.get("status", "success")),
            output=rd.get("output"), error=rd.get("error"),
            duration_seconds=rd.get("duration_s", 0.0), platform=Platform.UNKNOWN,
        )
    except Exception:
        return None


def _run_local(command: str):
    from neuroshell.pipeline.pro import PipelineOrchestrator
    return PipelineOrchestrator().run(command)


def _render(result, command: str = "", verbose: bool = False) -> None:
    from neuroshell.core.enums import ExecutionStatus
    from neuroshell.utils.error_messages import friendly_error, format_suggestion
    from neuroshell.utils.did_you_mean import suggest_command

    COLOR = {ExecutionStatus.SUCCESS: "green", ExecutionStatus.FAILED: "red",
             ExecutionStatus.BLOCKED: "yellow", ExecutionStatus.CANCELLED: "yellow"}
    ICON  = {ExecutionStatus.SUCCESS: "✓", ExecutionStatus.FAILED: "✗",
             ExecutionStatus.BLOCKED: "⊘", ExecutionStatus.CANCELLED: "⊘"}
    color  = COLOR.get(result.status, "white")
    icon   = ICON.get(result.status, "?")
    header = f"[{color}]{icon} {result.status.value.upper()}[/{color}] ({result.duration_seconds:.2f}s)"

    if result.error:
        friendly = friendly_error(result.error)
        action   = result.metadata.get("action") if result.metadata else None
        tip      = format_suggestion(action, result.error)

        # "Did you mean?" for unknown commands
        dym = None
        if "unknown" in result.error.lower() or "not found" in result.error.lower():
            dym = suggest_command(command)

        body = friendly
        if tip: body += f"\n\n  [bold cyan]💡 Try:[/bold cyan] {tip}"
        if dym: body += f"\n\n  [bold cyan]🤔 Did you mean:[/bold cyan] neuro run \"{dym}\""

        console.print(Panel(body, title=header, border_style=color))
        return

    if result.output is not None:
        if isinstance(result.output, dict):
            if "entries"   in result.output: _render_files(result.output);   return
            if "processes" in result.output: _render_procs(result.output);   return
            if "results"   in result.output and "query" in result.output:
                _render_search(result.output); return
            if "launched"  in result.output: _render_launch(result.output); return
            if "opened"    in result.output: _render_browser(result.output); return
            if "stdout"    in result.output and "shell" in result.output:
                _render_terminal(result.output); return
            if "stdout"    in result.output:
                stdout = result.output.get("stdout", "").strip()
                stderr = result.output.get("stderr", "").strip()
                if stdout: console.print(Panel(stdout, title=header, border_style=color))
                if stderr: console.print(f"[yellow]stderr:[/yellow] {stderr[:300]}")
                return
        console.print(f"[{color}]{icon}[/{color}] {result.output}")
    else:
        console.print(f"[{color}]{icon} {result.status.value}[/{color}] ({result.duration_seconds:.2f}s)")

    if verbose and result.metadata:
        p = result.metadata.get("pro", {}); i = result.metadata.get("ilp", {}); u = result.metadata.get("ugl", {})
        console.print(
            f"[dim]  PRO σ={p.get('sigma_k',0):.2f} R={p.get('R_k',0):.2f} | "
            f"ILP P={i.get('pause_ratio',0):.2f} {i.get('exec_class','?')} | "
            f"UGL G={u.get('G',0):.3f} ✓={u.get('permit','?')}[/dim]"
        )


def _render_files(output: dict):
    table = Table(title=f"[bold]{output.get('path','')}[/bold]  ({output['count']} items)",
                  header_style="bold cyan")
    table.add_column("Name", style="cyan"); table.add_column("Type", style="magenta")
    table.add_column("Size", justify="right"); table.add_column("Perms", style="dim")
    for e in output["entries"]:
        t = "[blue]DIR[/blue]" if e["is_dir"] else "file"
        s = f"{e['size_bytes']:,}" if not e["is_dir"] else "—"
        table.add_row(e["name"], t, s, e.get("permissions", ""))
    console.print(table)


def _render_procs(output: dict):
    table = Table(title=f"Processes ({output['count']})", header_style="bold cyan")
    table.add_column("PID", style="cyan", justify="right"); table.add_column("Name", style="bold")
    table.add_column("Status"); table.add_column("CPU%", justify="right"); table.add_column("MB", justify="right")
    for p in output["processes"][:50]:
        table.add_row(str(p["pid"]), p["name"], p["status"],
                      f"{p['cpu_percent']:.1f}", f"{p['memory_mb']:.1f}")
    console.print(table)


def _render_search(output: dict):
    from rich.table import Table
    results = output.get("results", [])
    query   = output.get("query", "")
    count   = output.get("count", len(results))

    if not results:
        console.print(f"[yellow]No results for:[/yellow] {query}")
        tip = output.get("browser_url") or output.get("tip")
        if tip:
            console.print(f"[dim]→ {tip}[/dim]")
        return

    # Web search results
    if any(r.get("type") in ("instant_answer", "abstract", "related")
           for r in results):
        console.print(f"\n[bold cyan]🌐 Web search:[/bold cyan] {query}\n")
        for r in results:
            t = r.get("type", "")
            if t == "instant_answer":
                console.print(f"[bold green]⚡ {r['snippet']}[/bold green]\n")
            elif t == "abstract":
                console.print(f"[bold]{r['title']}[/bold]")
                console.print(f"  {r['snippet']}")
                if r.get("url"):
                    console.print(f"  [dim blue]{r['url']}[/dim blue]")
                console.print()
            elif t == "related":
                console.print(f"  [dim]• {r['snippet'][:100]}[/dim]")
        url = output.get("browser_url", "")
        if url:
            console.print(f"\n[dim]→ Full results: {url}[/dim]")
        return

    # File search results
    table = Table(title=f"[bold]Search: {query}[/bold]  ({count} found)",
                  header_style="bold cyan")
    table.add_column("Name",  style="cyan")
    table.add_column("Type",  style="magenta")
    table.add_column("Size",  justify="right")
    table.add_column("Path",  style="dim")
    for r in results[:40]:
        t    = r.get("type", "file")
        size = f"{r.get('size', 0):,}" if t == "file" else "—"
        path = str(r.get("path", ""))
        name = r.get("name", "")
        # Shorten path for display
        if len(path) > 60:
            path = "…" + path[-58:]
        table.add_row(name, t, size, path)
    console.print(table)

    if count > 40:
        console.print(f"[dim]  … and {count - 40} more results[/dim]")


def _render_launch(output: dict):
    if output.get("launched"):
        console.print(f"[green]✔ {output.get('message', 'App launched')}[/green]")
    else:
        console.print(f"[red]✗ Could not launch:[/red] {output.get('error', 'unknown error')}")
        tip = output.get("tip")
        if tip:
            console.print(f"[dim]→ {tip}[/dim]")
        known = output.get("known_apps", [])
        if known:
            console.print(f"[dim]Known apps: {', '.join(known[:10])}[/dim]")


def _render_browser(output: dict):
    if output.get("opened"):
        console.print(f"[green]✔ {output.get('message', 'Browser opened')}[/green]")
        console.print(f"[dim]  URL: {output.get('url', '')}[/dim]")
    else:
        console.print(f"[red]✗ {output.get('error', 'Failed to open browser')}[/red]")


def _render_terminal(output: dict):
    shell      = output.get("shell", "shell")
    returncode = output.get("returncode", 0)
    stdout     = (output.get("stdout") or "").strip()
    stderr     = (output.get("stderr") or "").strip()
    duration   = output.get("duration_s", 0)
    success    = output.get("success", returncode == 0)

    color  = "green" if success else "red"
    icon   = "✔" if success else "✗"
    status = "completed" if success else f"exit code {returncode}"

    console.print(f"[{color}]{icon} {shell.upper()}[/{color}] "
                  f"[dim]{status} in {duration:.2f}s[/dim]")

    if stdout:
        from rich.panel import Panel
        console.print(Panel(stdout, title=f"[dim]{shell} output[/dim]",
                            border_style="dim", padding=(0, 1)))
    if stderr:
        console.print(f"[yellow]stderr:[/yellow] {stderr[:400]}")
