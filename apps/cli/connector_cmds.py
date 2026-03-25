"""
CLI commands for NeuroShell Connect — manage connectors.

Usage:
  neuro connector list              — list all connectors
  neuro connector status            — show configured connectors
  neuro connector test microsoft    — test a connector
  neuro connector add clio          — add a new connector
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

console = Console()
app     = typer.Typer(help="Manage NeuroShell Connect connectors")


@app.command("list")
def list_connectors():
    """List all available connectors and their status."""
    from neuroshell.connectors.registry import ConnectorRegistry
    connectors = ConnectorRegistry().list_all()

    table = Table(title="NeuroShell Connect — Available Connectors",
                  header_style="bold cyan")
    table.add_column("Connector",   style="bold")
    table.add_column("Status",      style="green")
    table.add_column("Actions",     justify="right")
    table.add_column("Description")

    all_connectors = [
        ("microsoft",   "Microsoft 365 — Outlook, Calendar, Teams"),
        ("gmail",       "Gmail — send email via SMTP"),
        ("clio",        "Clio — legal case management"),
        ("salesforce",  "Salesforce — CRM leads and contacts"),
        ("ringcentral", "RingCentral — SMS and calls"),
    ]

    # Check configured status
    config_map = {c["name"]: c for c in connectors}

    for name, desc in all_connectors:
        configured = name in config_map
        status     = "[green]✓ Configured[/green]" if configured else "[dim]✗ Not configured[/dim]"
        actions    = str(len(config_map[name]["actions"])) if configured else "—"
        table.add_row(name, status, actions, desc)

    console.print(table)
    console.print(
        "\n[dim]Configure connectors: add credentials to your [bold].env[/bold] file[/dim]"
    )
    console.print("[dim]Then run: [bold]neuro connector test <name>[/bold][/dim]\n")


@app.command("status")
def connector_status():
    """Show detailed status of configured connectors."""
    from neuroshell.connectors.registry import ConnectorRegistry
    registry    = ConnectorRegistry()
    connectors  = registry.list_all()

    if not connectors:
        console.print("[yellow]No connectors configured.[/yellow]")
        console.print("\nTo configure:")
        console.print("  [bold]Microsoft 365:[/bold] Add MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET to .env")
        console.print("  [bold]Gmail:[/bold]         Add SMTP_USER and SMTP_PASSWORD to .env")
        console.print("  [bold]Clio:[/bold]          Add CLIO_API_KEY to .env")
        console.print("  [bold]Salesforce:[/bold]    Add SALESFORCE_CLIENT_ID to .env")
        return

    for c in connectors:
        console.print(Panel(
            f"[bold]{c['name']}[/bold]\n"
            f"Actions: {', '.join(c['actions'][:5])}"
            + (f", +{len(c['actions'])-5} more" if len(c['actions']) > 5 else ""),
            title=f"[green]✓[/green] {c['name']}",
            border_style="green",
        ))


@app.command("test")
def test_connector(name: str = typer.Argument(..., help="Connector name")):
    """Test if a connector is working correctly."""
    import asyncio
    from neuroshell.connectors.registry import ConnectorRegistry
    from neuroshell.connectors.base import ConnectorContext

    registry  = ConnectorRegistry()
    connector = registry.get(name)

    if not connector:
        console.print(f"[red]Connector '{name}' not found or not configured.[/red]")
        console.print(f"\nAvailable: {[c['name'] for c in registry.list_all()]}")
        return

    ctx = ConnectorContext(user_id="test")

    async def _test():
        ok = await connector.authenticate(ctx)
        if ok:
            console.print(f"[green]✓[/green] {name}: Authentication OK")
            # Test a dry run
            action = connector.supported_actions[0] if connector.supported_actions else "test"
            result = await connector.dry_run(action, {}, ctx)
            if result.success:
                console.print(f"[green]✓[/green] {name}: Dry run OK ({action})")
            else:
                console.print(f"[yellow]⚠[/yellow] {name}: Dry run failed — {result.error}")
        else:
            console.print(f"[red]✗[/red] {name}: Authentication failed")
            console.print(f"  Check credentials in .env file")

    asyncio.run(_test())


@app.command("route")
def show_routing(command: str = typer.Argument(..., help="Natural language command")):
    """Show how NeuroShell would route a command (Connect vs Direct)."""
    from neuroshell.pipeline.parser import FallbackParser
    from neuroshell.pipeline.planner import Planner
    from neuroshell.pipeline.router import ExecutionRouter

    intent = FallbackParser().parse(command)
    plan   = Planner().plan(intent)
    route  = ExecutionRouter().route(plan)

    mode_color = "green" if route.mode.value == "connect" else "cyan"
    console.print(Panel(
        f"[bold]Command:[/bold]   {command}\n"
        f"[bold]Action:[/bold]    {intent.action}\n"
        f"[bold]Mode:[/bold]      [{mode_color}]{route.mode.value.upper()}[/{mode_color}]\n"
        f"[bold]Connector:[/bold] {route.connector or '—'}\n"
        f"[bold]Engine:[/bold]    {route.engine or '—'}\n"
        f"[bold]Reason:[/bold]    {route.reason}",
        title="Routing Decision",
        border_style=mode_color,
    ))


@app.command("add")
def add_connector(name: str = typer.Argument(..., help="Connector to configure")):
    """Interactive setup for a connector."""
    setup_guides = {
        "microsoft": [
            "1. Go to https://portal.azure.com → App registrations",
            "2. Create new registration → add redirect URI",
            "3. Add to .env:",
            "   MICROSOFT_CLIENT_ID=...",
            "   MICROSOFT_CLIENT_SECRET=...",
            "4. Run: neuro auth microsoft",
        ],
        "gmail": [
            "1. Enable 2-Step Verification: https://myaccount.google.com/security",
            "2. Create App Password: https://myaccount.google.com/apppasswords",
            "3. Add to .env:",
            "   SMTP_USER=youremail@gmail.com",
            "   SMTP_PASSWORD=your-16-char-app-password",
            "   SMTP_ENABLED=true",
        ],
        "clio": [
            "1. Go to https://app.clio.com/settings/developer",
            "2. Create an API key",
            "3. Add to .env:",
            "   CLIO_API_KEY=...",
        ],
        "salesforce": [
            "1. Go to Salesforce Setup → App Manager → New Connected App",
            "2. Add to .env:",
            "   SALESFORCE_CLIENT_ID=...",
            "   SALESFORCE_CLIENT_SECRET=...",
        ],
        "ringcentral": [
            "1. Go to https://developers.ringcentral.com",
            "2. Create an app and get credentials",
            "3. Add to .env:",
            "   RINGCENTRAL_CLIENT_ID=...",
            "   RINGCENTRAL_ACCESS_TOKEN=...",
            "   RINGCENTRAL_PHONE=+1XXXXXXXXXX",
        ],
    }

    guide = setup_guides.get(name.lower())
    if not guide:
        console.print(f"[red]Unknown connector: {name}[/red]")
        console.print(f"Available: {list(setup_guides.keys())}")
        return

    console.print(f"\n[bold cyan]Setup guide for {name}:[/bold cyan]\n")
    for step in guide:
        console.print(f"  {step}")
    console.print(f"\nAfter setup, run: [bold]neuro connector test {name}[/bold]\n")
