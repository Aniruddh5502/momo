"""Context passed to tool factories at build time."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class ToolContext:
    project_root: Path
    confirm: Callable[[str], bool] | None = None