"""The Subagent tool: hands a task to a subagent defined in .momo/agents/<name>.md.

The tool keeps no state of its own. Each call is forwarded to a runner (see
harness/subagents.py), which owns the sessions, the model calls and the usage totals.
Anything that goes wrong for the caller (unknown name, busy session, nesting limit)
comes back as a plain "Error: ..." string, so the calling model can read it and recover.
"""
from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

TOOL_NAME = "Subagent"


class SubagentError(Exception):
    """A subagent call that cannot run."""


class SubagentArgs(BaseModel):
    agent: str = Field(
        description="Name of the subagent to call, exactly as listed under Available subagents."
    )
    prompt: str = Field(
        description="The task for the subagent. Write it so the subagent can act without seeing this conversation."
    )
    new_session: bool = Field(
        default=False,
        description="false (default) continues the subagent's previous session and its memory. "
                    "true starts a fresh session with no memory.",
    )


def describe_subagents(specs) -> str:
    """Tool description: what the tool does, then one line per subagent (name + when to use it)."""
    lines = [
        "Hand a task to a subagent. It runs its own loop with its own tools and returns its final answer.",
        "By default it continues its previous session, so it remembers earlier tasks. "
        "Set new_session to true for a clean start.",
        "",
        "Available subagents:",
    ]
    if not specs:
        lines.append("(none. Add a file to .momo/agents/ to define one.)")
    for spec in specs.values():
        lines.append(f"- {spec.name}: {spec.description}")
    return "\n".join(lines)


def make_subagent_tool(runner) -> StructuredTool:
    """Build the Subagent tool bound to a runner. `runner.run(name, prompt, new_session=...)`
    must return an object with `as_text()`, or raise SubagentError."""

    def _run(agent: str, prompt: str, new_session: bool = False) -> str:
        try:
            result = runner.run(agent, prompt, new_session=new_session)
        except SubagentError as exc:
            return f"Error: {exc}"
        return result.as_text()

    return StructuredTool.from_function(
        func=_run,
        name=TOOL_NAME,
        description=describe_subagents(runner.specs),
        args_schema=SubagentArgs,
    )
