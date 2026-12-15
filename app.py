"""REPL entry point: python app.py [--agent NAME] [--resume [ID]] [--project DIR]"""
from __future__ import annotations

import argparse
from pathlib import Path

from rich.console import Console

from store.session import SessionStore
from cli.tui_app import TuiApp

console = Console()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="momo")
    parser.add_argument("--agent", default="main")
    parser.add_argument("--project", default=None, help="project root (default: cwd)")
    parser.add_argument(
        "--resume", nargs="?", const="latest", default=None,
        help="resume latest session, or the one matching ID",
    )
    args = parser.parse_args(argv)

    project_root = Path.cwd()
    store = SessionStore()

    if args.resume:
        if args.resume == "latest":
            session = store.latest(project_root)
            if session is None:
                console.print(
                    f"[yellow]No sessions to resume in {project_root}; starting fresh.[/]"
                )
                session = store.create(args.agent, project_root)
        else:
            try:
                session = store.load(args.resume)
            except (FileNotFoundError, ValueError) as exc:
                console.print(f"[red]{exc}[/]")
                raise SystemExit(1)
    else:
        session = store.create(args.agent, project_root)

    TuiApp(session, store).run()


if __name__ == "__main__":
    main()