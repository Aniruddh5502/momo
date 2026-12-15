"""Full-screen TUI shell: transcript on top, spinner above input, input pinned at bottom."""
from __future__ import annotations

import re
import io
import shutil
import threading
from contextlib import redirect_stdout
from pathlib import Path

from prompt_toolkit.filters import Condition
from prompt_toolkit.layout.processors import AfterInput, ConditionalProcessor
from rich.console import Console
from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import (
    Float,
    FloatContainer,
    HSplit,
    Layout,
    Window,
)
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.styles import Style
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import MouseEvent, MouseEventType

from cli.slash_autocomplte import SlashCompleter
from cli.start_page import draw_startpage
from cli.tui_animation import TuiAnimation
from harness.harness import Harness
from store.session import SessionStore

# CSI = ESC [ params intermediates final ; we keep only SGR (final == 'm')
_CSI     = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC     = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_STRAY   = re.compile(r"\x1b[^\[]")

def _sanitize_for_ptk(text: str) -> str:
    """Keep only SGR colour codes; drop everything prompt_toolkit can't parse."""
    text = text.replace("\r\n", "\n").replace("\r", "")
    text = _OSC.sub("", text)
    text = _CSI.sub(lambda m: m.group(0) if m.group(0).endswith("m") else "", text)
    text = _STRAY.sub("", text)
    return text


