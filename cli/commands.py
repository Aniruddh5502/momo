"""Slash commands. Type / in the input box to see them.

Every command is a plain function with two inputs:
  harness  - the object that owns the session and the agent
  args     - the text typed after the command name (may be empty)

The COMMANDS table at the bottom is the ONLY list of commands.
/help, the autocomplete menu and the dispatcher all read from it.

Text typed by the user or returned by the model is passed through escape()
before it is printed, so square brackets are shown as they are.
"""
from __future__ import annotations

import time
from pathlib import Path

from langchain_core.messages import HumanMessage
from rich.markup import escape

from cli.picker import Picker, PickerItem


# ------------------------------------------------------------------ helpers

def _one_line(text: str) -> str:
    """Collapse newlines and extra spaces so a value fits on one line."""
    return " ".join(str(text).split())


def _when(timestamp: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(timestamp))


def _need_tui(harness):
    """Menus only exist in the full-screen app. Returns the app, or None after a message."""
    if harness.app is None:
        harness.renderer.info("This needs the full-screen app.")
    return harness.app


# ------------------------------------------------------------------ simple commands

def _help(harness, args):
    info = harness.renderer.info
    info("")
    info("Commands:")
    for name, description in command_list():
        info(f"  {name:<10} {escape(description)}")
    info("")
    info("Keys: Enter = new line · Esc+Enter = send · Tab = complete · Esc = cancel · PgUp/PgDn = scroll")
    info("")


def _exit(harness, args):
    harness.request_exit()


def _clear(harness, args):
    harness.session.messages = []
    harness.renderer.info("Conversation cleared. The session itself is unchanged.")


def _btw(harness, args):
    """A side question: one model call with no tools, and it is not saved in the chat history."""
    info = harness.renderer.info
    if not args:
        info("Usage: /btw <question>")
        return
    info(escape(f"[btw] {args}"))
    llm = harness.agent.model_factory.build(tools=None)
    try:
        reply = llm.invoke([HumanMessage(content=args)])
    except Exception as exc:
        info(escape(f"btw failed: {type(exc).__name__}: {exc}"))
        return
    text = reply.content if isinstance(reply.content, str) else str(reply.content)
    info(escape(text))


def _tools(harness, args):
    info = harness.renderer.info
    info("")
    for tool in harness.agent.tools:
        lines = (tool.description or "").splitlines()
        first_line = lines[0] if lines else ""
        info(f"  {tool.name:<14} {escape(first_line)}")
    info("")


def _status(harness, args):
    agent = harness.agent
    cfg = harness.config_mngr.get_config().get(agent.agent, {})
    rows = [
        ("Agent", agent.agent),
        ("Provider", cfg.get("provider", "?")),
        ("Model", cfg.get("model", "?")),
        ("Context", cfg.get("num_ctx", "?")),
        ("Reasoning", cfg.get("reasoning", "?")),
        ("Effort", cfg.get("reasoning_effort", "?")),
        ("Messages", len(harness.session.messages)),
    ]
    harness.renderer.info("")
    for label, value in rows:
        harness.renderer.info(f"  {label:<12} {escape(str(value))}")
    harness.renderer.info("")


def _session(harness, args):
    session = harness.session
    rows = [
        ("Session ID", session.id),
        ("Agent Type", session.agent_type),
        ("Working DIR", session.project_root),
        ("Title", session.title or "(none)"),
        ("Messages", len(session.messages)),
        ("Created", _when(session.created_at)),
        ("Updated", _when(session.updated_at)),
    ]
    harness.renderer.info("")
    for label, value in rows:
        harness.renderer.info(f"  {label:<14} {escape(str(value))}")
    harness.renderer.info("")


def _save(harness, args):
    harness.save()
    harness.renderer.info(f"Saved session {harness.session.id}")


def _title(harness, args):
    info = harness.renderer.info
    if not args:
        info("Title: " + escape(harness.session.title or "(none)"))
        return
    harness.session.title = _one_line(args)
    info("Title set to: " + escape(harness.session.title))


def _compact(harness, args):
    if not harness.session.messages:
        harness.renderer.info("Nothing to compact.")
        return
    # On success harness.compact_now() already prints the "[context compacted]" line.
    result = harness.compact_now()
    if result.error:
        harness.renderer.info(escape("Compaction failed: " + result.error))
    elif not result.compacted:
        harness.renderer.info("Nothing to compact (history too short).")


# ------------------------------------------------------------------ commands that switch things

def _new(harness, args):
    harness.new_session(args or None)


def _agent(harness, args):
    names = harness.agent_names()
    if args:
        if args not in names:
            harness.renderer.info(escape(f"No agent named '{args}'. Choices: {', '.join(names)}"))
            return
        harness.switch_agent(args)
        return

    app = _need_tui(harness)
    if app is None:
        return

    def make_items():
        items = []
        for name in harness.agent_names():
            label = name
            if name == harness.session.agent_type:
                label += "   (current)"
            items.append(PickerItem(label, name))
        return items

    def on_choose(item):
        app.close_picker()
        harness.switch_agent(item.value)

    app.open_picker(Picker("Choose an agent", make_items, on_choose))


def _session_label(summary, current_id):
    title = _one_line(summary.title or "(untitled)")[:40]
    label = f"{summary.id}   {_when(summary.updated_at)}   {summary.message_count:>3} msg   {title}"
    if summary.id == current_id:
        label += "   (current)"
    return label


def _sessions(harness, args):
    rows = harness.store.list(Path(harness.session.project_root), limit=20)
    if not rows:
        harness.renderer.info("No sessions yet.")
        return
    harness.renderer.info("")
    for summary in rows:
        marker = "*" if summary.id == harness.session.id else " "
        title = _one_line(summary.title or "(untitled)")[:40]
        harness.renderer.info(
            escape(f"  {marker} {summary.id:<14} {_when(summary.updated_at):<17} {summary.message_count:>3} msg  {title}")
        )
    harness.renderer.info("")


