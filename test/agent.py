from typing import Annotated, Sequence, TypedDict
from dotenv import load_dotenv
from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.tools import tool
from langgraph.graph.message import add_messages
from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown

con = Console()

# local import 
from model.model import ModelFactory
from utils.token_counter import Compactor, estimate_tokens, message_text, real_token_counts, split_inline_think
from cli.events import Event, EventType
from utils.config import ConfigManager

# loading env variables
load_dotenv()

# defining agentstate
class AgentState(TypedDict):
    messages    :   Annotated[Sequence[BaseMessage], add_messages]
    summary     :   str
    ctx_length  :   int


@tool
def add(a:float, b:float)->float:
    """Adds two numbers
    Args:
        a : float = first number
        b : float = second number 
    """
    return a + b

tools = [add]

# global variables
config_manager = ConfigManager()
config = config_manager.get_config()

num_ctx = config.get("main").get("num_ctx")

input_tokens = 0
cache_tokens = 0


# graphs nodes
def reasoning(state:AgentState)->AgentState:
    
    # stream the messages so that progress can be reported
    # then return one complete AIMessage for final viewing
    
    model_factory = ModelFactory(agent_name="main")
    model = model_factory.build(tools=tools)
    
    system_prompt = SystemMessage(content="You are Momo. You are a helpfull ai agent.")

    merged_response = ''
    final_meta:dict = {}
    streamed = 0
    for chunk in model.stream([system_prompt]+state["messages"]):
        merged_response = chunk if merged_response is None else merged_response + chunk
        meta = getattr(chunk, "response")
        
        # getting usages data
        if chunk.usages_metadata:
            cache_tokens = chunk.usages_metadata.get("input_token_details").get("cache_read")
            input_tokens = chunk.usages_metadata.get("input_tokens")
        


if __name__=="__main__":
    user_message = HumanMessage(content="Hi there")
    system_instruction = SystemMessage(content="You are a helpfull AI assistant")
    from utils.config import ConfigManager
    config_instance = ConfigManager()
    config = config_instance.get_config()
    
    model_factory = ModelFactory(agent_name="main")
    model = model_factory.build()
    try:
        messages = []
        messages.append(system_instruction)
        while True:
            user_input = HumanMessage(content=input(" ❱ "))
            reasoning_content = ""
            message_content   = ""
            max_token = config["main"]["num_ctx"] if config["main"]["num_ctx"] else 1000
            messages.append(user_input)
            in_reasoning = False
            for chunk in model.stream(messages):
                
                con.print(chunk)
                continue
                
                # getting reasoning content
                if chunk.additional_kwargs.get("reasoning_content"):
                    reasoning_content += chunk.additional_kwargs["reasoning_content"]
                    con.print(f"[dim]{chunk.additional_kwargs["reasoning_content"]}[/]", end="")
                    in_reasoning = True
                
                # message_content
                if chunk.content:
                    if in_reasoning:
                        con.print("")
                        in_reasoning = False
                        con.print("[bold white]⏺[/]  ", end="")
                    message_content += chunk.content
                    con.print(f"[white]{chunk.content}[/]", end="")
                
                
                # getting token usages details
                if chunk.usage_metadata:
                    cache_read = chunk.usage_metadata["input_token_details"]["cache_read"]
                    input_token = chunk.usage_metadata.get("input_tokens")
                    total_token = chunk.usage_metadata["total_tokens"]
                    
                    
                    con.print("")
                    con.print(f"[dim]ctx {total_token/max_token * 100:.2f}% cache hit: {cache_read} | {cache_read/input_token * 100:.2f}%")
                
                    print("\n")
            messages.append(AIMessage(
                content=message_content,
                additional_kwargs={
                    "reasoning_content":reasoning_content,
                },
            ))
                
    except KeyboardInterrupt:
        print("")
        con.print("[dim] Exiting... [/]")        
        
        