class TranscriptWriter(io.TextIOBase):
    """File-like object that appends Rich output to the TUI transcript."""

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
        self.session = session
        self.store = store

        # ---- transcript --------------------------------------------------
        self._transcript = ""
        self._transcript_lock = threading.Lock()
        self._scroll_offset = 0
        self._follow_tail = True
        self.writer = TranscriptWriter(self)

        self.console = self._make_console(shutil.get_terminal_size().columns)

        # ---- spinner -----------------------------------------------------
        self.animation = TuiAnimation(
            invalidate=self._invalidate,
            message="Thinking",
        )

        # ---- harness -----------------------------------------------------
        self.harness = Harness(
            session,
            store=store,
            animation=self.animation,
        )
        self.harness.renderer.console = self.console
        self.harness.app = self

        # ---- input buffer ------------------------------------------------
        self.input_buffer = Buffer(
            multiline=True,
            completer=SlashCompleter(),
            complete_while_typing=True,
            history=FileHistory(str(Path.home() / ".momo_history")),
            accept_handler=self._accept_input,
        )

        # ---- key bindings ------------------------------------------------
        kb = KeyBindings()

        @kb.add("escape", "enter")
        def _submit(event):
            event.current_buffer.validate_and_handle()

        @kb.add("enter")
        def _newline(event):
            event.current_buffer.insert_text("\n")

        @kb.add("/")
        def _slash(event):
            buf = event.current_buffer
            buf.insert_text("/")
            buf.start_completion(select_first=False)

        @kb.add("c-c")
        def _interrupt(event):
            if self.input_buffer.text:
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

        # ---- layout ------------------------------------------------------
        self._output_window = Window(
            content=ScrollableTranscriptControl(
                self,
                text=self._render_transcript,
                show_cursor=False,
            ),
            wrap_lines=False,                    # ← Rich already wrapped at window_width
            always_hide_cursor=True,
            style="class:output",
        )

        spinner_window = Window(
            content=FormattedTextControl(self._render_spinner),
            height=1,
            style="class:spinner",
        )

        _input_is_empty = Condition(lambda: self.input_buffer.text == "")
        input_window = Window(
            content=BufferControl(
                buffer=self.input_buffer, 
                focusable=True,
                input_processors=[
                    ConditionalProcessor(
                        AfterInput("Type a message... or /help", style="class:placeholder"),
                        filter=_input_is_empty,
                        ),
                    ],
                ),
            height=1,
            wrap_lines=True,
            style="class:input",
        )

        root = HSplit([
            self._output_window,
            spinner_window,
            Window(height=1, char="─", style="class:separator"),
            input_window,
            Window(height=1, char="─", style="class:separator"),
        ])

        layout = Layout(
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

        style = Style.from_dict({
            "output": "bg:#1a1a1a #f8f8f2",
            "spinner": "bg:#1a1a1a #f17746",
            "input": "bg:#1a1a1a #f8f8f2",
            "separator": "bg:#1a1a1a #CC785C",
            "placeholder": "bg:#1a1a1a #888888"
        })

        self._app: Application | None = None
        self._busy = False

        self._app = Application(
            layout=layout,
            key_bindings=kb,
            style=style,
            full_screen=True,
            mouse_support=True,
            refresh_interval=0.1,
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
        ri = self._output_window.render_info
        if ri is not None:
            return max(1, ri.window_height)
        return max(1, shutil.get_terminal_size().lines - 7)

    def _max_scroll(self) -> int:
        return max(0, self._total_lines() - self._visible_height())

    def _render_transcript(self):
        with self._transcript_lock:
            text = self._transcript
        if not text:
            return ""
        text = _sanitize_for_ptk(text)          # ← module-level, no self.
        lines = text.split("\n")
        if self._scroll_offset > 0:
            lines = lines[self._scroll_offset:]
        return ANSI("\n".join(lines))

    def _render_spinner(self):
        if not self.animation.active:
            return ""
        return [("class:spinner", self.animation.text)]

    # ------------------------------------------------------------------ scrolling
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

    def _output_mouse_handler(self, mouse_event: MouseEvent):
        if mouse_event.event_type == MouseEventType.SCROLL_UP:
            self._scroll_up()
            return None
        if mouse_event.event_type == MouseEventType.SCROLL_DOWN:
            self._scroll_down()
            return None
        return NotImplemented
    
    def _invalidate(self) -> None:
        self._sync_console_width()
        app = self._app
        if app is not None:
            try:
                app.invalidate()
            except Exception:
                pass
    
    def _make_console(self, width: int) -> Console:
        return Console(
            file=self.writer,
            force_terminal=True,
            color_system="auto",
            width=width,
            legacy_windows=False,      # no Win32 escapes / no \r\n on Windows
            soft_wrap=False,           # normal hard wrap at `width`
            highlight=False,
        )

    def _sync_console_width(self) -> None:
        win = getattr(self, "_output_window", None)
        if win is None:
            return
        ri = win.render_info
        if ri is None:
            return
        width = ri.window_width
        if width and width != self.console.width:
            self.console = self._make_console(width)
            self.harness.renderer.console = self.console

    # ------------------------------------------------------------------ input
    def _accept_input(self, buf: Buffer) -> bool:
        if self._busy:
            return False
        text = buf.text.strip()
        if not text:
            return True
        self._busy = True

        # Route the user's live message through the renderer so it looks exactly
        # like a replayed one (/resume).  live=False -> renderer prints the echo.
        from cli.events import Event, EventType
        self.harness.renderer.render(
            Event(
                type=EventType.USER_MESSAGE,
                payload={"text": text},
                agent=self.session.agent_type,
                node="user",
            ),
            live=False,
        )

        threading.Thread(
            target=self._run_agent,
            args=(text,),
            daemon=True,
        ).start()
        return False

    def _run_agent(self, text: str) -> None:
        try:
            self.harness.handle(text)
        finally:
            self._busy = False
            self._invalidate()
            if self.harness.should_exit:
                self._request_exit()

    def _request_exit(self) -> None:
        app = self._app
        if app is None:
            return

        def _do():
            try:
                app.exit()
            except Exception:
                pass

        try:
            loop = app.loop
        except AttributeError:
            loop = None

        if loop is not None and getattr(app, "is_running", False):
            try:
                loop.call_soon_threadsafe(_do)
                return
            except Exception:
                pass
        _do()

    # ------------------------------------------------------------------ suspend
    def suspend(self):
        """Context manager: leave alternate screen so input()/print() work normally."""
        return self._app.suspend()

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        with redirect_stdout(self.writer):
            draw_startpage(session=self.session)
        self.harness._summarize()
        self._app.run()