def _resume(harness, args):
    store = harness.store
    project = Path(harness.session.project_root)

    if args:
        try:
            target = store.load(args)
        except (FileNotFoundError, ValueError) as exc:
            harness.renderer.info(escape(str(exc)))
            return
        harness.resume(target)
        return

    app = _need_tui(harness)
    if app is None:
        return
    if not store.list(project, limit=20):
        harness.renderer.info("No sessions to resume.")
        return

    def make_items():
        return [
            PickerItem(_session_label(s, harness.session.id), s.id)
            for s in store.list(project, limit=20)
        ]

    def on_choose(item):
        app.close_picker()
        try:
            target = store.load(item.value)
        except (FileNotFoundError, ValueError) as exc:
            harness.renderer.info(escape(str(exc)))
            return
        harness.resume(target)

    app.open_picker(Picker("Resume a session", make_items, on_choose))


# ------------------------------------------------------------------ /config: settings menus

def _config(harness, args):
    app = _need_tui(harness)
    if app is None:
        return
    sections = list(harness.config_mngr.get_config().keys())
    if args:
        if args not in sections:
            harness.renderer.info(escape(f"No settings section '{args}'. Choices: {', '.join(sections)}"))
            return
        _open_section(harness, app, args)
    else:
        _open_sections(harness, app)


def _section_label(section, values):
    if section == "harness":
        return "harness      app flags"
    return f"{section:<12} {values.get('provider', '?')} / {values.get('model', '?')}"


def _open_sections(harness, app):
    """Top level: one row per section of config.json."""

    def make_items():
        config = harness.config_mngr.get_config()
        return [PickerItem(_section_label(s, v), s) for s, v in config.items()]

    def on_choose(item):
        _open_section(harness, app, item.value)

    app.open_picker(Picker(
        "Settings: choose a section", make_items, on_choose,
        hint="↑/↓ move · Enter open · Esc close",
    ))


def _open_section(harness, app, section):
    """Second level: one row per setting in that section."""

    def make_items():
        values = harness.config_mngr.get_config()[section]
        return [PickerItem(f"{key:<24} {value}", key) for key, value in values.items()]

    def on_choose(item):
        key = item.value
        values = harness.config_mngr.get_config()[section]
        current = values[key]
        if isinstance(current, bool):
            # True/False settings flip straight away.
            _save_setting(harness, app, section, key, not current)
        else:
            # Anything else is typed into the input box.
            def on_submit(text):
                _set_from_text(harness, app, section, key, text)

            # The box starts empty; the current value is shown in the label. Empty = no change.
            app.ask_text(f"{section} → {key}   (now: {current})", "", on_submit)

    app.open_picker(Picker(
        f"Settings: {section}", make_items, on_choose,
        hint="↑/↓ move · Enter change · Esc back",
    ))


def _set_from_text(harness, app, section, key, text):
    if text == "":
        harness.renderer.info(f"{section}.{key} was not changed.")
        app.reload_picker()
        return
    values = harness.config_mngr.get_config()[section]
    old_value = values[key]
    if isinstance(old_value, int) and not isinstance(old_value, bool):
        try:
            new_value = int(text)
        except ValueError:
            harness.renderer.info(escape(f"'{text}' is not a whole number. {section}.{key} was not changed."))
            return
    else:
        new_value = text
    _save_setting(harness, app, section, key, new_value)


def _save_setting(harness, app, section, key, value):
    """Write one setting to config.json and apply it."""
    harness.config_mngr.get_config()[section][key] = value
    harness.config_mngr.update()
    harness.renderer.info(escape(f"Saved {section}.{key} = {value}"))

    if section == "harness":
        harness.renderer.reload_flags()
    elif section == harness.session.agent_type:
        # The running agent was built from the old values, so rebuild it.
        harness.rebuild_agent()
    app.reload_picker()


# ------------------------------------------------------------------ the command table

COMMANDS = {
    #  name       (description shown in /help and the menu,   function)
    "help":     ("List commands and keys",                      _help),
    "exit":     ("Quit momo",                                   _exit),
    "clear":    ("Clear the messages in this session",          _clear),
    "btw":      ("Side question, not saved to the chat: /btw <question>", _btw),
    "compact":  ("Summarize old messages to free up context",   _compact),
    "tools":    ("List the current agent's tools",              _tools),
    "status":   ("Show the current agent's model settings",     _status),
    "config":   ("Change settings: /config [section]",          _config),
    "agent":    ("Switch agent: /agent [name]",                 _agent),
    "session":  ("Show this session's details",                 _session),
    "sessions": ("List recent sessions",                        _sessions),
    "resume":   ("Resume a session: /resume [id]",              _resume),
    "new":      ("Start a new session: /new [agent]",           _new),
    "title":    ("Show or set the session title: /title [text]", _title),
    "save":     ("Save the current session",                    _save),
}


def command_list():
    """(name, description) pairs for /help and the autocomplete menu, sorted by name."""
    return [("/" + name, COMMANDS[name][0]) for name in sorted(COMMANDS)]


def run_command(harness, text):
    """Run a slash command. Returns False if the text is not a command at all."""
    if not text.startswith("/"):
        return False
    name, _, args = text[1:].partition(" ")
    name = name.strip()
    entry = COMMANDS.get(name)
    if entry is None:
        harness.renderer.info(escape(f"Unknown command: /{name}. Try /help."))
        return True
    entry[1](harness, args.strip())
    return True