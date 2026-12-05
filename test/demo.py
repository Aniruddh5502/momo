import time
from typing import Annotated, Sequence, TypedDict, Iterator
from dotenv import load_dotenv
from langchain_core.messages import (
    BaseMessage, HumanMessage, AIMessage, AIMessageChunk, SystemMessage, ToolMessage
)
from langchain_core.tools import tool, BaseTool
from langgraph.graph.message import add_messages, RemoveMessage
from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from pydantic import ValidationError

from utils.config import ConfigManager
from model.model import ModelFactory
from cli.events import Event, EventType
from harness.metadata import AIMessageProcessor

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
    compaction: dict | None        # set only by a COMPACT node that compacted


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
        tools: list[BaseTool] = tools,
    ):
        self.agent = agent_type
        self.config_manager = config_manager
        self.tools = tools

        self.tools = tools
        self._tool_map: dict[str, BaseTool] = {t.name: t for t in tools}
        
        self.max_iteration          = 20
        self.steps_per_iteration    = 3
        self.recursion_slack        = 20
         
        self.config                 = config_manager.get_config()
        self.model_factory          = model_factory
        self.model                  = model_factory.build(tools=self.tools)
        self.ai_message_processor   = AIMessageProcessor(agent=self.agent)

        # token tracking
        self.input_tokens           = 0
        self.output_tokens          = 0
        self.total_tokens           = 0
        self.cache_tokens           = 0

        self.graph                  = None

    def compile_graph(self):
        """Compile the graph."""

        def compaction(state: AgentState)->AgentState:
            """Track context size and compact if needed."""

            if self.total_tokens > self.config.get(self.agent).get("num_ctx")-5000:
                print("Which means we do compaction")
                summary = ""
                return {"summary":summary}
            

        def reasoning(state: AgentState) -> AgentState:
            """Model call: stream chunks, merge them, return one AIMessage."""
            system_prompt = SystemMessage(content="You are Momo, a helpful AI agent")

            merged: AIMessageChunk | None = None
            stream = 0
            final_meta:dict = {}
            
            for chunk in self.model.stream([system_prompt] + list(state["messages"])):
                merged = chunk if merged is None else merged + chunk
                
                if chunk.additional_kwargs.get("reasoning_content"):
                    stream += 1
                
                if chunk.content:
                    stream += 1

                # if metadata hasn't arrived then continue
                meta = self.ai_message_processor.process_chunk(agent=self.agent, chunk=chunk)
                if meta is None:
                    continue
                self.input_tokens   = meta["input_tokens"]
                self.output_tokens  = meta["output_tokens"]
                self.cache_tokens   = meta["cache_read"]
                self.total_tokens   = meta["total_tokens"]
                
            if merged is None:
                return {"messages": [AIMessage(content="")]}


            final = AIMessage(
                content=merged.content,
                additional_kwargs=merged.additional_kwargs,  # reasoning_content etc.
                response_metadata=merged.response_metadata,
                tool_calls=merged.tool_calls,                # <-- critical for ToolNode
                invalid_tool_calls=merged.invalid_tool_calls,
                usage_metadata=merged.usage_metadata,
                id=merged.id,
            )
            return {"messages": [final]}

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
            last_message = state["messages"][-1]
            if not getattr(last_message, "tool_calls", None):
                return "end"
            return "continue"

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
            },
        )
        graph.add_edge("tool_node", "reasoning")

        self.graph = graph.compile()

    def run(self, messages: list[BaseMessage], user_input: str) -> Iterator[Event]:
        """Append the user message, stream the graph, yield Events per token."""
        if self.graph is None:
            self.compile_graph()

        self.messages = list(messages) + [HumanMessage(content=user_input)]
        
        # yielding user message
        yield Event(type=EventType.USER_MESSAGE, payload={"text":user_input})

        state:AgentState ={
            "messages":self.messages,
            "iterations":0,
            "malformed":0,
            "retry":False,
            "stop_reason":None,
            "compaction":None,
        }
        
        config = {"recursion_limit": self.steps_per_iteration * self.max_iteration + self.recursion_slack}
        for chunk in self.graph.stream(state, config=config ,stream_mode="updates"):
            
            # here we create all the events from the AgentGraph
            for node, update in chunk.items():
                if not update:
                    continue
                if "messages" in update:
                    self.messages = update["messages"]
                for event in self.events_for(self.agent, node, update):
                    yield event
        
        # yielding Turn End Event
        yield Event(type=EventType.TURN_END,
                    agent=self.agent,
                    payload={},
                    session_id="stud")
    
    def events_for(self,agent:str, node:str, update:dict)->Iterator[Event]:
        
        if node=="compact":
            summary = update.get("summary")
            if summary:
                yield Event(agent=agent, type=EventType.COMPACTION, payload={"summary":summary})
            return
        
        
        # This one is not done yet. check again
        if node == "reasoning":
            msgs = update.get("messages") or []
            if not msgs:
                return
            msg = msgs[-1]
            if not isinstance(msg, AIMessage):
                return

            ak   = msg.additional_kwargs or {}
            think = ak.get("reasoning_content", "") or ""
            text  = msg.content if isinstance(msg.content, str) else ""

            if think:
                yield Event(agent=agent, type=EventType.ASSISTANT_THINK, payload={"text": think})

            # Emit a "chunk" alongside the text so the harness can accumulate history.
            # (See caveat below — this is a shim, not real token streaming.)
            yield Event(agent=agent,
                        type=EventType.ASSISTANT_TEXT, 
                        payload={
                            "text": text,
                            "chunk": AIMessageChunk(
                                content=msg.content,
                                additional_kwargs=msg.additional_kwargs,
                                response_metadata=msg.response_metadata,
                                tool_calls=msg.tool_calls,
                                invalid_tool_calls=msg.invalid_tool_calls,
                                usage_metadata=msg.usage_metadata,
                                id=msg.id,
                            ),
                        })
            return
        
        if node == "tool_node":
            for m in update.get("messages") or []:
                if not isinstance(m, ToolMessage):
                    continue

                name = m.name or ""
                args = (m.additional_kwargs or {}).get("_tool_args", {})
                text = m.content if isinstance(m.content, str) else str(m.content or "")
                is_error = getattr(m, "status", None) == "error"

                yield Event(
                    agent=agent,
                    type=EventType.TOOL_CALL,
                    payload={
                        "call_id":    m.tool_call_id,
                        "name":       name,
                        "args":       args,
                        "content":    text[:DISPLAY_MAX_CHARS],
                        "truncated":  len(text) > DISPLAY_MAX_CHARS,
                        "full_length": len(text),
                        "is_error":   is_error,
                    },
                )
            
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