"""Subagents: definitions from .momo/agents/<name>.md, and a runner that keeps their sessions.

A subagent is one Markdown file:

    ---
    name: data-analyst
    description: "Invoke this agent for analyzing CSV data"
    tool_categories: ["system", "harness"]
    color: "dim #ec4b4be7"
    ---
    <system prompt>

Tool categories:
    system   -> Bash, Read, Write, Edit
    web      -> Search, Fetch
    harness  -> Subagent (the subagent may call other subagents, up to subagent_max_depth)
An explicit `tools: [...]` list works too.

Colors: "#RRGGBBAA" is accepted (the alpha byte is dropped), because that is how the
agent files are written. The renderer prints everything a subagent emits in that color.

Sessions: each subagent keeps its own message history in .sessions/subagents/, separate
from the main agent's sessions, so /sessions and /resume never pick one up. A call
continues the newest session of that subagent in this project unless new_session is true.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import frontmatter
from langchain_core.messages import AIMessage
from rich.style import Style

from cli.events import Event, EventType
from harness.agent import Agent
from model.model import ModelFactory
from store.session import Session, SessionStore
from tools.context import ToolContext
from tools.subagent_tool import TOOL_NAME, SubagentError, make_subagent_tool
from tools.tools import get_system_tools
from utils.config import DEFAULT_SESSIONS_DIR, ConfigManager

AGENTS_DIR = Path(".momo") / "agents"
SUBAGENT_SESSIONS_DIR = DEFAULT_SESSIONS_DIR / "subagents"
DEFAULT_MAX_DEPTH = 2
RESERVED_NAMES = {"main"}

CATEGORY_TOOLS: dict[str, list[str]] = {
    "system":  ["Bash", "Read", "Write", "Edit"],
    "web":     ["Search", "Fetch"],
    "harness": [TOOL_NAME],
}

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_HEX_WITH_ALPHA = re.compile(r"#([0-9a-fA-F]{6})[0-9a-fA-F]{2}\b")

CONTRACT = """

# Subagent contract
You are the subagent "{name}". The main Momo agent called you through the Subagent tool and reads only your final message, so make that message complete and self-contained.
Earlier turns of this session are your memory. When the caller continues earlier work, build on them.
"""

EMPTY_USAGE = {
    "turns": 0,
    "model_calls": 0,
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "last_context_tokens": 0,
}


# ---------------------------------------------------------------------- definitions

def normalize_color(raw: str) -> str:
    """Return a color Rich accepts. Drops the alpha byte from #RRGGBBAA; raises ValueError if still invalid."""
    text = _HEX_WITH_ALPHA.sub(lambda m: "#" + m.group(1), str(raw).strip())
    try:
        Style.parse(text)
    except Exception as exc:
        raise ValueError(f"color {raw!r} is not a valid color ({exc})") from None
    return text


def resolve_config_key(name: str, config: dict) -> str:
    """Which config.json section gives this subagent its model.

    "data-analyst" -> "data-analyst" if present, else "data_analyst", else "main".
    """
    for key in (name, name.replace("-", "_")):
        section = config.get(key)
        if isinstance(section, dict) and "model" in section:
            return key
    return "main"


@dataclass(frozen=True)
class SubagentSpec:
    name: str
    description: str
    color: str                    # Rich style string, already normalized
    tool_names: tuple[str, ...]
    categories: tuple[str, ...]
    system_prompt: str
    config_key: str              # config.json section that gives the model
    path: Path


def _known_tool_names() -> set[str]:
    available = {t.name for t in get_system_tools(ToolContext(project_root=Path.cwd()))}
    return available | {TOOL_NAME}


