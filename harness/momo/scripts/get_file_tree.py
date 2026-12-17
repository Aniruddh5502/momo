"""
Get folder structure of working directory, skipping unnecessary entries.
"""
import sys
from pathlib import Path

# Fix: Windows console default encoding (cp1252) can't render box-drawing chars.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

IGNORE_EXTENSIONS = {".pyc", ".pyo", ".log", ".wbjn",".wbdp",".xml",".DSP",".rst",".dat",".err",".out",".r001"}

IGNORE_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache", "dp0", "session_files", "user_files", ".project_cache", ".momo"}


def tree(path: Path, prefix: str = ""):
    entries = [
        e for e in path.iterdir()
        if e.name not in IGNORE_DIRS
        and e.suffix not in IGNORE_EXTENSIONS
    ]
    entries.sort(key=lambda p: (p.is_file(), p.name.lower()))

    for i, entry in enumerate(entries):
        is_last = (i == len(entries) - 1)
        print(prefix + ("└── " if is_last else "├── ") + entry.name)
        if entry.is_dir():
            tree(entry, prefix + ("    " if is_last else "│   "))


if __name__ == "__main__":
    tree(path=Path(__file__).parents[2])
