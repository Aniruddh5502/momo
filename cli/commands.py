"""Slash commands: one class, handlers mutate the Session (or call into Harness)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from langchain_core.messages import HumanMessage

from cli.errors import format_error

if TYPE_CHECKING:
    from cli.animation import ThinkingAnimation
    from cli.renderer import Renderer
    from harness.harness import Harness
    from store.session import Session

book_cloth      =   "#CC785C"
error           =   "#BF4D43"
focus           =   "#61AAF2"
white           =   "#FFFFFF"
black           =   "#000000"
cloud_light     =   "#BFBFBA"

@dataclass
class CommandContext:
    harness: "Harness"
    renderer: "Renderer"
    animation: "ThinkingAnimation"


class Command:
    def __init__(self, command: str, description: str, meta: dict | None = None):
        self.command = command
        self.description = description
        self.meta = meta or {}

    def run(self, session: "Session", args: str, ctx: CommandContext) -> None:
        handler: Callable | None = self.meta.get("handler")
        if handler is not None:
            handler(session, args, ctx)


class CommandRegistry:
    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}

    def register(self, cmd: Command) -> None:
        self._commands[cmd.command] = cmd

    def all(self) -> list[Command]:
        return sorted(self._commands.values(), key=lambda c: c.command)

    def dispatch(self, text: str, session: "Session", ctx: CommandContext) -> bool:
        if not text.startswith("/"):
            return False
        name, _, args = text[1:].partition(" ")
        cmd = self._commands.get(name)
        if cmd is None:
            ctx.renderer.info(f"Unknown command: /{name}. Try /help.")
            return True
        cmd.run(session, args.strip(), ctx)
        return True


# ------------------------------------------------------------------ handlers

def _help(session, args, ctx):
    ctx.renderer.info("")
    ctx.renderer.info("Commands:")
    for cmd in ctx.harness.registry.all():
        ctx.renderer.info(f"  [{book_cloth}]/{cmd.command:<10}[/] [dim]{str(cmd.description)}[/]")
    ctx.renderer.info("")


def _exit(session, args, ctx):
    ctx.harness.request_exit()


def _clear(session, args, ctx):
    session.messages = []
    ctx.renderer.info("[dim]History cleared. No left messages in this session[/]")


def _btw(session, args, ctx):
    """Separate LLM call, no tools, no history pollution."""
    if not args:
        ctx.renderer.info("Usage: /btw <prompt>")
        return
    ctx.renderer.info(f"[btw] {args}")
    llm = ctx.harness.agent.model_factory.build(tools=None)
    try:
        reply = llm.invoke([HumanMessage(content=args)])
    except Exception as e:
        ctx.renderer.error(format_error(e))
        return
        return
    text = reply.content if isinstance(reply.content, str) else str(reply.content)
    ctx.renderer.info(text)

def _tools(session, args, ctx):
    ctx.renderer.info("")
    for t in ctx.harness.agent.tools:
        desc = (t.description or "").splitlines()[0] if t.description else ""
        ctx.renderer.info(f"  {t.name:<14} {desc}")
    ctx.renderer.info("")


def _status(session, args, ctx):
    agent = ctx.harness.agent
    cfg = agent.config_manager.config.get(agent.agent, {})
    ctx.renderer.info("")
    ctx.renderer.info(f"  [dim]Agent      [/][dim #f17746]{agent.agent}[/]")
    ctx.renderer.info(f"  [dim]Provider   [/][dim #f17746]{cfg.get('provider', '?')}[/]")
    ctx.renderer.info(f"  [dim]Model      [/][dim #f17746]{cfg.get('model', '?')}[/]")
    ctx.renderer.info(f"  [dim]NUM_CTX    [/][dim #f17746]{cfg.get('num_ctx', '?')}[/]")
    ctx.renderer.info(f"  [dim]Reasoning  [/][dim #f17746]{cfg.get('reasoning', '?')}[/]")
    ctx.renderer.info(f"  [dim]Messages   [/][dim #f17746]{len(session.messages)}[/]")
    ctx.renderer.info("")


def _agent(session, args, ctx):
    if not args:
        ctx.renderer.info(f"Current agent: {session.agent_type}")
        return
    ctx.harness.switch_agent(args)


def _sessions(session, args, ctx):
    rows = ctx.harness.store.list(Path(session.project_root), limit=20)
    if not rows:
        ctx.renderer.info("No sessions yet.")
        return
    ctx.renderer.info("")
    for s in rows:
        marker = "*" if s.id == session.id else " "
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(s.updated_at))
        title = (s.title or "(untitled)")[:40]
        ctx.renderer.info(
            f"[dim] {marker} {s.id:<14} {when:<17} {s.message_count:>3} msg[/][dim #f17746]  {title}[/]"
        )
    ctx.renderer.info("")


def _resume(session, args, ctx):
    store = ctx.harness.store
    if not args:
        latest = store.latest(Path(session.project_root))
        if latest is None:
            ctx.renderer.info("No sessions to resume.")
            return
        ctx.harness.resume(latest)
        return
    try:
        target = store.load(args)
    except (FileNotFoundError, ValueError) as exc:
        ctx.renderer.info(str(exc))
        return
    ctx.harness.resume(target)


def _new(session, args, ctx):
    from cli.start_page import draw_startpage
    draw_startpage(session=session)
    ctx.harness.new_session(args or None)


def _title(session, args, ctx):
    if not args:
        ctx.renderer.info(f"Title: {session.title or '(none)'}")
        return
    session.title = args
    ctx.renderer.info(f"Title set to \"{args}\"")


def _save(session, args, ctx):
    ctx.harness.save()
    ctx.renderer.info(f"Saved session {session.id}")


def _session(session, args, ctx):
    ctx.renderer.info("")
    ctx.renderer.info(f"[dim]  Session ID        [/][dim #f17746]{session.id}[/]")
    ctx.renderer.info(f"[dim]  Agent Type        [/][dim #f17746]{session.agent_type}[/]")
    ctx.renderer.info(f"[dim]  Working DIR       [/][dim #f17746]{session.project_root}[/]")
    ctx.renderer.info(f"[dim]  Session Title     [/][dim #f17746]{session.title or '(none)'}[/]")
    ctx.renderer.info(f"[dim]  Messages Number   [/][dim #f17746]{len(session.messages)}[/]")
    ctx.renderer.info(f"[dim]  Created           [/][dim #f17746]{time.strftime('%Y-%m-%d %H:%M', time.localtime(session.created_at))}[/]")
    ctx.renderer.info(f"[dim]  Updated           [/][dim #f17746]{time.strftime('%Y-%m-%d %H:%M', time.localtime(session.updated_at))}[/]")
    ctx.renderer.info("")

def _config(session, args, ctx):
    """Open the keyboard settings menu. Saved changes are applied to the running harness."""
    manager = ctx.harness.agent.config_manager
    try:
        changed = manager.manage_config()
    except (KeyboardInterrupt, SystemExit):
        changed = False

    if not changed:
        return

    # the menu saved config.json: refresh every copy the running harness keeps
    ctx.harness.config = manager.get_config()      # bash_permission is read from here
    ctx.renderer.refresh_flags()                   # token / timing display switches
    ctx.renderer.info("[dim]Settings saved to config.json[/]")
    ctx.harness.rebuild_agent()                    # next turn uses the new provider/model/ctx

def _compact(session, args, ctx):
    if not session.messages:
        ctx.renderer.info("Nothing to compact.")
        return
    result = ctx.harness.compact_now()
    if result.compacted:
        ctx.renderer.info(
            "Compacted: "
            + str(result.tokens_before)
            + " -> "
            + str(result.tokens_after)
            + " tokens ("
            + str(len(result.dropped_ids))
            + " messages replaced)"
        )
    elif result.error:
        ctx.renderer.info("Compaction failed: " + result.error)
    else:
        ctx.renderer.info("Nothing to compact (history too short).")


def _subagents(session, args, ctx):
    """List subagents from .momo/agents/ with the usage of each one's latest session."""
    runner = ctx.harness.subagents
    rows = runner.overview()
    ctx.renderer.info("")
    if not rows and not runner.problems:
        ctx.renderer.info("  No subagents. Add a file to .momo/agents/ to define one.")
    for row in rows:
        u = row["usage"]
        session_id = row["session_id"] or "none yet"
        ctx.renderer.info(f"  [{row['color']}]▸ {row['name']}[/]  [dim]{row['description'][:70]}[/]")
        ctx.renderer.info(f"    [dim]tools {', '.join(row['tools']) or '(none)'} · model {row['model_key']}[/]")
        ctx.renderer.info(
            f"    [dim]session {session_id} · {u['turns']} turns · "
            f"{u['model_calls']} model calls · {u['input_tokens']} in / {u['output_tokens']} out tokens[/]"
        )
    for file_name, problem in runner.problems:
        ctx.renderer.info(f"  [red]! {file_name} skipped: {problem}[/]")
    ctx.renderer.info("")


