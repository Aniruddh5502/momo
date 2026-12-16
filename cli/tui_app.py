"""Full-screen app. From top to bottom:

  1. the transcript (everything printed so far, scrollable)
  2. the spinner line (while the agent is working)
  3. a menu panel (only when a menu or a question is open)
  4. the input box

Keys:
  Enter          new line in the input box; picks a menu item when a menu is open
  Esc + Enter    send the message (press Esc, then Enter)
  Esc            close the menu / cancel the question
  Up / Down      move through a menu, or through slash-command suggestions
  Tab            accept the highlighted slash command
  Ctrl+C         cancel, or clear the input, or quit when both are empty
  PgUp / PgDn    scroll the transcript
"""
from __future__ import annotations

import io
import re
import shutil
import threading
from pathlib import Path

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import ANSI, FormattedText
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import (
    ConditionalContainer,
    Float,
    FloatContainer,
    HSplit,
    Layout,
    Window,
)
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.layout.processors import AfterInput, ConditionalProcessor
from prompt_toolkit.mouse_events import MouseEvent, MouseEventType
from prompt_toolkit.styles import Style
from prompt_toolkit.layout.dimension import Dimension
from rich.console import Console
from rich.markup import escape

from cli.events import Event, EventType
from cli.picker import Picker, PickerItem, TextRequest
from cli.slash_autocomplte import SlashCompleter
from cli.start_page import draw_startpage
from cli.tui_animation import TuiAnimation
from harness.harness import Harness
from store.session import SessionStore

# Escape sequences the transcript may contain. Keep colour codes (ending in 'm'), drop the rest.
_CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_STRAY = re.compile(r"\x1b[^\[]")

PICKER_ROWS = 10        # how many menu items fit on screen at once


def _sanitize_for_ptk(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "")
    text = _OSC.sub("", text)
    text = _CSI.sub(lambda m: m.group(0) if m.group(0).endswith("m") else "", text)
    text = _STRAY.sub("", text)
    return text


class TranscriptWriter(io.TextIOBase):
    """A file-like object. Rich prints into it, and it adds the text to the transcript."""

    encoding = "utf-8"

    def __init__(self, tui: "TuiApp") -> None:
        self.tui = tui

    def write(self, s: str) -> int:
        if s:
            self.tui.append_transcript(s)
        return len(s)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return True


