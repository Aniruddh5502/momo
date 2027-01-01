"""Renderer: turns Events into terminal output.

Live mode skips the USER_MESSAGE echo (the user just typed it at the prompt);
replay prints it, so a resumed session reads the same as the original.

Subagent output: every event carries the name of the agent that produced it.
When that name is in `agent_styles` (filled from each subagent's .md file), every
line of that event is printed in the subagent's own color. The main agent keeps
its usual colors.

All text that comes from the model, tools, or the filesystem is placed into
rich.text.Text objects rather than markup strings, so brackets in that text
are never parsed as style tags.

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
FOCUS      = "#446381"
ERROR_CLR  = "#BF4D43"
DIM_RED    = "#C05757"
DIM_GREEN  = "#28994A"
THINK_CLR  = "#8C8C8C"   # main agent's thinking color; change to taste
STATUS_CLR = "#8C8C8C"   # main agent's context-usage and elapsed-time color; change to taste


class Renderer:
    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console(force_terminal=True)

        # subagent name -> Rich style string (its "color" frontmatter, e.g. "dim #ec4b4b")
        self.agent_styles: dict[str, str] = {}
        # style of the event being rendered right now; None for the main agent
        self._style: str | None = None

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
        self._style = self.agent_styles.get(event.agent)
        try:
            handler = getattr(self, f"_on_{event.type.value}", None)
            if handler is not None:
                handler(event, live)
        finally:
            self._style = None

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
        self.console.print(Text(f"✖ {lines[0]}", style=f"bold {ERROR_CLR}"))
        for line in lines[1:]:
            self.console.print(Text(f"  {line}", style="dim"), highlight=False)

    # ------------------------------------------------------------------ printing
    def _say(self, renderable="", **kwargs) -> None:
        """console.print, in the subagent's color when the current event came from a subagent."""
        if self._style and "style" not in kwargs:
            kwargs["style"] = self._style
        self.console.print(renderable, **kwargs)

    def _pick(self, default: str) -> str:
        """The subagent's color if one is active, otherwise the main agent's default."""
        return self._style or default

    # ------------------------------------------------------------------ handlers
    def _on_user_message(self, e: Event, live: bool) -> None:
        if live:
            self._turn_start = time.time()      # start the TURN_END timer
            return                              # echo skipped: user already typed it
        self.console.rule(style=BOOK_CLOTH)
        self.console.print(Text.assemble(("⟩ ", "bold cyan"), e.payload.get("text", "")))
        self.console.rule(style=BOOK_CLOTH)

    def _on_subagent_start(self, e: Event, live: bool) -> None:
        mode = "new session" if e.payload.get("new_session") else "continued session"
        self._say(Text(
            f"⏩ {e.payload.get('name', e.agent)} · {mode} {e.payload.get('session_id', '')}",
            style=self._pick("bold"),
        ))

    def _on_assistant_text(self, e: Event, live: bool) -> None:
        self._say("\n⬤ ", end="")
        self._say(Markdown(e.payload.get("text", ""), style=self._style or "none"))

    def _on_assistant_think(self, e: Event, live: bool) -> None:
        self._say(Text(str(e.payload.get("text", "")), style=self._pick(f"dim {THINK_CLR}")))

    def _on_tool_call(self, e: Event, live: bool) -> None:
        self._print_tool_header(e)
        self._print_tool_output(e)

    def _on_usage(self, e: Event, live: bool) -> None:
        if not self.show_tokens:
            return
        p = e.payload
        cache_read   = p.get("cache_read", 0)
        context_fill = p.get("total_tokens", 0)
        input_tokens = p.get("input_tokens", 0)

        # num_ctx travels with the event (subagents have their own model section);
        # the config lookup is the fallback for events that do not carry it
        num_ctx = p.get("num_ctx") or (ConfigManager().get_config().get(e.agent) or {}).get("num_ctx")

        context_pct = (context_fill / num_ctx * 100) if num_ctx else 0.0
        cache_pct   = (cache_read / input_tokens * 100) if input_tokens else 0.0
        self._say(Text(f"context {context_pct:.0f}%  cache {cache_pct:.0f}%", style=self._pick(f"dim {STATUS_CLR}")))

    def _on_error(self, e: Event, live: bool) -> None:
        style = self._style or ("yellow" if e.payload.get("recoverable") else "bold red")
        self._say(Text(f"! {e.payload.get('message', 'error')}", style=style))

    def _on_turn_end(self, e: Event, live: bool) -> None:
        if self.show_time and self._turn_start:
            dt = time.time() - self._turn_start
            self._say(Text(f"worked for {dt:.0f}s", style=self._pick(f"dim {STATUS_CLR}")))
        self._turn_start = 0.0

    def _on_compaction(self, e: Event, live: bool) -> None:
        before = e.payload.get("tokens_before")
        after  = e.payload.get("tokens_after")
        if before is not None and after is not None:
            label = f"context compacted: {before} -> {after} tokens"
        else:
            label = "context compacted"
        self._say(Rule(Text(f"[{label}]"), style=self._pick("dim")))

    # ------------------------------------------------------------------ tool call helpers
    def _print_tool_header(self, e: Event) -> None:
        name = e.payload.get("name", "?")
        args = self._format_args(name, e.payload.get("args") or {})

        header = Text()
        if self._style:
            # one color for the whole line, so the subagent's color is not overridden
            args.stylize(self._style)
            header.append(f"⬤ {name}", style=self._style)
        else:
            header.append("⬤ ", style="green")
            header.append(name, style="bold")
        header.append_text(args)
        self._say(header)

    def _format_args(self, name: str, raw_args: dict) -> Text:
        """Header text for a tool call, as a Text object. Add a branch for a tool that needs its own format."""
        if name == "add":
            return Text(f" {raw_args.get('a', '?')} + {raw_args.get('b', '?')}")

        if name == "Bash":
            width, _ = shutil.get_terminal_size()
            command = str(raw_args.get("command", ""))
            return Text(f" $ cmd ~ {command[:(width - 18)]}")

        if name == "Read":
            return Text(f" File {raw_args.get('filePath')} from {raw_args.get('start', '')} to {raw_args.get('end', '')}")

        if name == "Write":
            return Text(f" File {raw_args.get('filePath')}")

        if name == "Subagent":
            mode = "new session" if raw_args.get("new_session") else "continue session"
            prompt = str(raw_args.get("prompt", ""))
            return Text(f" {raw_args.get('agent', '?')} ({mode}) {prompt[:MAX_ARG_CHARS]}")

        if name == "Edit":
            old_str = str(raw_args.get("old_str", ""))
            new_str = str(raw_args.get("new_str", ""))
            if self._style:
                return Text(f"\n- {old_str}\n+ {new_str}")
            diff = Text("\n")
            diff.append(f"- {old_str}", style=f"white on {DIM_RED}")
            diff.append("\n")
            diff.append(f"+ {new_str}", style=f"white on {DIM_GREEN}")
            return diff

        parts = [f"{k} {v}" for k, v in raw_args.items()]
        args_str = (" " + " ".join(parts)) if parts else ""
        if len(args_str) > MAX_ARG_CHARS:
            args_str = args_str[:MAX_ARG_CHARS - 1] + "…"
        return Text(args_str)

    def _print_tool_output(self, e: Event) -> None:
        style = self._style or ("dim red" if e.payload.get("is_error") else f"dim {FOCUS}")
        content = (e.payload.get("content") or "").strip()
        lines = content.splitlines() or ["(no output)"]

        # wrap lines to the space available
        width, _ = shutil.get_terminal_size()
        line_length = width - 3

        wrapped = []
        for line in lines:
            if len(line) > line_length:
                for i in range(0, len(line), line_length):
                    wrapped.append(line[i:i + line_length])
            else:
                wrapped.append(line)

        shown = wrapped[:MAX_RESULT_LINES]
        for i, line in enumerate(shown):
            prefix = "L " if i == 0 else ""
            self._say(Text(prefix + line, style=style), overflow="ellipsis", no_wrap=False)
        hidden = len(wrapped) - len(shown)
        if hidden > 0 or e.payload.get("truncated"):
            extra = f"… +{hidden} lines" if hidden > 0 else "… output truncated"
            self._say(Text(extra, style=style))
