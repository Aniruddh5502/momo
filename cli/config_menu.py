"""Keyboard-driven /config menu.

Every row comes from config.json (layout documented in utils/config.py), so adding
or removing sections and settings there changes the menu without touching this file.

Keys
  Up / Down          move between settings          PageUp / PageDown   move 10
  Home / End         first / last setting
  Enter              toggle, next choice, or open the inline editor
  Left / Right       previous / next choice (Left/Right also flip a toggle)
  type               filter settings by name or description
  Backspace          delete a filter character
  Esc                clear the filter; with no filter, close the menu
  Ctrl+C / Ctrl+D    close the menu

While editing a value:  Enter saves · Esc cancels · Left/Right/Home/End move · Backspace/Delete edit
Every change is written to config.json at once, like Claude Code's /config.
"""
from __future__ import annotations

import json
import math
import shutil
from typing import TYPE_CHECKING, Any

from prompt_toolkit.application import Application
from prompt_toolkit.data_structures import Point
from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import FormattedTextControl, HSplit, Layout, Window

from utils.config import Setting

if TYPE_CHECKING:
    from utils.config import ConfigManager

# same palette as the rest of the CLI
BOOK_CLOTH = "#CC785C"
FOCUS      = "#61AAF2"
ERROR      = "#BF4D43"
OK         = "#28994A"
CLOUD      = "#BFBFBA"
DIM        = "#8C8C86"
RULE       = "#3A3A3A"
FIELD      = "bg:#3A3A3A #FFFFFF"
CURSOR     = "bg:#FFFFFF #000000"
SEL        = f"bg:{FOCUS} fg:#000000 bold"


