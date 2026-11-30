"""Settings: process-wide defaults. Everything agent-specific lives in AgentSpec."""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

_PACKAGE_ROOT = Path(__file__).resolve().parent.parent

num_ctx = int(os.environ.get("NUM_CTX",3000))
temp    =   float(os.environ.get("TEMPERATURE",0.7))

@dataclass
class Settings:
    project_root: Path = field(default_factory=Path.cwd)
    provider:str = os.environ.get("PROVIDER","ollama")
    url:str = ""
    base_url: str = "https://openrouter.ai/api/v1"
    openrouter_url: str = "https://openrouter.ai/api/v1"
    model: str = os.environ.get("MODEL_NAME","")
    num_ctx: int = num_ctx + 10000          # must be >= max_context_tokens + headroom
    max_context_tokens: int = num_ctx       # compaction threshold
    keep_recent_messages: int = 4
    max_iterations: int = 250
    temperature: float = temp
    prompt_sections: tuple[str, ...] = ("soul", "user", "tool")
    # Phase 1: one DB for all projects (sessions are keyed by project_root).
    # Phase 2 moves this to <project>/.momo/sessions.db.
    db_path: Path = field(default_factory=lambda: Path.home() / ".momo" / "sessions.db")
    prompts_dir: Path = _PACKAGE_ROOT / "prompts"