def _parse_spec(path: Path, config: dict, known: set[str]) -> SubagentSpec:
    with open(path, "r", encoding="utf-8") as fh:
        post = frontmatter.load(fh)

    name = str(post.get("name") or path.stem).strip()
    if not NAME_RE.fullmatch(name):
        raise ValueError(f"name {name!r} may only use letters, digits, '-' and '_'")
    if name in RESERVED_NAMES:
        raise ValueError(f"'{name}' is reserved for the main agent")

    description = " ".join(str(post.get("description") or "").split())
    if not description:
        raise ValueError("needs a 'description': the main agent reads it to decide when to call this subagent")

    if not post.get("color"):
        raise ValueError("needs a 'color' (for example \"dim #ec4b4b\")")
    color = normalize_color(post.get("color"))

    categories = post.get("tool_categories") or []
    explicit = post.get("tools") or []
    if not isinstance(categories, list) or not isinstance(explicit, list):
        raise ValueError("'tool_categories' and 'tools' must be lists")

    tool_names: list[str] = []
    for category in categories:
        if category not in CATEGORY_TOOLS:
            raise ValueError(f"unknown tool category {category!r} (use one of: {', '.join(CATEGORY_TOOLS)})")
        tool_names += CATEGORY_TOOLS[category]
    tool_names += [str(t) for t in explicit]

    unknown = [t for t in tool_names if t not in known]
    if unknown:
        raise ValueError(f"unknown tools {unknown} (available: {', '.join(sorted(known))})")

    body = post.content.replace("\r\n", "\n").strip()
    return SubagentSpec(
        name=name,
        description=description,
        color=color,
        tool_names=tuple(dict.fromkeys(tool_names)),
        categories=tuple(categories),
        system_prompt=body + CONTRACT.format(name=name),
        config_key=resolve_config_key(name, config),
        path=path,
    )


def load_subagent_specs(agents_dir: Path, config: dict) -> tuple[dict[str, SubagentSpec], list[tuple[str, str]]]:
    """Read every .md file in agents_dir. A broken file is reported and skipped, never fatal.

    Returns (specs by name, [(file name, problem), ...]).
    """
    specs: dict[str, SubagentSpec] = {}
    problems: list[tuple[str, str]] = []
    if not agents_dir.is_dir():
        return specs, problems

    known = _known_tool_names()
    for path in sorted(agents_dir.glob("*.md")):
        try:
            spec = _parse_spec(path, config, known)
        except Exception as exc:
            problems.append((path.name, str(exc)))
            continue
        if spec.name in specs:
            problems.append((path.name, f"duplicate subagent name '{spec.name}'"))
            continue
        specs[spec.name] = spec
    return specs, problems


# ---------------------------------------------------------------------- runs

@dataclass
class _CallStats:
    """Token counts for one subagent call, summed over its model calls."""
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    last_context_tokens: int = 0

    def add(self, payload: dict) -> None:
        self.model_calls += 1
        self.input_tokens += int(payload.get("input_tokens") or 0)
        self.output_tokens += int(payload.get("output_tokens") or 0)
        self.total_tokens += int(payload.get("total_tokens") or 0)
        self.last_context_tokens = int(payload.get("input_tokens") or 0)


def merged_usage(previous: dict | None, stats: _CallStats) -> dict:
    """Session totals after one more call."""
    usage = {**EMPTY_USAGE, **(previous or {})}
    usage["turns"] += 1
    usage["model_calls"] += stats.model_calls
    usage["input_tokens"] += stats.input_tokens
    usage["output_tokens"] += stats.output_tokens
    usage["total_tokens"] += stats.total_tokens
    if stats.model_calls:
        usage["last_context_tokens"] = stats.last_context_tokens
    return usage


def _final_text(messages) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and isinstance(message.content, str) \
                and message.content.strip() and not message.tool_calls:
            return message.content
    return ""


@dataclass
class SubagentResult:
    agent: str
    session_id: str
    new_session: bool
    text: str
    stats: _CallStats
    stop_reason: str | None
    session_usage: dict

    def as_text(self) -> str:
        head = self.text.strip() or "(the subagent returned no final text)"
        if self.stop_reason:
            head += f"\n\n[stopped early: {self.stop_reason}]"
        mode = "new session" if self.new_session else "continued session"
        u = self.session_usage
        footer = (
            f"[subagent {self.agent} · session {self.session_id} · {mode} · "
            f"this call: {self.stats.model_calls} model calls, {self.stats.output_tokens} output tokens · "
            f"session total: {u['turns']} turns, {u['output_tokens']} output tokens]"
        )
        return f"{head}\n\n{footer}"


