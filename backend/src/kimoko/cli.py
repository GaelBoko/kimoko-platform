"""`kimoko` command line (completed in E0.7)."""

from __future__ import annotations

import typer

app = typer.Typer(name="kimoko", no_args_is_help=True, add_completion=False)


@app.callback()
def _root() -> None:
    """Kimoko command line."""


def main() -> None:
    app()
