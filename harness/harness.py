"""Harness: owns the session and the agent, runs slash commands, and runs agent turns."""
from __future__ import annotations

from pathlib import Path

import frontmatter
from rich.markup import escape

from cli.animation import ThinkingAnimation
from cli.commands import run_command
from cli.events import Event, EventType
from cli.renderer import Renderer
from cli.start_page import draw_startpage
from harness.agent import Agent
from model.model import ModelFactory
from store.session import Session, SessionStore
from tools.context import ToolContext
from tools.tools import get_system_tools
from utils.config import ConfigManager


class Harness:
    def __init__(
        self,
        session: Session,
        *,
        store: SessionStore | None = None,
        renderer: Renderer | None = None,
        animation: ThinkingAnimation | None = None,
        agent_type: str | None = None,
    ) -> None:
        self.store = store or SessionStore()
        self.session = session
        self.renderer = renderer or Renderer()
        self.animation = animation or ThinkingAnimation(message="Thinking")
        self.agent_type = agent_type
        self.tools: list = []
        self.system_prompt: str = "You are a helpful agent."
        self.agent_spec: dict = {}
        self.config_mngr = ConfigManager()

        self.app = None            # the full-screen app sets this; None when there is no app
        self._exit_requested = False

        self.agent = self._build_agent(session.agent_type)   # raises on a bad agent type

    # ------------------------------------------------------------------ agent setup
    def agent_names(self) -> list[str]:
        """Names of the agents that have a file in harness/agents/."""
        folder = Path(__file__).parent / "agents"
        return sorted(path.stem for path in folder.glob("*.md"))

    def parse_agent_file(self) -> None:
        """Read this agent's .md file, look up its tools by name, and set self.tools / self.system_prompt."""
        if self.agent_type is None:
            self.agent_type = "main"

        agent_file = Path(__file__).parent / "agents" / f"{self.agent_type}.md"
        if not agent_file.is_file():
            raise FileNotFoundError(f"Agent file not found: {agent_file}")

        with open(agent_file, "r", encoding="utf-8") as f:
            post = frontmatter.load(f)

        if not post.get("color"):
            raise ValueError(f"Agent file {agent_file} has no 'color' frontmatter field")

        wanted = post.get("tools") or []
        if not isinstance(wanted, list):
            raise ValueError(f"'tools' must be a list in {agent_file}, got {type(wanted).__name__}")

        ctx = ToolContext(
            project_root=Path(self.session.project_root),
            confirm=self.confirm_command,
        )
        available = {tool.name: tool for tool in get_system_tools(ctx)}

        missing = [name for name in wanted if name not in available]
        if missing:
            raise ValueError(
                f"Agent '{self.agent_type}' wants tools {missing} but only "
                f"{sorted(available)} are available"
            )

        self.tools = [available[name] for name in wanted]
        self.system_prompt = post.content.strip() or (
            "You are a helpful agent. Always do what the user tells you to do."
        )
        self.agent_spec = {
            "name": post.get("name"),
            "tools": wanted,
            "description": post.get("description"),
            "color": post.get("color"),
            "system_prompt": self.system_prompt,
        }

    def _build_agent(self, agent_type: str) -> Agent:
        self.agent_type = agent_type
        self.parse_agent_file()
        factory = ModelFactory(agent_name=agent_type)
        agent = Agent(
            agent_type=agent_type,
            config_manager=self.config_mngr,
            model_factory=factory,
            system_prompt=self.system_prompt,
            tools=self.tools,
            on_progress=self.animation.add_tokens,
        )
        agent.compile_graph()
        return agent

    # ------------------------------------------------------------------ input
    def handle(self, text: str) -> None:
        """One line of input: a slash command or a message to the agent. Saves afterwards."""
        text = text.strip()
        if not text:
            return
        if run_command(self, text):
            self.save()
            return
        self._run_turn(text)
        self.save()

    @property
    def should_exit(self) -> bool:
        return self._exit_requested

    def request_exit(self) -> None:
        self._exit_requested = True

    def confirm_command(self, command: str) -> bool:
        """Ask before the Bash tool runs a command. Returns True if it may run."""
        self.animation.stop()
        if self.config_mngr.get_config()["harness"]["bash_permission"]:
            return True
        if self.app is None:
            return False                       # nobody to ask, so refuse
        choice = self.app.ask_choice(
            f"Momo wants to run: {command}",
            ["Approve", "Decline"],
        )
        return choice == 0

    # ------------------------------------------------------------------ sessions
    def save(self) -> None:
        try:
            self.store.save(self.session)
        except Exception as exc:
            self.renderer.info(escape(f"! failed to save session: {exc}"))

    def switch_agent(self, agent_type: str) -> None:
        try:
            self.agent = self._build_agent(agent_type)
        except Exception as exc:
            self.renderer.info(escape(f"Failed to switch to '{agent_type}': {type(exc).__name__}: {exc}"))
            return
        self.session.agent_type = agent_type
        self.renderer.info(f"Switched to agent '{agent_type}'")

    def resume(self, target: Session) -> None:
        try:
            self.agent = self._build_agent(target.agent_type)
        except Exception as exc:
            self.renderer.info(escape(f"Failed to resume agent '{target.agent_type}': {exc}"))
            return
        self.session = target
        n = len(target.messages)
        tail = f' · "{escape(target.title)}"' if target.title else ""
        self.renderer.info(f"Resumed {target.id} · agent={target.agent_type} · {n} messages{tail}")

    def new_session(self, agent_type: str | None = None) -> None:
        agent_type = agent_type or self.session.agent_type
        try:
            agent = self._build_agent(agent_type)
        except Exception as exc:
            self.renderer.info(escape(f"Failed to create agent '{agent_type}': {exc}"))
            return
        self.session = self.store.create(agent_type, Path(self.session.project_root))
        self.agent = agent
        draw_startpage(session=self.session, console=self.renderer.console)
        self._summarize()

    def rebuild_agent(self) -> None:
        """Rebuild the current agent from config.json (after a /config change)."""
        try:
            self.agent = self._build_agent(self.session.agent_type)
        except Exception as exc:
            self.renderer.info(escape(f"! rebuild failed: {type(exc).__name__}: {exc}"))
            return
        self.renderer.info(f"Agent '{self.session.agent_type}' reloaded from config")

    # ------------------------------------------------------------------ turns
    def _run_turn(self, text: str) -> None:
        self.animation.reset()
        self.animation.start()
        try:
            for event in self.agent.run(self.session.messages, text):
                self.animation.stop()
                self.renderer.render(event, live=True)
                if event.type != EventType.TURN_END:
                    self.animation.start()
        except KeyboardInterrupt:
            self.renderer.info("! turn interrupted")
        except Exception as exc:
            self.renderer.info(escape(f"! {type(exc).__name__}: {exc}"))
        finally:
            self.animation.stop()

        self.session.messages = self.agent.messages
        if self.session.title is None and self.session.messages:
            self.session.title = " ".join(text.split())[:60]

    def compact_now(self):
        """Summarize the old messages now (used by /compact). Returns the compactor's result."""
        anim = self.animation
        old_message = anim.message
        anim.message = "Compacting"
        anim.start()
        try:
            result = self.agent.compact_messages(self.session.messages)
        finally:
            anim.stop()
            anim.message = old_message

        if not result.compacted:
            return result

        self.session.messages = result.messages
        self.agent.messages = result.messages
        self.agent.input_tokens = 0
        self.renderer.render(
            Event(
                type=EventType.COMPACTION,
                payload={
                    "summary": result.summary,
                    "tokens_before": result.tokens_before,
                    "tokens_after": result.tokens_after,
                    "dropped": len(result.dropped_ids),
                },
                agent=self.session.agent_type,
                node="manual",
            ),
            live=True,
        )
        return result

    def _summarize(self) -> None:
        n = len(self.session.messages)
        if n == 0:
            self.renderer.info(f"New session {self.session.id} · agent name {self.session.agent_type}")
        else:
            tail = f' · "{escape(self.session.title)}"' if self.session.title else ""
            self.renderer.info(
                f"Session {self.session.id} · agent={self.session.agent_type} · {n} messages{tail}"
            )