def register_builtin_commands(registry: CommandRegistry) -> None:
    registry.register(Command("help",    "List commands",                     {"handler": _help}))
    registry.register(Command("exit",    "Quit the REPL",                     {"handler": _exit}))
    registry.register(Command("clear",   "Clear conversation history",        {"handler": _clear}))
    registry.register(Command("btw",     "Side query (no context pollution)", {"handler": _btw}))
    registry.register(Command("compact", "Summarize old messages",            {"handler": _compact}))
    registry.register(Command("tools",   "List the current agent's tools",    {"handler": _tools}))
    registry.register(Command("status",  "Show agent config",                 {"handler": _status}))
    registry.register(Command("agent",   "Switch agent: /agent <name>",       {"handler": _agent}))
    registry.register(Command("session", "Show current session details",      {"handler": _session}))
    registry.register(Command("sessions","List recent sessions",              {"handler": _sessions}))
    registry.register(Command("resume",  "Resume: /resume [id] (default: latest)", {"handler": _resume}))
    registry.register(Command("new",     "Start a new session: /new [agent]", {"handler": _new}))
    registry.register(Command("title",   "Show or set title: /title [text]",  {"handler": _title}))
    registry.register(Command("save",    "Save the current session",          {"handler": _save}))
    registry.register(Command("config",  "Edit config.json interactively",    {"handler": _config}))
    registry.register(Command("subagents", "List subagents and their session usage", {"handler": _subagents}))
