"""Renderer: turns Events into terminal output.

Live mode skips the USER_MESSAGE echo (the user just typed it at the prompt);
replay prints it, so a resumed session reads the same as the original.

The `harness` block in config.json controls what extra detail is shown:
  - token_count_show            -> USAGE line under each model call
  - cachec_hash_check_show      -> include cache_read in that line
  - show_sime_taken_to_respond  -> wall-clock time at TURN_END
"""
from __future__ import annotations

import time, shutil
from typing import Iterable

from rich.console import Console
from rich.markdown import Markdown
from rich.rule import Rule
from rich.text import Text

from cli.events import Event
from utils.config import ConfigManager

MAX_RESULT_LINES = 2
MAX_ARG_CHARS    = 500

BOOK_CLOTH = "#CC785C"
FOCUS      = "#61AAF2"
ERROR_CLR  = "#BF4D43"
DIM_RED    = "#C05757"
DIM_GREEN  = "#28994A"
class Renderer:
    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()

        # harness display flags; refreshed by refresh_flags() after /config saves
        self.refresh_flags()

        self._turn_start: float = 0.0

    def refresh_flags(self) -> None:
        cfg = ConfigManager().get_config().get("harness", {})
        self.show_tokens  = bool(cfg.get("token_count_show", False))
        self.show_cache   = bool(cfg.get("cachec_hash_check_show", False))
        self.show_time    = bool(cfg.get("show_sime_taken_to_respond", False))

    # ------------------------------------------------------------------ public API
    def render(self, event: Event, live: bool = True) -> None:
        handler = getattr(self, f"_on_{event.type.value}", None)
        if handler is not None:
            handler(event, live)

    def render_replay(self, events: Iterable[Event]) -> None:
        for event in events:
            self.render(event, live=False)

    def info(self, text: str) -> None:
        """Non-persisted notices (slash-command output, hints)."""
        self.console.print(text)

    def error(self, lines: list[str]) -> None:
        """A failed turn: a red headline, then short dim detail lines."""
        if not lines:
            return
        self.console.print(f"[bold #BF4D43]✖ {lines[0]}[/]")
        for line in lines[1:]:
            self.console.print(f"  [dim]{line}[/]", highlight=False)

    # ------------------------------------------------------------------ handlers
    def _on_user_message(self, e: Event, live: bool) -> None:
        if live:
            self._turn_start = time.time()      # start the TURN_END timer
            return                              # echo skipped: user already typed it
        self.console.rule(style=BOOK_CLOTH)
        self.console.print(Text.assemble(("⟩ ", "bold cyan"), e.payload.get("text", "")))
        self.console.rule(style=BOOK_CLOTH)
        self.console.print("")

    def _on_assistant_text(self, e: Event, live: bool) -> None:
        self.console.print("\n⬤ ", end="")
        self.console.print(Markdown(e.payload.get("text", "")))

    def _on_assistant_think(self, e: Event, live: bool) -> None:
        self.console.print(Text(e.payload.get("text", ""), style="dim"))

    def _on_tool_call(self, e: Event, live: bool) -> None:
        self._print_tool_header(e)
        self._print_tool_output(e)

    def _on_usage(self, e: Event, live: bool) -> None:
        if not self.show_tokens:
            return
        p = e.payload
        cache_read = p.get("cache_read",0)
        context_fill = p.get("total_tokens",0)
        input_tokens = p.get("input_tokens",0)
        
        from utils.config import ConfigManager
        config_manager = ConfigManager()
        config = config_manager.get_config()
        
        num_ctx = config.get(e.agent).get("num_ctx")
        
        context_pct = (context_fill / num_ctx * 100) if num_ctx else 0.0
        cache_pct = (cache_read / input_tokens * 100) if input_tokens else 0.0
        self.console.print(f"[dim green] Context {context_pct:.2f}%  cache hit {cache_pct:.2f}%[/]")
        self.console.print("")

    def _on_compaction(self, e: Event, live: bool) -> None:
        self.console.print()
        self.console.print(Rule("[context compacted]", style="magenta"))
        self.console.print()

    def _on_error(self, e: Event, live: bool) -> None:
        style = "yellow" if e.payload.get("recoverable") else "bold red"
        self.console.print(Text(f"! {e.payload.get('message', 'error')}", style=style))

    def _on_turn_end(self, e: Event, live: bool) -> None:
        if self.show_time and self._turn_start:
            dt = time.time() - self._turn_start
            self.console.print(Text(f"  ({dt:.2f}s)", style="dim"))
        self._turn_start = 0.0
        self.console.print()

    # ------------------------------------------------------------------ tool call helpers
    def _print_tool_header(self, e: Event) -> None:
        name     = e.payload.get("name", "?")
        args_str = self._format_args(name, e.payload.get("args") or {})
        self.console.print(f"[green] ⬤ [/] [bold]{name}[/] {args_str}")

    def _format_args(self, name: str, raw_args: dict) -> str:
        """Header text for a tool call. Add a branch for a tool that needs its own format."""
        if name=="add":
            return f" {raw_args.get("a","?")} + {raw_args.get("b","?")}"
        
        if name=="Bash":
            width, _ = shutil.get_terminal_size()
            return f" $ cmd ~ {raw_args.get("command")[:(width-18)]}"
        
        if name=="Read":
            return f" File {raw_args.get("filePath")} from {raw_args.get("start","")} to {raw_args.get("end","")}"

        if name=="Write":
            return f" File {raw_args.get("filePath")}"
        
        if name == "Edit":
            old_str = raw_args.get("old_str", "")
            new_str = raw_args.get("new_str", "")
            return f"\n[{DIM_RED}]- {old_str}[/]\n+ [{DIM_GREEN}]{new_str}[/]"

        parts = [f"{k} {v}" for k, v in raw_args.items()]
        args_str = (" " + " ".join(parts)) if parts else ""
        if len(args_str) > MAX_ARG_CHARS:
            args_str = args_str[:MAX_ARG_CHARS - 1] + "…"
        return args_str

    def _print_tool_output(self, e: Event) -> None:
        style = "red" if e.payload.get("is_error") else "dim"
        lines = (e.payload.get("content").strip() or "").splitlines() or ["(no output)"]
        shown = lines[:MAX_RESULT_LINES]
        for i, line in enumerate(shown):
            prefix = " L " if i == 0 else "   "
            self.console.print(Text(prefix + line, style=style),
                               overflow="ellipsis", no_wrap=False)
        hidden = len(lines) - len(shown)
        if hidden > 0 or e.payload.get("truncated"):
            extra = f"… +{hidden} lines" if hidden > 0 else "… output truncated"
            self.console.print(Text("    " + extra, style=style))
        self.console.print("")

    def _on_compaction(self, e: Event, live: bool) -> None:
        before = e.payload.get("tokens_before")
        after  = e.payload.get("tokens_after")
        if before is not None and after is not None:
            label = "[context compacted: " + str(before) + " -> " + str(after) + " tokens]"
        else:
            label = "[context compacted]"
        self.console.print()
        self.console.print(Rule(label, style="magenta"))
        self.console.print()