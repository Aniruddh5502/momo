"""config.json access: load, save, and the settings model the /config menu is built from.

The menu is parsed from config.json every time it opens, so adding or removing a
section or a setting in config.json needs no code change.

config.json layout
------------------
* Every top-level key that does not start with "_" is a section (one per agent,
  plus "harness", or any new block you add). Each key inside a section is a setting.
* A top-level key with a plain value (not an object) is shown under "general".
* Value type decides the editor:
    true / false  -> toggle (Enter flips it)
    number        -> inline number editor
    string        -> inline text editor
    list/object/null -> inline JSON editor
* Optional metadata, always keys starting with "_" (never shown as sections):
    "_options":      {"provider": ["openrouter", "unsloth"]}   -> Enter / arrows cycle the choices
    "_descriptions": {"num_ctx": "Context window in tokens"}  -> help line under the menu
  Lookups try "<section>.<key>" first, then the plain "<key>", so one entry can
  cover the same key in every agent, or a single agent can override it.
"""
from __future__ import annotations

import json, os, subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markdown import Markdown

console = Console()

config_file = Path(__file__).parents[1] / "config.json"
DEFAULT_SESSIONS_DIR = Path(__file__).parents[1] / ".sessions"

OPTIONS_KEY      = "_options"
DESCRIPTIONS_KEY = "_descriptions"
GENERAL_GROUP    = "general"


def clear():
    if os.name == "nt":  # Windows
        subprocess.run("cls", shell=True)
    else:  # Unix / Linux / macOS
        subprocess.run("clear", shell=True)


# ------------------------------------------------------------------ settings model

@dataclass
class Setting:
    group: str                      # section name shown as a header ("general" for top-level scalars)
    location: tuple                 # path inside the JSON: ("main", "provider") or ("debug",)
    value: Any
    options: list | None = None     # choices from "_options", if any
    description: str = ""           # help text from "_descriptions", if any

    @property
    def key(self) -> str:
        return str(self.location[-1])

    @property
    def label(self) -> str:
        return ".".join(str(p) for p in self.location)

    @property
    def kind(self) -> str:
        if self.options:
            return "choice"
        if isinstance(self.value, bool):
            return "toggle"
        if isinstance(self.value, (int, float)):
            return "number"
        if isinstance(self.value, str):
            return "text"
        return "json"


def _lookup(table: Any, group: str, key: str) -> Any:
    """'<group>.<key>' first, then plain '<key>'."""
    if not isinstance(table, dict):
        return None
    if group != GENERAL_GROUP and f"{group}.{key}" in table:
        return table[f"{group}.{key}"]
    return table.get(key)


def parse_settings(config: dict) -> list[tuple[str, list[Setting]]]:
    """Turn config.json into [(group, [Setting, ...]), ...] in file order."""
    options_table      = config.get(OPTIONS_KEY) or {}
    descriptions_table = config.get(DESCRIPTIONS_KEY) or {}

    groups: dict[str, list[Setting]] = {}

    def make(group: str, location: tuple, value: Any) -> Setting:
        key = str(location[-1])
        opts = _lookup(options_table, group, key)
        desc = _lookup(descriptions_table, group, key)
        return Setting(
            group=group,
            location=location,
            value=value,
            options=list(opts) if isinstance(opts, list) and opts else None,
            description=str(desc) if desc else "",
        )

    for name, value in config.items():
        if name.startswith("_"):
            continue
        if isinstance(value, dict):
            for key, val in value.items():
                if key.startswith("_"):
                    continue
                groups.setdefault(name, []).append(make(name, (name, key), val))
        else:
            groups.setdefault(GENERAL_GROUP, []).append(make(GENERAL_GROUP, (name,), value))

    return list(groups.items())


def dump_config(obj: Any, indent: int = 2, level: int = 0) -> str:
    """Like json.dumps(indent=2), except lists of plain values stay on one line,
    so an option list such as ["low", "medium", "high"] keeps its shape after a save."""
    pad, end_pad = " " * (indent * (level + 1)), " " * (indent * level)
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        items = [f"{pad}{json.dumps(str(k), ensure_ascii=False)}: {dump_config(v, indent, level + 1)}"
                 for k, v in obj.items()]
        return "{\n" + ",\n".join(items) + "\n" + end_pad + "}"
    if isinstance(obj, list):
        if not obj:
            return "[]"
        if all(not isinstance(x, (dict, list)) for x in obj):
            return "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in obj) + "]"
        items = [pad + dump_config(x, indent, level + 1) for x in obj]
        return "[\n" + ",\n".join(items) + "\n" + end_pad + "]"
    return json.dumps(obj, ensure_ascii=False)


# ------------------------------------------------------------------ manager

class ConfigManager():
    def __init__(self, config_file: Path = config_file, agent_type: str = "main"):
        self.config_file = Path(config_file)
        self.config = self._read()
        self.agent_type = agent_type

    def _read(self) -> dict:
        return json.loads(self.config_file.read_text(encoding="utf-8"))

    def get_config(self):
        return self.config

    def change(self, key: Any, value: Any):
        """In-memory only. Use set_value() to save."""
        self.config[key] = value

    def settings(self) -> list[tuple[str, list[Setting]]]:
        return parse_settings(self.config)

    def set_value(self, location: tuple, value: Any) -> None:
        """Re-read the file, set one value, and save it. Keeps everything else as it is."""
        data = self._read()
        node = data
        for part in location[:-1]:
            node = node[part]
        node[location[-1]] = value
        self._write(data)
        self.config = self._read()

    def update(self):
        """Write the in-memory config and reload it from disk."""
        self._write(self.config)
        self.config = self._read()

    def _write(self, data: dict) -> None:
        # keep the file's own line endings (CRLF stays CRLF), so saves don't churn the whole file
        newline = "\r\n" if b"\r\n" in self.config_file.read_bytes() else "\n"
        # write to a temp file, then swap it in, so a crash never leaves a half-written config.json
        tmp = self.config_file.with_name(self.config_file.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline=newline) as fh:
            fh.write(dump_config(data) + "\n")
        os.replace(tmp, self.config_file)

    def manage_config(self) -> bool:
        """Open the keyboard settings menu. Returns True if anything was saved."""
        from cli.config_menu import run_config_menu
        return run_config_menu(self)


if __name__ == "__main__":
    ConfigManager().manage_config()