"""Menus for the full-screen app.

A Picker is a list the user moves through with the arrow keys:
  - make_items()   builds the list again, so it can be refreshed after a change
  - on_choose(item) runs when the user presses Enter on an item
  - on_cancel()    runs when the user presses Esc (optional)

A TextRequest is a question with a text answer. The answer is typed in the
input box at the bottom of the screen.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class PickerItem:
    label: str                 # what the user sees
    value: Any = None          # what the code gets when the item is chosen


class Picker:
    def __init__(
        self,
        title: str,
        make_items: Callable[[], list[PickerItem]],
        on_choose: Callable[[PickerItem], None],
        on_cancel: Callable[[], None] | None = None,
        hint: str = "↑/↓ move · Enter select · Esc back",
    ) -> None:
        self.title = title
        self.make_items = make_items
        self.on_choose = on_choose
        self.on_cancel = on_cancel
        self.hint = hint
        self.items: list[PickerItem] = list(make_items())
        self.index = 0

    def reload(self) -> None:
        """Rebuild the item list, keeping the cursor where it was if possible."""
        self.items = list(self.make_items())
        if self.index >= len(self.items):
            self.index = max(0, len(self.items) - 1)

    def move(self, step: int) -> None:
        """Move the cursor down (step=1) or up (step=-1), wrapping at the ends."""
        if self.items:
            self.index = (self.index + step) % len(self.items)

    def current(self) -> PickerItem | None:
        if not self.items:
            return None
        return self.items[self.index]


class TextRequest:
    def __init__(self, label: str, default: str, on_submit: Callable[[str], None]) -> None:
        self.label = label
        self.default = default
        self.on_submit = on_submit