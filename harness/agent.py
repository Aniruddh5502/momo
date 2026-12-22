import time
from typing import Annotated, Sequence, TypedDict, Iterator, Callable
from dotenv import load_dotenv
from langchain_core.messages import (
    BaseMessage, HumanMessage, AIMessage, AIMessageChunk, SystemMessage, ToolMessage
)
from langchain_core.tools import tool, BaseTool
from langgraph.graph.message import add_messages, RemoveMessage, REMOVE_ALL_MESSAGES

from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from pydantic import ValidationError

from utils.config import ConfigManager
from model.model import ModelFactory
from cli.events import Event, EventType
from harness.metadata import AIMessageProcessor
from harness.compactor import Compactor

load_dotenv()

MAX_MALFORMED = 3            
DISPLAY_MAX_CHARS = 4000  
 

class AgentState(TypedDict):
    # Overwrite semantics: every node returns the complete new message list. This keeps
    # compaction (which rewrites history) trivial and order-safe.
    messages: Annotated[Sequence[BaseMessage], add_messages]
    iterations: int
    malformed: int                 # consecutive malformed tool-call rounds
    retry: bool                    # reasoning asked for an immediate retry
    stop_reason: str | None
    summary:str
    compaction_info: dict|None
    compaction_error: str|None

@tool
def add(a: float, b: float):
    """this tool adds two numbers
    Args:
        a : float = first number to be added
        b : float = number to add with
        """
    return a + b


tools = [add]
config_manager = ConfigManager()
model_factory = ModelFactory()


