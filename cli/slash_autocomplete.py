"""
This file handles the code to auto complete the input area slash command autocomplete
"""
from pathlib import Path
from prompt_toolkit.completion import Completer, Completion
import frontmatter


BASE_COMMANDS = [
    ("/agent",    "Switch agent: /agent <name>"),
    ("/btw",      "Side query (no context pollution)"),
    ("/clear",    "Clear conversation history"),
    ("/compact",  "Summarize old messages"),
    ("/config",   "Edit config.json interactively"),
    ("/exit",     "Quit the REPL"),
    ("/help",     "List commands"),
    ("/new",      "Start a new session: /new"),
    ("/resume",   "Resume: /resume (default: latest)"),
    ("/save",     "Save the current session"),
    ("/session",  "Show current session details"),
    ("/sessions", "List recent sessions"),
    ("/status",   "Show agent config"),
    ("/title",    "Show or set title: /title"),
    ("/tools",    "List the current agent's tools"),
    ("/subagents","List the subagents present"),
]

_commands_cache = None


def get_commands_list():
    """Return base commands + skill commands, built once and cached."""
    global _commands_cache
    if _commands_cache is not None:
        return _commands_cache

    commands = list(BASE_COMMANDS)

    project_root = Path.cwd()
    skills_dir = project_root / "momo" / "skills"

    if skills_dir.exists():
        for file in skills_dir.rglob("SKILL.md"):
            with open(file, "r", encoding="utf-8") as f:
                post = frontmatter.load(f)
            name = post.get("name")
            desc = post.get("description", "") or ""
            if name:
                commands.append((f"/skill-{name}", desc))

    _commands_cache = commands
    return commands


class SlashCompleter(Completer):
    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text:
            return

        for cmd, desc in get_commands_list():
            if cmd.startswith(text.lower()):
                yield Completion(
                    cmd,
                    start_position=-len(text),
                    display=cmd,
                    display_meta=desc,
                )

if __name__=="__main__":
    result = get_commands_list()