class SubagentRunner:
    """Owns the subagent definitions and their sessions. The harness creates one per session."""

    def __init__(
        self,
        project_root: Callable[[], Path],
        *,
        confirm: Callable[[str], bool] | None = None,
        on_event: Callable[[Event], None] | None = None,
        on_progress: Callable[[int], None] | None = None,
        store: SessionStore | None = None,
    ) -> None:
        self._project_root = project_root
        self.confirm = confirm
        self.on_event = on_event or (lambda event: None)
        self.on_progress = on_progress
        self.store = store or SessionStore(SUBAGENT_SESSIONS_DIR)
        self.max_depth = DEFAULT_MAX_DEPTH
        self._depth = 0
        self._busy: set[str] = set()
        self.specs: dict[str, SubagentSpec] = {}
        self.problems: list[tuple[str, str]] = []
        self.refresh()

    @property
    def project_root(self) -> Path:
        return Path(self._project_root())

    @property
    def agents_dir(self) -> Path:
        return self.project_root / AGENTS_DIR

    def refresh(self) -> None:
        """Re-read config.json and every subagent file (called when an agent is built)."""
        self.config = ConfigManager().get_config()
        harness_cfg = self.config.get("harness") or {}
        self.max_depth = int(harness_cfg.get("subagent_max_depth", DEFAULT_MAX_DEPTH))
        self.specs, self.problems = load_subagent_specs(self.agents_dir, self.config)

    def subagent_tool(self):
        return make_subagent_tool(self)

    def run(self, name: str, prompt: str, new_session: bool = False) -> SubagentResult:
        spec = self.specs.get(name)
        if spec is None:
            raise SubagentError(f"no subagent named '{name}'. Available: {', '.join(self.specs) or '(none)'}.")
        if self._depth >= self.max_depth:
            raise SubagentError(
                f"subagent nesting limit reached ({self.max_depth}). Finish this step without calling another subagent."
            )

        session, is_new = self._open_session(spec.name, new_session)
        if session.id in self._busy:
            raise SubagentError(
                f"session {session.id} of '{name}' is already running. Call again with new_session set to true."
            )

        self._busy.add(session.id)
        self._depth += 1
        stats = _CallStats()
        stop_reason: str | None = None
        agent: Agent | None = None
        start = len(session.messages)
        try:
            self.on_event(Event(
                type=EventType.SUBAGENT_START,
                payload={"name": spec.name, "session_id": session.id, "new_session": is_new},
                agent=spec.name, node="subagent", ts=time.time(),
            ))
            agent = self._build_agent(spec)
            for event in agent.run(list(session.messages), prompt):
                if event.type is EventType.USAGE:
                    stats.add(event.payload)
                elif event.type is EventType.ERROR and not event.payload.get("recoverable"):
                    stop_reason = str(event.payload.get("message"))
                self.on_event(event)
        finally:
            self._depth -= 1
            self._busy.discard(session.id)
            # keep whatever was produced, even when the run failed part way
            if agent is not None and getattr(agent, "messages", None) is not None:
                session.messages = list(agent.messages)
            session.usage = merged_usage(session.usage, stats)
            if session.title is None and prompt.strip():
                session.title = prompt.strip()[:60]
            self.store.save(session)

        return SubagentResult(
            agent=spec.name,
            session_id=session.id,
            new_session=is_new,
            text=_final_text(session.messages[start:]),
            stats=stats,
            stop_reason=stop_reason,
            session_usage=dict(session.usage),
        )

    def overview(self) -> list[dict]:
        """One row per subagent: definition plus its latest session's usage (for /subagents)."""
        rows = []
        for spec in self.specs.values():
            latest = self._latest(spec.name)
            rows.append({
                "name": spec.name,
                "description": spec.description,
                "color": spec.color,
                "tools": list(spec.tool_names),
                "model_key": spec.config_key,
                "session_id": latest.id if latest else None,
                "usage": {**EMPTY_USAGE, **(latest.usage if latest else {})},
            })
        return rows

    # ------------------------------------------------------------------ internals
    def _open_session(self, name: str, new_session: bool) -> tuple[Session, bool]:
        if not new_session:
            previous = self._latest(name)
            if previous is not None:
                return previous, False
        return self.store.create(name, self.project_root), True

    def _latest(self, name: str) -> Session | None:
        rows = [r for r in self.store.list(self.project_root, limit=10**6) if r.agent_type == name]
        return self.store.load(rows[0].id) if rows else None

    def _tools_for(self, spec: SubagentSpec) -> list:
        ctx = ToolContext(project_root=self.project_root, confirm=self.confirm)
        available = {t.name: t for t in get_system_tools(ctx)}
        available[TOOL_NAME] = self.subagent_tool()
        return [available[n] for n in spec.tool_names]

    def _build_agent(self, spec: SubagentSpec) -> Agent:
        agent = Agent(
            agent_type=spec.name,
            config_key=spec.config_key,
            model_factory=ModelFactory(agent_name=spec.config_key),
            system_prompt=spec.system_prompt,
            tools=self._tools_for(spec),
            on_progress=self.on_progress,
        )
        agent.compile_graph()
        return agent
