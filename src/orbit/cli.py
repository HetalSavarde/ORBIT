"""ORBIT command line (FR-22). Only stubs exist; tasks are assigned by the lead or co-lead."""

import typer

app = typer.Typer(help="ORBIT resilience lab")


@app.command()
def up() -> None:
    """Start the server and open the UI."""
    typer.echo("orbit up: not implemented yet")


@app.command()
def run(scenario: str) -> None:
    """Run a scenario headless."""
    typer.echo(f"orbit run {scenario}: not implemented yet")


@app.command()
def reset() -> None:
    """Kill switch: restore everything to the pre-experiment snapshot."""
    typer.echo("orbit reset: not implemented yet")


if __name__ == "__main__":
    app()