class Agent:
    def __init__(
        self,
        agent_type: str = "main",
        config_manager: ConfigManager = config_manager,
        model_factory: ModelFactory = model_factory,
        system_prompt: str = "",
        tools: list[BaseTool] = tools,
        on_progress: "Callable[[int], None] | None" = None,
        config_key: str | None = None,
    ):
        self.agent = agent_type                       # label on every event this agent emits
        # section of config.json that holds this agent's model settings; a subagent
        # labelled "data-analyst" may use the "data_analyst" section
        self.model_key = config_key or agent_type
        self.config_manager = config_manager
        self.tools = tools

        self.on_progress = on_progress
        self.tools = tools
        self._tool_map: dict[str, BaseTool] = {t.name: t for t in tools}
        
        self.max_iteration          = 200
        self.steps_per_iteration    = 3
        self.recursion_slack        = 20
         
        self.config                 = self.config_manager.get_config()
        self.model_factory          = model_factory
        self.model                  = model_factory.build(tools=self.tools)
        self.system_prompt          = system_prompt
        self.ai_message_processor   = AIMessageProcessor(agent=self.model_key)

        # compaction setup
        self.agent_cfg = self.config.get(self.model_key) or {}
        self.num_ctx = int(self.agent_cfg.get("num_ctx") or 8192)
        self.compaction_threshold = 0.75
        self.keep_recent = 4
        
        self.compactor = Compactor(
            summarizer=self.model_factory.build(tools=None),
            keep_recent=self.keep_recent
        )
        
        # token tracking
        self.input_tokens           = 0
        self.output_tokens          = 0
        self.total_tokens           = 0
        self.cache_tokens           = 0

        self.graph                  = None

    def compile_graph(self):
        """Compile the graph."""

        def compaction(state: AgentState)->AgentState:
            """Compact when the last model call reported a prompt size past the threshold."""
            messages = list(state["messages"])
            if not messages:
                return {}
            
            # self.input_tokens comes from the latest reasoning call
            # 0 means no call has run yet (fresh session / right after manual compact)
            if self.input_tokens <=0:
                return {}
            
            if self.input_tokens < (self.num_ctx * self.compaction_threshold):
                return {}
            
            result = self.compactor.compact(messages)
            if not result.compacted:
                if result.error:
                    return {"compaction_error":result.error}
                return {}
            
            # force a fresh count on the next reasoning call
            self.input_tokens = 0
            self.total_tokens = 0 # both needs to be re initialized
            return {
                "messages":[RemoveMessage(id=REMOVE_ALL_MESSAGES)] + result.messages,
                "summary":result.summary,
                "compaction_info":{
                    "tokens_before":result.tokens_before,
                    "tokens_after":result.tokens_after,
                    "dropped":len(result.dropped_ids),
                },
            }
            
        def reasoning(state: AgentState) -> AgentState:
            """Model call: stream chunks, merge them, return one AIMessage."""
            # ---- hard caps: stop before doing any work ----------------------------
            if state["iterations"] >= self.max_iteration:
                return {"stop_reason": "max_iterations"}
            if state["malformed"] >= MAX_MALFORMED:
                return {"stop_reason": "malformed_tool_calls"}

            if self.system_prompt != "":
                system_prompt = SystemMessage(content=self.system_prompt)
            else:
                system_prompt = SystemMessage(content="You are Momo, a helpful AI agent")

            merged: AIMessageChunk | None = None
            stream = 0
            final_meta: dict = {}

            # ======================================================
            # Before the model call I am adding this so I don't hit
            # openrouter rate limit 20 RPM
            # ======================================================
            time.sleep(3.5121231)

            for chunk in self.model.stream([system_prompt] + list(state["messages"])):
                merged = chunk if merged is None else merged + chunk

                if chunk.content or chunk.additional_kwargs.get("reasoning_content"):
                    stream += 1
                    if self.on_progress:
                        self.on_progress(1) # updating the counter

                # metadata can arrive on any chunk (usually the last); keep the newest
                meta = self.ai_message_processor.process_chunk(agent=self.model_key, chunk=chunk)
                if meta is None:
                    continue
                self.input_tokens  = meta["input_tokens"]
                self.output_tokens = meta["output_tokens"]
                self.cache_tokens  = meta["cache_read"]
                self.total_tokens  = meta["total_tokens"]

                # snapping the count to the actual token count
                if self.on_progress and self.output_tokens:
                    # adding the difference
                    self.on_progress(self.output_tokens - stream)
                
            # ---- empty stream: return a placeholder and count the iteration ------
            if merged is None:
                return {
                    "messages": [AIMessage(content="")],
                    "iterations": state["iterations"] + 1,
                    "retry": False,
                }

            final = AIMessage(
                content=merged.content,
                additional_kwargs=merged.additional_kwargs,
                response_metadata=merged.response_metadata,
                tool_calls=merged.tool_calls,
                invalid_tool_calls=merged.invalid_tool_calls,
                usage_metadata=merged.usage_metadata,
                id=merged.id,
            )

            update: dict = {
                "messages": [final],
                "iterations": state["iterations"] + 1,
                "retry": False,
            }

            # ---- invalid tool calls: LangChain could not parse the args ----------
            # Same condition as the old code: the model *wanted* to call a tool, but
            # `tool_calls` is empty and `invalid_tool_calls` is not — so the JSON was
            # malformed. Add a hint so the next turn sees it and retries.
            invalid = final.invalid_tool_calls
            if not final.tool_calls and invalid:
                details = "; ".join(
                    f"{c.get('name', '?')}: {c.get('error', 'invalid arguments')}"
                    for c in invalid
                )
                hint = HumanMessage(
                    content=(
                        f"Your previous tool call could not be parsed ({details}). "
                        f"Call the tool again with valid JSON arguments that match its schema."
                    ),
                    additional_kwargs={"momo_hint": True},
                )
                update["messages"] = [final, hint]
                update["malformed"] = state["malformed"] + 1
                update["retry"]     = True

            return update
        
        def tool_node(state: AgentState) -> AgentState:
            last_message = state["messages"][-1]
            assert isinstance(last_message, AIMessage)

            results: list[ToolMessage] = []
            schema_errors = 0
            formatted = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

            for tool_call in last_message.tool_calls:
                name    = tool_call["name"]
                call_id = tool_call.get("id") or ""
                args    = tool_call.get("args") or {}

                def _stash(msg: ToolMessage) -> ToolMessage:
                    # events_for can't see the AIMessage that made the call, so leave
                    # the args on the ToolMessage for it to read back.
                    msg.additional_kwargs = {**(msg.additional_kwargs or {}), "_tool_args": args}
                    return msg

                tool = self._tool_map.get(name)

                if tool is None:
                    schema_errors += 1
                    results.append(_stash(ToolMessage(
                        content=f"Unknown tool '{name}'. Available tools: "
                                f"{', '.join(self._tool_map) or '(none)'}.",
                        tool_call_id=call_id,
                        name=name,
                        status="error",
                    )))
                    continue

                try:
                    output = tool.invoke(args)
                    if not isinstance(output, ToolMessage):
                        output = ToolMessage(content=str(output), tool_call_id=call_id, name=name)
                    if not output.name:
                        output.name = name
                    results.append(_stash(output))

                except ValidationError as exc:
                    schema_errors += 1
                    results.append(_stash(ToolMessage(
                        content=f"Invalid arguments for tool '{name}': {exc}. "
                                f"Fix the arguments and call it again.\nTIME_STAMP: {formatted}",
                        tool_call_id=call_id,
                        name=name,
                        status="error",
                    )))

                except Exception as exc:  # tool crashed: report it, keep the loop alive
                    results.append(_stash(ToolMessage(
                        content=f"Tool '{name}' failed with {type(exc).__name__}: {exc}",
                        tool_call_id=call_id,
                        name=name,
                    )))
            return {"messages": results}

        def should_continue(state: AgentState) -> str:
            # any stop_reason at all means the turn is over
            if state.get("stop_reason"):
                return "end"
            # retry: reasoning added a hint and wants another model call
            if state.get("retry"):
                return "retry"
            last = state["messages"][-1]
            return "continue" if getattr(last, "tool_calls", None) else "end"

        graph = StateGraph(AgentState)
        graph.add_node("compaction", compaction)
        graph.add_node("reasoning", reasoning)
        graph.add_node("tool_node", tool_node)

        graph.add_edge(START, "compaction")
        graph.add_edge("compaction", "reasoning")
        graph.add_conditional_edges(
            "reasoning",
            should_continue,
            {
                "end": END,
                "continue": "tool_node",
                "retry":    "reasoning",
            },
        )
        graph.add_edge("tool_node", "compaction")

        self.graph = graph.compile()

    def run(self, messages, user_input):
        if self.graph is None:
            self.compile_graph()

        self.messages = list(messages) + [HumanMessage(content=user_input)]
        yield Event(type=EventType.USER_MESSAGE,
                    payload={"text": user_input}, agent=self.agent, node="user")

        state: AgentState = {
            "messages": self.messages,
            "iterations": 0,
            "malformed": 0,
            "retry": False,
            "stop_reason": None,
            "summary":"",
            "compaction_info":None,
            "compaction_error":None,
        }

        config = {"recursion_limit":
                self.steps_per_iteration * self.max_iteration + self.recursion_slack}

        for chunk in self.graph.stream(state, config=config, stream_mode="updates"):
            for node, update in chunk.items():
                if not update:
                    continue
                if update.get("messages"):
                    self.messages = add_messages(self.messages, update["messages"])
                yield from self.events_for(self.agent, node, update)

        # USAGE is already emitted per reasoning step in events_for; only close the turn here.
        yield Event(type=EventType.TURN_END,
                    payload={}, agent=self.agent, node="turn",
                    session_id="stud", ts=time.time())
    
    def events_for(self, agent: str, node: str, update: dict) -> Iterator[Event]:
        ts = time.time()

        # ---- compaction -------------------------------------------------------
        if node == "compaction":
            error = update.get("compaction_error")
            if error:
                yield Event(
                    type=EventType.ERROR,
                    payload={"message": "Compaction skipped: " + error, "recoverable": True},
                    agent=agent, node=node, ts=ts,
                )
                return
            summary = update.get("summary")
            if summary:
                payload = {"summary": summary}
                info = update.get("compaction_info")
                if info:
                    payload.update(info)
                yield Event(
                    type=EventType.COMPACTION,
                    payload=payload,
                    agent=agent, node=node, ts=ts,
                )
            return

        # ---- reasoning (one model call) --------------------------------------
        if node == "reasoning":
            # hard stop: iteration cap or too many malformed calls
            if update.get("stop_reason"):
                reason = update["stop_reason"]
                yield Event(
                    type=EventType.ERROR,
                    payload={
                        "message": {
                            "max_iterations":       f"Stopped: reached the iteration limit ({self.max_iteration}).",
                            "malformed_tool_calls": f"Stopped: {MAX_MALFORMED} malformed tool calls in a row.",
                        }.get(reason, f"Stopped: {reason}"),
                        "recoverable": False,
                    },
                    agent=agent, node=node, ts=ts,
                )
                return

            # find the AIMessage — `messages` is a list and may also hold a retry hint
            msgs = update.get("messages") or []
            msg = next((m for m in msgs if isinstance(m, AIMessage)), None)
            if msg is None:
                return

            ak    = msg.additional_kwargs or {}
            think = ak.get("reasoning_content") or ""
            text  = msg.content if isinstance(msg.content, str) else ""

            if think:
                yield Event(type=EventType.ASSISTANT_THINK,
                            payload={"text": think},
                            agent=agent, node=node, ts=ts)

            if text or msg.tool_calls:
                yield Event(type=EventType.ASSISTANT_TEXT,
                            payload={"text": text, "message": msg},
                            agent=agent, node=node, ts=ts)

            # token usage — populated by the streaming loop in the node
            yield Event(type=EventType.USAGE,
                        payload={
                            "input_tokens":  self.input_tokens,
                            "output_tokens": self.output_tokens,
                            "cache_read":    self.cache_tokens,
                            "total_tokens":  self.total_tokens,
                            "num_ctx":       self.num_ctx,
                        },
                        agent=agent, node=node, ts=ts)

            # the model asked for a retry after a malformed tool call
            if update.get("retry"):
                yield Event(type=EventType.ERROR,
                            payload={
                                "message": "The model produced a malformed tool call; asking it to retry.",
                                "recoverable": True,
                            },
                            agent=agent, node=node, ts=ts)
            return

        # ---- tool_node --------------------------------------------------------
        if node == "tool_node":
            for m in update.get("messages") or []:
                if not isinstance(m, ToolMessage):
                    continue

                name     = m.name or ""
                args     = (m.additional_kwargs or {}).get("_tool_args", {})
                text     = m.content if isinstance(m.content, str) else str(m.content or "")
                is_error = getattr(m, "status", None) == "error"

                yield Event(type=EventType.TOOL_CALL,
                            payload={
                                "call_id":     m.tool_call_id,
                                "name":        name,
                                "args":        args,
                                "content":     text[:DISPLAY_MAX_CHARS],
                                "truncated":   len(text) > DISPLAY_MAX_CHARS,
                                "full_length": len(text),
                                "is_error":    is_error,
                            },
                            agent=agent, node=node, ts=ts)

                if is_error:
                    yield Event(type=EventType.ERROR,
                                payload={"message": text, "recoverable": True},
                                agent=agent, node=node, ts=ts)
            return

    def compact_messages(self, messages):
        """Manual compaction. Caller applies the result."""
        return self.compactor.compact(list(messages))

     
