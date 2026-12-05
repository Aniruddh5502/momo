# renderer/base.py
from typing import Protocol
from cli.events import Event

class Renderer(Protocol):
    def render(self, event: Event) -> None: ...
    def close(self) -> None: ...