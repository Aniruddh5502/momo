"""State-only spinner for the TUI. No stdout writes; the layout redraws it."""
from __future__ import annotations

import threading


def format_tokens(n: int) -> str:
    return str(n) if n < 1000 else f"{n / 1000:.1f}k"


class TuiAnimation:
    def __init__(self, invalidate, message: str = "Thinking") -> None:
        self._invalidate = invalidate
        self.message = message
        self._tokens = 0
        self._active = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._frame_idx = 0
        self._lock = threading.Lock()
        self.frames = ["·", "✢", "✶", "✻", "✽", "✻", "✶", "✢", "·"]

    @property
    def active(self) -> bool:
        return self._active

    @property
    def text(self) -> str:
        if not self._active:
            return ""
        with self._lock:
            frame = self.frames[self._frame_idx % len(self.frames)]
            tokens = self._tokens
        suffix = f" ({format_tokens(tokens)} tokens)" if tokens > 0 else ""
        return f" {frame} {self.message}…{suffix}"

    def add_tokens(self, n: int = 1) -> None:
        with self._lock:
            self._tokens = max(0, self._tokens + n)
        self._invalidate()

    def reset(self) -> None:
        with self._lock:
            self._tokens = 0
        self._invalidate()

    def start(self) -> None:
        if self._active:
            return
        self._active = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.2)
            self._thread = None
        self._invalidate()

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                self._frame_idx += 1
            self._invalidate()
            self._stop.wait(0.1)