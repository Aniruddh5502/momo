"""REPL entry point: python app.py [--agent NAME] [--resume [ID]] [--project DIR]"""
from __future__ import annotations

import argparse
from pathlib import Path

from rich.console import Console
from prompt_toolkit import PromptSession
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory

# local imports
from harness.harness import Harness
from harness.init_system import MomoSetup
from store.session import SessionStore
from cli.start_page import draw_startpage
from cli.slash_autocomplete import SlashCompleter

book_cloth      =   "#CC785C"
error           =   "#BF4D43"
focus           =   "#61AAF2"
white           =   "#FFFFFF"
black           =   "#000000"
cloud_light     =   "#BFBFBA"

console = Console()

def _make_session() -> PromptSession:
        """Configures the prompt toolkit session with production keybindings."""
        bindings = KeyBindings()
        
        # the key bindings or real time input handling
        @bindings.add("escape", "enter")
        def _submit(event):
            event.current_buffer.validate_and_handle()
        @bindings.add("enter")
        def _newline(event):
            event.current_buffer.insert_text("\n")
            
        @bindings.add("/")
        def _slash(event):
            buf = event.current_buffer
            buf.insert_text("/")
            buf.start_completion(select_first=True)
        
        return PromptSession(key_bindings=bindings, 
                             multiline=True,
                             completer=SlashCompleter(),
                             complete_while_typing=True,
                             auto_suggest=AutoSuggestFromHistory(),)

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="momo")
    parser.add_argument("--agent",   default="main")
    parser.add_argument("--project", default=None, help="project root (default: cwd)")
    parser.add_argument("--resume",  nargs="?", const="latest", default=None,
                        help="resume latest session, or the one matching ID")
    args = parser.parse_args(argv)

    project_root = Path.cwd()
    store = SessionStore()

    if args.resume:
        if args.resume == "latest":
            session = store.latest(project_root)
            if session is None:
                console.print(f"[yellow]No sessions to resume in {project_root}; starting fresh.[/]")
                session = store.create(args.agent, project_root)
        else:
            try:
                session = store.load(args.resume)
            except (FileNotFoundError, ValueError) as exc:
                console.print(f"[red]{exc}[/]")
                raise SystemExit(1)
    else:
        session = store.create(args.agent, project_root)

    # setting up .momo/
    momo_setup = MomoSetup(project_root=project_root)
    momo_setup._setup_config()
    
    try:
        harness = Harness(session, store=store)
    except Exception as exc:
        console.print(f"[bold red]Failed to start: {type(exc).__name__}: {exc}[/]")
        raise SystemExit(1)

    prompt_session = _make_session()
    
    draw_startpage(session=session)
    
    while not harness.should_exit:
        
        console.rule(style=f"{book_cloth}")
        try:
            with patch_stdout(raw=True):
                text = prompt_session.prompt(ANSI("\x1b[1;36m ⟩  \x1b[0m"))
        except (EOFError, KeyboardInterrupt):
            console.rule(style=f"{book_cloth}")
            console.print()
            break
        console.rule(style=f"{book_cloth}")
        harness.handle(text)


if __name__ == "__main__":
    main()