def _join(lines: list[list[tuple[str, str]]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for i, line in enumerate(lines):
        if i:
            out.append(("", "\n"))
        out.extend(line)
    return out


def _one_line(text: str, limit: int) -> str:
    text = text.replace("\n", "⏎")
    limit = max(limit, 8)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ConfigMenu:
    def __init__(self, manager: "ConfigManager") -> None:
        self.manager = manager
        self.groups: list[tuple[str, list[Setting]]] = manager.settings()
        self.search = ""
        self.index = 0
        self.editing: Setting | None = None
        self.edit_text = ""
        self.edit_pos = 0
        self.status: tuple[str, str] = ("", "")
        self.changed = False
        self._width_cache = 100

    # ------------------------------------------------------------------ view model
    def rows(self) -> list[tuple[str, Any]]:
        """Group headers and settings, or a flat list of matches while searching."""
        q = self.search.strip().lower()
        rows: list[tuple[str, Any]] = []
        for group, settings in self.groups:
            if q:
                hits = [s for s in settings
                        if q in s.label.lower() or q in s.description.lower() or q in group.lower()]
                rows.extend(("setting", s) for s in hits)
            else:
                rows.append(("group", group))
                rows.extend(("setting", s) for s in settings)
        return rows

    def selectables(self) -> list[Setting]:
        return [item for kind, item in self.rows() if kind == "setting"]

    def current(self) -> Setting | None:
        sels = self.selectables()
        if not sels:
            return None
        self.index = max(0, min(self.index, len(sels) - 1))
        return sels[self.index]

    def move(self, step: int) -> None:
        n = len(self.selectables())
        if n:
            self.index = max(0, min(n - 1, self.index + step))

    @staticmethod
    def _fmt(value: Any) -> str:
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    # ------------------------------------------------------------------ changing values
    def _save(self, setting: Setting, new_value: Any) -> None:
        try:
            self.manager.set_value(setting.location, new_value)
        except Exception as exc:  # file missing, bad JSON, permissions...
            self.status = (f"could not save {setting.label}: {exc}", ERROR)
            return
        self.groups = self.manager.settings()
        self.changed = True
        self.status = (f"saved {setting.label} = {self._fmt(new_value)}", OK)

    def activate(self, s: Setting) -> None:
        """Enter: flip a toggle, take the next choice, or open the editor."""
        if s.kind in ("toggle", "choice"):
            self.step(s, 1)
        else:
            self.begin_edit(s)

    def step(self, s: Setting, direction: int) -> None:
        """Left/Right: previous or next choice; a toggle flips either way."""
        if s.kind == "toggle":
            self._save(s, not s.value)
        elif s.kind == "choice":
            opts = s.options or []
            try:
                i = opts.index(s.value)
            except ValueError:
                new = opts[0] if direction > 0 else opts[-1]
            else:
                new = opts[(i + direction) % len(opts)]
            self._save(s, new)
        else:
            self.status = ("Press Enter to edit this value", DIM)

    def begin_edit(self, s: Setting) -> None:
        if s.kind == "json":
            self.edit_text = json.dumps(s.value, ensure_ascii=False)
        else:
            self.edit_text = "" if s.value is None else str(s.value)
        self.edit_pos = len(self.edit_text)
        self.editing = s
        self.status = ("", "")

    @staticmethod
    def _parse(s: Setting, raw: str) -> Any:
        if s.kind == "number":
            text = raw.strip()
            try:
                return int(text)
            except ValueError:
                pass
            try:
                number = float(text)
            except ValueError:
                raise ValueError(f"'{text}' is not a number")
            if not math.isfinite(number):
                raise ValueError(f"'{text}' is not a finite number")
            return number
        if s.kind == "json":
            try:
                return json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"not valid JSON: {exc.msg}")
        return raw

    def finish_edit(self) -> None:
        s = self.editing
        if s is None:
            return
        try:
            new = self._parse(s, self.edit_text)
        except ValueError as exc:
            self.status = (str(exc), ERROR)   # stay in the editor so the value can be fixed
            return
        self.editing = None
        self._save(s, new)

    def cancel_edit(self) -> None:
        self.editing = None
        self.status = ("Edit cancelled", DIM)

    # ------------------------------------------------------------------ rendering
    def _width(self) -> int:
        self._width_cache = max(40, shutil.get_terminal_size((100, 30)).columns - 1)
        return self._width_cache

    def _header(self) -> list[list[tuple[str, str]]]:
        width = self._width()
        title = [("bold " + BOOK_CLOTH, "  Config"), (DIM, f"   {self.manager.config_file}")]
        if self.search:
            search = [(DIM, "  Filter  "), ("", self.search), (FOCUS, "▌")]
        else:
            search = [(DIM, "  type to filter settings")]
        return [title, search, [(RULE, "─" * width)]]

    def _footer(self) -> list[list[tuple[str, str]]]:
        width = self._width()
        s = self.current()
        if s is None:
            detail = [(DIM, "  No settings match the filter.")]
        else:
            text = f"  {s.label}  ·  {s.kind}"
            if s.kind == "choice":
                text += "  ·  one of: " + ", ".join(self._fmt(o) for o in (s.options or []))
            if s.description:
                text += f"  ·  {s.description}"
            detail = [(DIM, _one_line(text, width))]
        msg, style = self.status
        status = [(style, f"  {msg}")] if msg else [("", "")]
        if self.editing is not None:
            hints = "  Enter save   Esc cancel   ←→ Home End move cursor"
        else:
            hints = "  ↑↓ move   Enter edit/toggle   ←→ change   type to filter   Esc clear/close"
        return [[(RULE, "─" * width)], detail, status, [(DIM, hints)]]

    def _value_frags(self, s: Setting, selected: bool, room: int) -> list[tuple[str, str]]:
        def st(style: str) -> str:
            return SEL if selected else style

        v = s.value
        if s.kind == "toggle":
            return [(st(f"bold {OK}") if v else st(f"bold {ERROR}"), "true" if v else "false")]
        if s.kind == "choice":
            text = _one_line(self._fmt(v), room - 4)
            return [(st(f"fg:{FOCUS}"), f"◂ {text} ▸" if selected else text)]
        if s.kind == "number":
            return [(st(f"fg:{FOCUS}"), str(v))]
        if s.kind == "text":
            if v == "":
                return [(st(f"fg:{DIM}"), "(empty)")]
            return [(st(f"fg:{FOCUS}"), _one_line(v, room))]
        return [(st(f"fg:{CLOUD}"), _one_line(json.dumps(v, ensure_ascii=False), room))]

    def _setting_line(self, s: Setting, selected: bool, name: str, key_w: int, width: int):
        """One row. Returns (fragments, cursor column) — the column is used only while editing."""
        lead = 2 + key_w + 2
        frags: list[tuple[str, str]] = [
            (SEL if selected else "", "› " if selected else "  "),
            (SEL if selected else "bold", name.ljust(key_w)),
            (SEL if selected else "", "  "),
        ]
        cursor_x = 0
        if self.editing is not None and self.editing.label == s.label:
            before = self.edit_text[: self.edit_pos]
            under = self.edit_text[self.edit_pos: self.edit_pos + 1] or " "
            after = self.edit_text[self.edit_pos + 1:]
            frags += [(FIELD, before), (CURSOR, under), (FIELD, after)]
            cursor_x = lead + len(before)
            return frags, cursor_x

        frags += self._value_frags(s, selected, width - lead - 2)
        if selected:
            pad = width - sum(len(t) for _, t in frags)
            if pad > 0:
                frags.append((SEL, " " * pad))
        return frags, cursor_x

    def list_layout(self):
        """Returns (lines, cursor_line, cursor_column) for the settings list."""
        rows = self.rows()
        sels = [item for kind, item in rows if kind == "setting"]
        cur = self.current()
        width = self._width()
        searching = bool(self.search.strip())
        name_of = (lambda s: s.label) if searching else (lambda s: s.key)
        key_w = min(36, max((len(name_of(s)) for s in sels), default=10))

        lines: list[list[tuple[str, str]]] = []
        cur_line, cur_x = 0, 0
        if not sels:
            lines.append([(DIM, "  Nothing matches this filter. Esc clears it.")])
        for kind, item in rows:
            if kind == "group":
                if lines:
                    lines.append([("", "")])
                lines.append([("bold " + BOOK_CLOTH, f"  {item}")])
                continue
            selected = cur is not None and item.label == cur.label
            frags, cx = self._setting_line(item, selected, name_of(item), key_w, width)
            if selected:
                cur_line, cur_x = len(lines), cx
            lines.append(frags)
        return lines, cur_line, cur_x

    # ------------------------------------------------------------------ app
    def _build(self, input=None, output=None) -> Application:
        browse = Condition(lambda: self.editing is None)
        editing = Condition(lambda: self.editing is not None)

        def list_text():
            lines, _, _ = self.list_layout()
            return _join(lines)

        def list_cursor():
            _, y, x = self.list_layout()
            return Point(x=x, y=y)

        body_control = FormattedTextControl(text=list_text, get_cursor_position=list_cursor,
                                            focusable=True)
        body = Window(body_control, always_hide_cursor=browse)
        header = Window(FormattedTextControl(lambda: _join(self._header())), height=3)
        footer = Window(FormattedTextControl(lambda: _join(self._footer())), height=4)

        kb = KeyBindings()

        # --- browse mode
        @kb.add("up", filter=browse)
        def _(event):
            self.move(-1)

        @kb.add("down", filter=browse)
        def _(event):
            self.move(1)

        @kb.add("pageup", filter=browse)
        def _(event):
            self.move(-10)

        @kb.add("pagedown", filter=browse)
        def _(event):
            self.move(10)

        @kb.add("home", filter=browse)
        def _(event):
            self.index = 0

        @kb.add("end", filter=browse)
        def _(event):
            self.index = max(0, len(self.selectables()) - 1)

        @kb.add("enter", filter=browse)
        def _(event):
            s = self.current()
            if s is not None:
                self.activate(s)

        @kb.add("right", filter=browse)
        def _(event):
            s = self.current()
            if s is not None:
                self.step(s, 1)

        @kb.add("left", filter=browse)
        def _(event):
            s = self.current()
            if s is not None:
                self.step(s, -1)

        @kb.add("escape", filter=browse)
        def _(event):
            if self.search:
                self.search = ""
                self.index = 0
                self.status = ("", "")
            else:
                event.app.exit()

        @kb.add("backspace", filter=browse)
        def _(event):
            if self.search:
                self.search = self.search[:-1]
                self.index = 0

        @kb.add(Keys.Any, filter=browse)
        def _(event):
            ch = event.data
            if ch and ch.isprintable():
                self.search += ch
                self.index = 0

        # --- editing a value
        @kb.add("enter", filter=editing)
        def _(event):
            self.finish_edit()

        @kb.add("escape", filter=editing)
        def _(event):
            self.cancel_edit()

        @kb.add("left", filter=editing)
        def _(event):
            self.edit_pos = max(0, self.edit_pos - 1)

        @kb.add("right", filter=editing)
        def _(event):
            self.edit_pos = min(len(self.edit_text), self.edit_pos + 1)

        @kb.add("home", filter=editing)
        def _(event):
            self.edit_pos = 0

        @kb.add("end", filter=editing)
        def _(event):
            self.edit_pos = len(self.edit_text)

        @kb.add("backspace", filter=editing)
        def _(event):
            if self.edit_pos > 0:
                self.edit_text = self.edit_text[: self.edit_pos - 1] + self.edit_text[self.edit_pos:]
                self.edit_pos -= 1

        @kb.add("delete", filter=editing)
        def _(event):
            self.edit_text = self.edit_text[: self.edit_pos] + self.edit_text[self.edit_pos + 1:]

        @kb.add("c-u", filter=editing)
        def _(event):
            self.edit_text, self.edit_pos = "", 0

        @kb.add(Keys.Any, filter=editing)
        def _(event):
            ch = event.data
            if ch and ch.isprintable():
                self.edit_text = self.edit_text[: self.edit_pos] + ch + self.edit_text[self.edit_pos:]
                self.edit_pos += len(ch)

        # --- both modes
        @kb.add("c-c")
        @kb.add("c-d")
        def _(event):
            if self.editing is not None:
                self.cancel_edit()
            else:
                event.app.exit()

        layout = Layout(HSplit([header, body, footer]), focused_element=body)
        return Application(
            layout=layout,
            key_bindings=kb,
            full_screen=True,
            mouse_support=False,
            erase_when_done=True,
            input=input,
            output=output,
        )

    def run(self, input=None, output=None) -> bool:
        app = self._build(input=input, output=output)
        try:
            app.run()
        except (KeyboardInterrupt, EOFError):
            pass
        return self.changed


def run_config_menu(manager: "ConfigManager", *, input=None, output=None) -> bool:
    """Open the menu. Returns True if any value was saved to config.json."""
    return ConfigMenu(manager).run(input=input, output=output)