if __name__ == "__main__":
    import sys
    from langchain_core.messages import AIMessageChunk

    # -------- pretty printing --------
    def _content_text(chunk) -> str:
        raw = getattr(chunk, "content", "")
        if isinstance(raw, str):
            return raw
        if isinstance(raw, list):
            out = []
            for block in raw:
                if isinstance(block, dict):
                    out.append(block.get("text", ""))
                else:
                    out.append(str(block))
            return "".join(out)
        return str(raw)

    def _reasoning_text(chunk) -> str:
        ak = getattr(chunk, "additional_kwargs", None) or {}
        return ak.get("reasoning_content", "") or ""

    def render(chunk):
        reasoning = _reasoning_text(chunk)
        content   = _content_text(chunk)
        if reasoning:
            sys.stdout.write(f"\033[90m{reasoning}\033[0m")
        if content:
            sys.stdout.write(content)
        sys.stdout.flush()

    def stats(agent):
        print(
            f"\033[1m[tokens]\033[0m "
            f"in={agent.input_tokens} out={agent.output_tokens} "
            f"total={agent.total_tokens} cache_read={agent.cache_tokens}"
        )

    # -------- one conversational turn --------
    def chat(agent, user_input: str, history: list[BaseMessage] | None = None):
        """Run one turn; stream tokens; return the updated history."""
        history = list(history or [])
        print(f"\n\033[1;36mYou :\033[0m {user_input}")
        print(f"\033[1;32mMomo:\033[0m ", end="", flush=True)

        merged: AIMessageChunk | None = None
        usage: dict | None = None

        for evt in agent.run(messages=history, user_input=user_input):
            if evt.type is EventType.USER_MESSAGE:
                continue  # already echoed above

            if evt.type is EventType.ASSISTANT_THINK:
                sys.stdout.write(f"\033[90m{evt.payload.get('text', '')}\033[0m")

            elif evt.type is EventType.ASSISTANT_TEXT:
                sys.stdout.write(evt.payload.get("text", ""))

            elif evt.type is EventType.USAGE:
                usage = evt.payload

            elif evt.type is EventType.ERROR:
                print(f"\n\033[31mERROR:\033[0m {evt.payload.get('message')}")

            # accumulate the underlying chunk for history
            chunk = evt.payload.get("chunk")
            if isinstance(chunk, AIMessageChunk):
                merged = chunk if merged is None else merged + chunk

            sys.stdout.flush()

        print()  # newline after stream

        if merged is not None:
            history.append(HumanMessage(content=user_input))
            history.append(
                AIMessage(
                    content=merged.content,
                    additional_kwargs=merged.additional_kwargs,
                    tool_calls=merged.tool_calls,
                    invalid_tool_calls=merged.invalid_tool_calls,
                    usage_metadata=merged.usage_metadata,
                )
            )

        if usage:
            print(f"\033[90m[usage] {usage}\033[0m")

        return history

    # -------- boot --------
    agent = Agent()
    agent.compile_graph()

    # ============================================================
    print("=" * 64)
    print("TEST 1 — plain conversation (no tool calls)")
    print("=" * 64)
    hist = chat(agent, "Hello! Introduce yourself in one short sentence.")
    stats(agent)

    # ============================================================
    print("\n" + "=" * 64)
    print("TEST 2 — tool call (add)")
    print("=" * 64)
    hist = chat(agent, "What is 1337 + 42? Use the add tool.", history=hist)
    stats(agent)

    # ============================================================
    print("\n" + "=" * 64)
    print("TEST 3 — fresh conversation, multi-turn memory")
    print("=" * 64)
    hist = chat(agent, "My name is Aria.")
    hist = chat(agent, "What's my name?", history=hist)
    stats(agent)

    # ============================================================
    print("\n" + "=" * 64)
    print("TEST 4 — event-stream sanity check")
    print("=" * 64)
    n = sum(1 for _ in agent.run(messages=[], user_input="Say the word 'pong' only."))
    print(f"Streamed {n} events.")
    assert n > 0, "run() produced no events — check stream_mode='messages' wiring."
    print("OK.")
