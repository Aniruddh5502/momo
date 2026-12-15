"""
This file handles the code to auto complete the input area slash command autocomplete
"""
from prompt_toolkit.completion import Completer, Completion



COMMANDS = [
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
]

class SlashCompleter(Completer):
    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text:
            return
        for cmd, desc in COMMANDS:
            if cmd.startswith(text.lower()):
                yield Completion(
                    cmd,
                    start_position=-len(text),
                    display=cmd,
                    display_meta=desc,
                )