class ScrollableTranscriptControl(FormattedTextControl):
    """The transcript. The mouse wheel scrolls it."""

    def __init__(self, tui, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tui = tui

    def mouse_handler(self, mouse_event: MouseEvent):
        if mouse_event.event_type == MouseEventType.SCROLL_UP:
            self._tui._scroll_up()
            return None
        if mouse_event.event_type == MouseEventType.SCROLL_DOWN:
            self._tui._scroll_down()
            return None
        return NotImplemented


class TuiApp:
    def __init__(self, session, store: SessionStore) -> None:
        self.store = store

        # ---- transcript state ------------------------------------------------
        self._transcript = ""
        self._transcript_lock = threading.Lock()
        self._scroll_offset = 0
        self._follow_tail = True
        self.writer = TranscriptWriter(self)
        self.console = self._make_console(shutil.get_terminal_size().columns)

        # ---- menus and questions --------------------------------------------
        self.picker_stack: list[Picker] = []        # the top one is the one on screen
        self.text_request: TextRequest | None = None

        # ---- spinner ----------------------------------------------------------
        self.animation = TuiAnimation(invalidate=self._invalidate, message="Thinking")

        # ---- harness (the part that runs commands and agent turns) ------------
        self.harness = Harness(session, store=store, animation=self.animation)
        self.harness.renderer.console = self.console
        self.harness.app = self

        self._busy = False

        # ---- input box ---------------------------------------------------------
        # While a menu is open, the text the user had typed is set aside and the box
        # is emptied. It is put back when the menu closes.
        self._draft = ""
        self.input_buffer = Buffer(
            multiline=True,
            completer=SlashCompleter(),
            complete_while_typing=True,
            history=FileHistory(str(Path.home() / ".momo_history")),
            accept_handler=self._accept_input,
            on_text_changed=self._on_input_changed,
        )

        kb = self._build_key_bindings()
        layout = self._build_layout()

        style = Style.from_dict({
            "output": "bg:#1a1a1a #f8f8f2",
            "spinner": "bg:#1a1a1a #f17746",
            "input": "bg:#1a1a1a #f8f8f2",
            "separator": "bg:#1a1a1a #CC785C",
            "placeholder": "bg:#1a1a1a #888888",
            "picker": "bg:#262626 #f8f8f2",
            "picker.title": "bg:#262626 bold #CC785C",
            "picker.item": "bg:#262626 #f8f8f2",
            "picker.selected": "bg:#262626 bold #61AAF2",
            "picker.hint": "bg:#262626 italic #888888",
        })

        self._app = Application(
            layout=layout,
            key_bindings=kb,
            style=style,
            full_screen=True,
            mouse_support=True,
            refresh_interval=0.1,
        )

    def _on_input_changed(self, buf: Buffer) -> None:
        """Typing does nothing while a menu is open, so clear whatever was typed."""
        if self._menu_open() and self.text_request is None and buf.text:
            buf.reset()

    @property
    def session(self):
        """Always the harness's session, so /new and /resume are seen everywhere."""
        return self.harness.session

    # ------------------------------------------------------------------ layout
    def _build_key_bindings(self) -> KeyBindings:
        kb = KeyBindings()
        menu_open = Condition(self._menu_open)

        @kb.add("enter")
        def _enter(event):
            if self.text_request is not None:
                self._submit_text()
            elif self._menu_open():
                self._choose_current()
            else:
                event.current_buffer.insert_text("\n")

        @kb.add("escape", "enter")
        def _send(event):
            if self.text_request is not None:
                self._submit_text()
            elif self._menu_open():
                return                              # nothing to send while a menu is open
            else:
                event.current_buffer.validate_and_handle()

        @kb.add("escape")
        def _escape(event):
            self._cancel()

        @kb.add("up", filter=menu_open)
        def _menu_up(event):
            self.picker_stack[-1].move(-1)
            self._invalidate()

        @kb.add("down", filter=menu_open)
        def _menu_down(event):
            self.picker_stack[-1].move(1)
            self._invalidate()

        @kb.add("/")
        def _slash(event):
            if self._menu_open():
                return
            buf = event.current_buffer
            buf.insert_text("/")
            buf.start_completion(select_first=False)

        @kb.add("c-c")
        def _interrupt(event):
            if self.text_request is not None or self._menu_open():
                self._cancel()
            elif self.input_buffer.text:
                self.input_buffer.reset()
            else:
                event.app.exit()

        @kb.add("pageup", eager=True)
        def _pageup(event):
            self._scroll_up()

        @kb.add("pagedown", eager=True)
        def _pagedown(event):
            self._scroll_down()

        @kb.add(Keys.ScrollUp, eager=True)
        def _wheel_up(event):
            self._scroll_up()

        @kb.add(Keys.ScrollDown, eager=True)
        def _wheel_down(event):
            self._scroll_down()

        return kb
    
    def _input_height(self):
        buf = self.input_buffer
        text = buf.text
        info = self._output_window.render_info
        width = max(1, info.window_width if info else shutil.get_terminal_size().columns)
        # account for the 1-col cursor and the placeholder/AfterInput not taking space
        usable = max(1, width - 1)

        lines = text.split("\n")
        total = 0
        for line in lines:
            total += max(1, -(-len(line) // usable))   # ceil division
        # the trailing newline case: cursor on the last line
        return Dimension.exact(max(1, min(total, 8)))   # cap at 8 rows

    def _build_layout(self) -> Layout:
        output_window = Window(
            content=ScrollableTranscriptControl(self, text=self._render_transcript, show_cursor=False),
            wrap_lines=False,                    # Rich already wrapped the lines at the window width
            always_hide_cursor=True,
            style="class:output",
        )
        self._output_window = output_window

        spinner_window = Window(
            content=FormattedTextControl(self._render_spinner),
            height=1,
            style="class:spinner",
        )

        picker_window = Window(
            content=FormattedTextControl(self._render_picker),
            height=lambda: Dimension.exact(max(1, len(self._picker_rows()))),
            style="class:picker",
            wrap_lines=False,
        )

        input_is_empty = Condition(lambda: self.input_buffer.text == "")
        input_window = Window(
            content=BufferControl(
                buffer=self.input_buffer,
                focusable=True,
                input_processors=[
                    ConditionalProcessor(
                        AfterInput(" Type a message... or /help", style="class:placeholder"),
                        filter=input_is_empty,
                    ),
                ],
            ),
            height=self._input_height,
            wrap_lines=True,
            style="class:input",
        )

        root = HSplit([
            output_window,
            spinner_window,
            ConditionalContainer(picker_window, filter=Condition(self._menu_or_question_open)),
            Window(height=1, char="─", style="class:separator"),
            input_window,
            Window(height=1, char="─", style="class:separator"),
        ])

        return Layout(
            FloatContainer(
                content=root,
                floats=[
                    Float(
                        xcursor=True,
                        ycursor=True,
                        content=CompletionsMenu(max_height=10, scroll_offset=1),
                    ),
                ],
            ),
            focused_element=input_window,
        )

    # ------------------------------------------------------------------ transcript
    def append_transcript(self, text: str) -> None:
        with self._transcript_lock:
            self._transcript += text
        if self._follow_tail:
            self._scroll_offset = self._max_scroll()
        self._invalidate()

    def _total_lines(self) -> int:
        with self._transcript_lock:
            return self._transcript.count("\n") + 1

    def _visible_height(self) -> int:
        info = self._output_window.render_info
        if info is not None:
            return max(1, info.window_height)
        return max(1, shutil.get_terminal_size().lines - 7)

    def _max_scroll(self) -> int:
        return max(0, self._total_lines() - self._visible_height())

    def _render_transcript(self):
        with self._transcript_lock:
            text = self._transcript
        if not text:
            return ""
        lines = _sanitize_for_ptk(text).split("\n")
        if self._scroll_offset > 0:
            lines = lines[self._scroll_offset:]
        return ANSI("\n".join(lines))

    def _render_spinner(self):
        if not self.animation.active:
            return ""
        return [("class:spinner", self.animation.text)]

    def _scroll_up(self) -> None:
        self._follow_tail = False
        self._scroll_offset = max(0, self._scroll_offset - 1)
        self._invalidate()

    def _scroll_down(self) -> None:
        max_scroll = self._max_scroll()
        self._scroll_offset = min(max_scroll, self._scroll_offset + 1)
        if self._scroll_offset >= max_scroll:
            self._follow_tail = True
        self._invalidate()

    def _make_console(self, width: int) -> Console:
        return Console(
            file=self.writer,
            force_terminal=True,
            color_system="auto",
            width=width,
            legacy_windows=False,
            soft_wrap=False,
            highlight=False,
        )

    def _sync_console_width(self) -> None:
        window = getattr(self, "_output_window", None)
        if window is None or window.render_info is None:
            return
        width = window.render_info.window_width
        if width and width != self.console.width:
            self.console = self._make_console(width)
            self.harness.renderer.console = self.console

    def _invalidate(self) -> None:
        self._sync_console_width()
        app = self._app
        if app is not None:
            try:
                app.invalidate()
            except Exception:
                pass

    # ------------------------------------------------------------------ menus and questions
    def _menu_open(self) -> bool:
        return bool(self.picker_stack)

    def _menu_or_question_open(self) -> bool:
        return bool(self.picker_stack) or self.text_request is not None

    def _picker_rows(self):
        """The lines of the menu panel, as lists of (style, text) pieces."""
        if self.text_request is not None:
            return [
                [("class:picker.title", self.text_request.label)],
                [("class:picker.hint", "Type the new value in the box below. Enter saves · Esc cancels.")],
            ]
        if not self.picker_stack:
            return []

        picker = self.picker_stack[-1]
        rows = [[("class:picker.title", picker.title)]]
        if not picker.items:
            rows.append([("class:picker.hint", "  (nothing to show)")])

        # Show a window of PICKER_ROWS items that keeps the cursor in view.
        start = max(0, min(picker.index - PICKER_ROWS // 2, len(picker.items) - PICKER_ROWS))
        for i in range(start, min(len(picker.items), start + PICKER_ROWS)):
            item = picker.items[i]
            if i == picker.index:
                rows.append([("class:picker.selected", "❯ " + item.label.replace("\n", " "))])
            else:
                rows.append([("class:picker.item", "  " + item.label.replace("\n", " "))])
        rows.append([("class:picker.hint", picker.hint)])
        return rows

    def _render_picker(self):
        pieces = []
        for row in self._picker_rows():
            pieces.extend(row)
            pieces.append(("", "\n"))
        return FormattedText(pieces[:-1])

    def open_picker(self, picker: Picker) -> None:
        """Show a menu on top of any menu that is already open. Safe to call from the agent thread."""
        if not self.picker_stack and self.text_request is None:
            self._draft = self.input_buffer.text
            self.input_buffer.reset()
        self.picker_stack.append(picker)
        self._invalidate()

    def close_picker(self, cancelled: bool = False) -> None:
        """Close the top menu. If cancelled, its on_cancel runs (used by Bash approval)."""
        if not self.picker_stack:
            return
        picker = self.picker_stack.pop()
        if cancelled and picker.on_cancel is not None:
            picker.on_cancel()
        if not self.picker_stack and self.text_request is None:
            self._restore_draft()
        self._invalidate()

    def _restore_draft(self) -> None:
        draft = self._draft
        self._draft = ""
        self.input_buffer.set_document(Document(draft, len(draft)))

    def reload_picker(self) -> None:
        """Rebuild the top menu's items, e.g. after a setting changed."""
        if self.picker_stack:
            self.picker_stack[-1].reload()
        self._invalidate()

    def ask_choice(self, title: str, options: list[str]) -> int:
        """Show a menu and wait for the answer. Returns the index chosen, or -1 if cancelled.

        Called from the agent thread (for the Bash approval). It blocks until the
        user picks an option on the UI thread.
        """
        done = threading.Event()
        answer = {"index": -1}

        def make_items():
            return [PickerItem(text, i) for i, text in enumerate(options)]

        def on_choose(item):
            answer["index"] = item.value
            self.close_picker()
            done.set()

        def on_cancel():
            answer["index"] = -1
            done.set()

        self.open_picker(Picker(title, make_items, on_choose, on_cancel, hint="↑/↓ move · Enter choose · Esc decline"))
        done.wait()
        return answer["index"]

    def ask_text(self, label: str, default: str, on_submit) -> None:
        """Ask for a line of text. The user types it in the input box and presses Enter."""
        self.text_request = TextRequest(label, default, on_submit)
        self.input_buffer.set_document(Document(default, len(default)), bypass_readonly=True)
        self._invalidate()

    def _choose_current(self) -> None:
        picker = self.picker_stack[-1]
        item = picker.current()
        if item is not None:
            picker.on_choose(item)
        self._invalidate()

    def _submit_text(self) -> None:
        request = self.text_request
        text = self.input_buffer.text.strip()
        self.text_request = None
        self.input_buffer.reset()
        if request is not None:
            request.on_submit(text)
        self._invalidate()

    def _cancel(self) -> None:
        if self.text_request is not None:
            self.text_request = None
            self.input_buffer.reset()
            if not self.picker_stack:
                self._restore_draft()
        elif self.picker_stack:
            self.close_picker(cancelled=True)
        self._invalidate()

    # ------------------------------------------------------------------ sending messages
    def _accept_input(self, buf: Buffer) -> bool:
        if self._busy:
            return True                       # keep the text; the user can send it again later
        text = buf.text.strip()
        if not text:
            return True
        self._busy = True

        # Echo the message the same way a resumed session shows it.
        self.harness.renderer.render(
            Event(
                type=EventType.USER_MESSAGE,
                payload={"text": text},
                agent=self.session.agent_type,
                node="user",
            ),
            live=False,
        )
        buf.reset()                           # clear the box before the worker can open a menu
        threading.Thread(target=self._run_agent, args=(text,), daemon=True).start()
        return False

    def _run_agent(self, text: str) -> None:
        try:
            self.harness.handle(text)
        except Exception as exc:
            # Show any crash in the transcript instead of losing it.
            self.harness.renderer.info(escape(f"! {type(exc).__name__}: {exc}"))
        finally:
            self._busy = False
            self._invalidate()
            if self.harness.should_exit:
                self._request_exit()

    def _request_exit(self) -> None:
        app = self._app
        if app is None:
            return
        try:
            app.loop.call_soon_threadsafe(app.exit)
        except Exception:
            app.exit()

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        draw_startpage(session=self.session, console=self.console)
        self.harness._summarize()
        self._app.run()