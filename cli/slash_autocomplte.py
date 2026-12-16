"""Autocomplete for the input box: shows the slash commands when the line starts with /.

The list comes from cli/commands.py, so it never gets out of step with the real commands.
"""
from prompt_toolkit.completion import Completer, Completion

from cli.commands import command_list


class SlashCompleter(Completer):
    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text:
            return
        for name, description in command_list():
            if name.startswith(text.lower()):
                yield Completion(
                    name,
                    start_position=-len(text),
                    display=name,
                    display_meta=description,
                )