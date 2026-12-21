"""Harness: owns the session, runs commands, drives the agent turn, dispatches rendering."""
from __future__ import annotations
import frontmatter
from pathlib import Path

from cli.animation import ThinkingAnimation
from cli.commands import CommandContext, CommandRegistry, register_builtin_commands
from cli.errors import format_error
from cli.events import EventType
from cli.renderer import Renderer
from harness.agent import Agent
from harness.subagents import CATEGORY_TOOLS, SubagentRunner
from model.model import ModelFactory
from store.session import Session, SessionStore
from utils.config import ConfigManager
from tools.context import ToolContext
from tools.subagent_tool import TOOL_NAME
from tools.tools import get_system_tools

class Harness:
    def __init__(
        self,
        session: Session,
        *,
        store: SessionStore | None = None,
        renderer: Renderer | None = None,
        animation: ThinkingAnimation | None = None,
        agent_type: str | None = None,
        subagent_store: SessionStore | None = None,
    ) -> None:
        self.store      = store or SessionStore()
        self.session    = session
        self.renderer   = renderer or Renderer()
        self.animation  = animation or ThinkingAnimation()
        self.registry   = CommandRegistry()
        self.agent_type = agent_type
        self.tools: list = []
        self.system_prompt: str = "You are a helpful agent."
        self.agent_spec: dict = {}
        self.config_mngr = ConfigManager()
        self.config      =  self.config_mngr.get_config()

        # subagents: definitions come from .momo/agents/, their events are drawn live
        self.subagents = SubagentRunner(
            project_root=lambda: Path(self.session.project_root),
            confirm=self.confirm_command,
            on_event=self._render_subagent_event,
            on_progress=self.animation.add_tokens,
            store=subagent_store,
        )

        register_builtin_commands(self.registry)

        self.agent = self._build_agent(session.agent_type)   # raises on bad agent_type
        self._exit_requested = False
        self._summarize()
        for file_name, problem in self.subagents.problems:
            self.renderer.info(f"! subagent file {file_name} skipped: {problem}")

    def prompt_part_2_and_3(self, filename_pattern="*.md") -> str:
        results_1 = []

        project_root = Path(self.session.project_root)          # ← coerce str → Path
        skills_directory = project_root / ".momo" / "skills"    # ← was str / str

        for md_file in skills_directory.rglob("SKILL.MD"):
            try:
                with open(md_file, 'r', encoding='utf-8') as file:
                    post = frontmatter.load(file)
                results_1.append({
                    "path": str(md_file),
                    "skill-name": post.get("name"),
                    "description": post.get("description"),
                })
            except Exception as e:
                raise RuntimeError(f"Problem occured: {e} at harness.py line 50-61")

        system_prompt_skills = "\n\n# SKILLS\n"
        for item in results_1:
            system_prompt_skills += f"""
SKILL NAME  :   {item.get("skill-name")}
WHEN TO USE :   {item.get("description")}
LOCATION    :   {item.get("path")}

"""

        results_2 = []
        agents_directory = project_root / ".momo" / "agents"   # ← was str / str

        for md_file in agents_directory.rglob(filename_pattern):
            try:
                with open(md_file, 'r', encoding='utf-8') as file:
                    post = frontmatter.load(file)
                results_2.append({
                    "path": str(md_file),
                    "agent": post.get("name"),
                    "description": post.get("description"),
                })
            except Exception as e:
                raise RuntimeError(f"Problem Occured: {e} at harness.py line 73-85")

        system_prompt_agents = "\n\n# AGENTS\n"
        for item in results_2:
            system_prompt_agents += f"""
AGENT NAME  :   {item.get("agent")},
WHEN TO USE :   {item.get("description")},
LOCATION    :   {item.get("path")}

"""
        # reading .momo/momo.md file
        momo_content = "\n\n# MOMO.md\n.momo/momo.md\n"
        with open(project_root/".momo"/"momo.md", 'r', encoding='utf-8') as file:
            momo_content = file.read()
        return system_prompt_skills  + momo_content # + system_prompt_agents
    
    def build_system_prompt(self)->str:
        if self.agent_type == "main":
            main_agent_file = Path(__file__).parent / "agents" / f"{self.agent_type}.md"
            
            if not main_agent_file.is_file():
                raise FileNotFoundError(f"Agent file not found: {main_agent_file}")
            
            # opening the file and parsing content
            with open(main_agent_file, 'r', encoding='utf-8') as file:
                post = frontmatter.load(file)
            
            # main system prompt portion
            system_prompt_1 = post.content.strip()
            
            # skills section
            system_prompt_2 = self.prompt_part_2_and_3()
            return system_prompt_1 + system_prompt_2
        else:
            pass
        return ""
    
    def parse_agent_file(self) -> None:
        """Load this agent's .md, resolve its tools by name, and set self.tools / self.system_prompt."""
        if self.agent_type is None:
            self.agent_type = "main"

        agent_dir  = Path(__file__).parent / "agents"
        agent_file = agent_dir / f"{self.agent_type}.md"

        if not agent_file.is_file():
            raise FileNotFoundError(f"Agent file not found: {agent_file}")

        with open(agent_file, "r", encoding="utf-8") as f:
            post = frontmatter.load(f)

        if not post.get("color"):
            raise ValueError(f"Agent file {agent_file} has no 'color' frontmatter field")

        
        
        wanted = post.get("tools") or []
        if not isinstance(wanted, list):
            raise ValueError(f"'tools' must be a list in {agent_file}, got {type(wanted).__name__}")

        categories = post.get("tool_categories") or []
        if not isinstance(categories, list):
            raise ValueError(f"'tool_categories' must be a list in {agent_file}")
        for category in categories:
            if category not in CATEGORY_TOOLS:
                raise ValueError(f"unknown tool category {category!r} in {agent_file}")
            wanted = list(wanted) + [n for n in CATEGORY_TOOLS[category] if n not in wanted]

        # build ToolContext — tools need project_root, and Bash needs confirm for risky commands
        ctx = ToolContext(
            project_root=Path(self.session.project_root),
            confirm=self.confirm_command,
        )

        # get_system_tools(ctx) returns [Bash, Write, Read, Edit, Search, Fetch] — a LIST of @tool objects
        available = {t.name: t for t in get_system_tools(ctx)}
        # harness-level tools: the Subagent tool, bound to this session's runner
        self.subagents.refresh()
        available[TOOL_NAME] = self.subagents.subagent_tool()
        self._sync_agent_styles()

        missing = [n for n in wanted if n not in available]
        if missing:
            raise ValueError(
                f"Agent '{self.agent_type}' wants tools {missing} but only "
                f"{sorted(available)} are available"
            )

        self.tools         = [available[n] for n in wanted]
        self.system_prompt = self.build_system_prompt()
        self.agent_spec = {
            "name":          post.get("name"),
            "tools":         wanted,
            "description":   post.get("description"),
            "color":         post.get("color"),
            "system_prompt": self.system_prompt,
        }
    
    # ------------------------------------------------------------------ public
    def handle(self, text: str) -> None:
        """One line of input: command or agent turn. Auto-saves after either."""
        text = text.strip()
        if not text:
            return

        ctx = CommandContext(harness=self, renderer=self.renderer, animation=self.animation)
        if self.registry.dispatch(text, self.session, ctx):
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
        """Ask the user before Bash runs a risky command."""
        self.animation.stop()
        if bool(self.config.get("harness").get("bash_permission")):
            return True
        else:
            self.renderer.info("")
            self.renderer.info(f"Momo wants to run: {command}", style="yellow")
            self.renderer.info("  1. Approve")
            self.renderer.info("  2. Decline")
            try:
                input_bool = input("Enter choice: ").strip() == "1"
                self.renderer.info("")
                return input_bool
            except (EOFError, KeyboardInterrupt):
                return False

    def save(self) -> None:
        try:
            self.store.save(self.session)
        except Exception as exc:
            self.renderer.info(f"! failed to save session: {exc}")

    def switch_agent(self, agent_type: str) -> None:
        try:
            self.agent = self._build_agent(agent_type)
        except Exception as exc:
            self.renderer.info(f"Failed to switch to '{agent_type}': {type(exc).__name__}: {exc}")
            return
        self.session.agent_type = agent_type
        self.renderer.info(f"Switched to agent '{agent_type}'")

    def resume(self, target: Session) -> None:
        try:
            self.agent = self._build_agent(target.agent_type)
        except Exception as exc:
            self.renderer.info(f"Failed to resume agent '{target.agent_type}': {exc}")
            return
        self.session = target
        n = len(target.messages)
        tail = f" · \"{target.title}\"" if target.title else ""
        self.renderer.info(
            f"Resumed {target.id} · agent={target.agent_type} · {n} messages{tail}"
        )

    def new_session(self, agent_type: str | None = None) -> None:
        agent_type = agent_type or self.session.agent_type
        try:
            agent = self._build_agent(agent_type)
        except Exception as exc:
            self.renderer.info(f"Failed to create agent '{agent_type}': {exc}")
            return
        self.session = self.store.create(agent_type, Path(self.session.project_root))
        self.agent   = agent
        self.renderer.info(f"New session {self.session.id}  agent name *{agent_type}*")

    # ------------------------------------------------------------------ internals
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
            self.animation.stop()          # clear the spinner line before printing
            self.renderer.info("! turn interrupted")
        except Exception as exc:
            self.animation.stop()          # clear the spinner line before printing
            self.renderer.error(format_error(exc))
        finally:
            self.animation.stop()

        self.session.messages = self.agent.messages

        if self.session.title is None and self.session.messages:
            self.session.title = text[:60]

    def _summarize(self) -> None:
        n = len(self.session.messages)
        if n == 0:
            self.renderer.info(f"New session {self.session.id} · agent name {self.session.agent_type}")
        else:
            tail = f" · \"{self.session.title}\"" if self.session.title else ""
            self.renderer.info(
                f"Session {self.session.id} · agent={self.session.agent_type} · {n} messages{tail}"
            )
