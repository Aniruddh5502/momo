# renderer/console.py
import sys
from rich.console import Console
from rich.markdown import Markdown

from cli.events import Event, EventType
from cli.base import Renderer

DISPLAY_MAX = 4000


class ConsoleRenderer(Renderer):
    """Streams Events to the terminal.

    Works for both live (fed from agent.run) and replay (fed from
    SessionStore.load_events). Set `echo_user=False` if the REPL loop
    already printed the prompt."""

    def __init__(self, *, echo_user: bool = True, show_usage: bool = True):
        self.console     = Console()
        self.echo_user   = echo_user
        self.show_usage  = show_usage
        self._in_think   = False

    def _flush_think(self) -> None:
        if self._in_think:
            self.console.print()
            self._in_think = False

    def render(self, event: Event) -> None:
        t = event.type

        if t is EventType.USER_MESSAGE:
            if self.echo_user:
                self.console.print(f"\n[bold cyan]You :[/] {event.payload['text']}")
            else:
                self.console.print()
            self._in_think = False
            self.console.print("[bold green]Momo:[/] ", end="")

        elif t is EventType.ASSISTANT_THINK:
            text = event.payload.get("text", "")
            if text:
                self.console.print(f"[grey50]{text}[/]", end="")
                self._in_think = True

        elif t is EventType.ASSISTANT_TEXT:
            self._flush_think()
            self.console.print(event.payload.get("text", ""), end="")

        elif t is EventType.TOOL_CALL:
            self._flush_think()
            self.console.print(
                f"\n[dim]→ tool[/] [bold]{event.payload['name']}[/]"
                f"({event.payload['args']})"
                f" [dim]{'ERROR' if event.payload['is_error'] else 'ok'}"
                f"[/] → {event.payload['content'][:120]}"
            )
            self.console.print("[bold green]Momo:[/] ", end="")

        elif t is EventType.USAGE and self.show_usage:
            p = event.payload
            self.console.print(
                f"\n[dim]\\[usage] in={p['input_tokens']} out={p['output_tokens']}"
                f" cache={p['cache_read']}[/]"
            )

        elif t is EventType.ERROR:
            self._flush_think()
            self.console.print(f"\n[red]ERROR:[/] {event.payload.get('message')}")

        elif t is EventType.COMPACTION:
            self._flush_think()
            self.console.print(f"\n[dim]\\[compacted] {event.payload['summary'][:200]}[/]")

        elif t is EventType.TURN_END:
            self._flush_think()
            self.console.print()   # newline

    def close(self) -> None:
        self._flush_think()