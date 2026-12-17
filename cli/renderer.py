"""Renderer: turns agent events into lines of text in the transcript.

Text from the user, the model or a tool is printed with Text(...), which never
reads square brackets as formatting. Anything printed with a markup string
must go through escape() first.

The `harness` block in config.json controls the extra detail that is shown:
  - token_count_show            -> a "Context" line after each model call
  - cachec_hash_check_show      -> also show the cache-hit percentage on that line
  - show_sime_taken_to_respond  -> how long each turn took
"""
from __future__ import annotations

import shutil
import time
from typing import Iterable

from rich.console import Console
from rich.rule import Rule
from rich.text import Text

from cli.events import Event
from utils.config import ConfigManager

MAX_RESULT_LINES = 5
MAX_ARG_CHARS = 500

BOOK_CLOTH = "#CC785C"
FOCUS = "#61AAF2"
GREY = "#696969"
ERROR_GREY = "#874949"


class Renderer:
    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()
        self._turn_start = 0.0
        self.reload_flags()

    def reload_flags(self) -> None:
        """Read the `harness` display switches from config.json (called again after /config)."""
        cfg = ConfigManager().get_config().get("harness", {})
        self.show_tokens = bool(cfg.get("token_count_show", False))
        self.show_cache = bool(cfg.get("cachec_hash_check_show", False))
        self.show_time = bool(cfg.get("show_sime_taken_to_respond", False))

    # ------------------------------------------------------------------ public API
    def render(self, event: Event, live: bool = True) -> None:
        handler = getattr(self, "_on_" + event.type.value, None)
        if handler is not None:
            handler(event, live)

    def render_replay(self, events: Iterable[Event]) -> None:
        for event in events:
            self.render(event, live=False)

    def info(self, text: str) -> None:
        """A notice from a command. The text is Rich markup, so escape any user text in it."""
        self.console.print(text)

    # ------------------------------------------------------------------ handlers
    def _on_user_message(self, e: Event, live: bool) -> None:
        self._turn_start = time.time()
        if live:
            return                       # the user just typed it, so don't print it twice
        line = Text("⟩ ", style=BOOK_CLOTH)
        line.append(str(e.payload.get("text", "")), style=FOCUS)
        self.console.rule(style=BOOK_CLOTH)
        self.console.print(line)
        self.console.rule(style=BOOK_CLOTH)
        self.console.print("")

    def _on_assistant_text(self, e: Event, live: bool) -> None:
        if str(e.payload.get("text","")) != "":
            self.console.print(Text("⬤ " + str(e.payload.get("text", ""))))

    def _on_assistant_think(self, e: Event, live: bool) -> None:
        self.console.print(Text(str(e.payload.get("text", "")), style=GREY))

    def _on_tool_call(self, e: Event, live: bool) -> None:
        self._print_tool_header(e)
        self._print_tool_output(e)

    def _on_usage(self, e: Event, live: bool) -> None:
        if not self.show_tokens:
            return
        p = e.payload
        context_fill = p.get("total_tokens", 0)
        cache_read = p.get("cache_read", 0)
        input_tokens = p.get("input_tokens", 0)
        num_ctx = ConfigManager().get_config().get(e.agent, {}).get("num_ctx") or 1

        line = f"Context {context_fill / num_ctx * 100:.2f}% | Cache Hit {cache_read/input_tokens * 100:.1f}%"
        if self.show_cache and input_tokens:
            line += f"  cache hit {cache_read / input_tokens * 100:.2f}%"
        self.console.print(Text(" " + line, style="dim green"))
        self.console.print("")

    def _on_compaction(self, e: Event, live: bool) -> None:
        before = e.payload.get("tokens_before")
        after = e.payload.get("tokens_after")
        if before is not None and after is not None:
            label = f"[context compacted: {before} -> {after} tokens]"
        else:
            label = "[context compacted]"
        self.console.print()
        self.console.print(Rule(Text(label), style="magenta"))
        self.console.print()

    def _on_error(self, e: Event, live: bool) -> None:
        style = "yellow" if e.payload.get("recoverable") else "bold red"
        self.console.print(Text(f"! {e.payload.get('message', 'error')}", style=style))

    def _on_turn_end(self, e: Event, live: bool) -> None:
        if self.show_time and self._turn_start:
            seconds = time.time() - self._turn_start
            self.console.print(Text(f"  ({seconds:.2f}s)", style="dim"))
        self._turn_start = 0.0
        self.console.print()

    # ------------------------------------------------------------------ tool calls
    def _print_tool_header(self, e: Event) -> None:
        name = e.payload.get("name", "?")
        args_str = self._format_args(name, e.payload.get("args") or {})
        self.console.print(Text.assemble(
            ("⬤ ", "green"),
            (name, "bold"),
            (args_str, GREY),
        ))

    def _format_args(self, name: str, args: dict) -> str:
        """The short description of a tool call. Add a branch here for a tool that needs its own layout."""
        if name == "Bash":
            width, _ = shutil.get_terminal_size()
            command = str(args.get("command", ""))
            return " $ " + command[:max(10, width - 18)]

        if name == "Read":
            return f" File {args.get('filePath')} from {args.get('start')} to {args.get('end')}"

        if name == "Write":
            return f" File {args.get('filePath')}"

        if name == "Edit":
            return f"\n- {args.get('old_str', '')}\n+ {args.get('new_str', '')}"

        parts = [f"{key} {value}" for key, value in args.items()]
        text = (" " + " ".join(parts)) if parts else ""
        if len(text) > MAX_ARG_CHARS:
            text = text[:MAX_ARG_CHARS - 1] + "…"
        return text

    def _print_tool_output(self, e: Event) -> None:
        style = ERROR_GREY if e.payload.get("is_error") else GREY
        content = str(e.payload.get("content") or "").strip()
        lines = content.splitlines() or ["(no output)"]
        shown = lines[:MAX_RESULT_LINES]
        for i, line in enumerate(shown):
            prefix = " L " if i == 0 else "   "
            self.console.print(Text(prefix + line, style=style), overflow="ellipsis")
        hidden = len(lines) - len(shown)
        if hidden > 0 or e.payload.get("truncated"):
            extra = f"… +{hidden} lines" if hidden > 0 else "… output truncated"
            self.console.print(Text("    " + extra, style=style))
        self.console.print("")