# ============================================================
    def _sync_agent_styles(self) -> None:
        """Give the renderer each subagent's color (from its .md file)."""
        self.renderer.agent_styles = {name: spec.color for name, spec in self.subagents.specs.items()}

    def _render_subagent_event(self, event) -> None:
        """Draw one event from a running subagent, using the same spinner handling as a main turn."""
        self.animation.stop()
        self.renderer.render(event, live=True)
        if event.type != EventType.TURN_END:
            self.animation.start()

    def _build_agent(self, agent_type: str) -> Agent:
        self.agent_type = agent_type
        self.parse_agent_file()
        factory = ModelFactory(agent_name=agent_type)
        agent = Agent(
            agent_type=agent_type,
            model_factory=factory,
            system_prompt=self.system_prompt,
            tools = self.tools,
            on_progress=self.animation.add_tokens,
        )
        agent.compile_graph()
        return agent
    
    def rebuild_agent(self) -> None:
        """Rebuild the current agent from config.json (e.g. after /config edits)."""
        try:
            self.agent = self._build_agent(self.session.agent_type)
        except Exception as exc:
            self.renderer.info(f"! rebuild failed: {type(exc).__name__}: {exc}")
            return
        self.renderer.info(f"Agent '{self.session.agent_type}' reloaded from config")
    
    def compact_messages(self, messages):
        """Manual compaction. Caller applies the result."""
        return self.compactor.compact(list(messages))
    
    def compact_now(self):
        """Manual compaction used by /compact. Applies the result immediately."""
        from cli.events import Event, EventType
        from cli.animation import ThinkingAnimation
        anim = ThinkingAnimation(message="Compacting")
        anim.start()
        result = self.agent.compact_messages(self.session.messages)
        if not result.compacted:
            anim.stop()
            return result

        anim.stop()
        self.session.messages = result.messages
        self.agent.messages   = result.messages
        self.agent.input_tokens = 0     # force a fresh count on the next turn

        self.renderer.render(
            Event(
                type=EventType.COMPACTION,
                payload={
                    "summary":       result.summary,
                    "tokens_before": result.tokens_before,
                    "tokens_after":  result.tokens_after,
                    "dropped":       len(result.dropped_ids),
                },
                agent=self.session.agent_type,
                node="manual",
            ),
            live=True,
        )
        return result
