"""
This file contains the agent sdk class
   cli
    |
  Input---<----------<--|
    |-----<-----|       |
compaction      |       |
    |         Tools     |
reasoning       |       |
    |----->-----|       |
    |---->------------>-|
  <Exit>

# Event based UI updates
# I think I need a engine that can generate events from messages
# and those events goes to the UI to show to the user.
# Event Handler that generates rendering updates from message types.

This is the plan
Also Session storing and loading so we need to keep same converter inverter 
for saving the messages to db and load them into UI.

"""
import json, time, frontmatter
from typing import TypedDict
from pathlib import Path
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    ToolMessage,
    SystemMessage,
)
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from rich.console import Console
from rich.markdown import Markdown

from model.model import ModelFactory
# local import
from harness.compactor import Compactor, estimate_tokens, message_text, real_token_counts, split_inline_think
# from cli.events import Event, EventType

con = Console()

MAX_MALFORMED       =   3
DISPLAY_MAX_CHARS   =   1000
STEPS_PER_ITERATION =   3
RECURSION_SLACK     =   20

# Paths for reuse
PROJECT_ROOT    =   Path(__file__).parents[1]
AGENT_DIR       =   PROJECT_ROOT / "harness" / "agents"

class AgentState(TypedDict):
    messages:list[BaseMessage]
    iterations:int
    malformed:int
    retry:bool
    stop_reason:str|None
    compaction:dict|None
    summary:str=""
"""
This agent will be the class which will be able to create a agent
from a .md file. Config and agent.md's parameters are kept seperate.

So basically using this class we will be able to call a Agent with all 
settings static or changing any settings from the harness cli entrypoint
and will be able to get all answers and tools execution from here. As all 
the tools and system prompts are normally selected from here while building 
the agent.

But I suppose building the agent per message is time consuming. So its better
to just use a single agent
"""

## Graph Functions
def reasoning_node(state:AgentState)->AgentState:
    


class Agent:
    def __init__(self,
                 config:dict|None=None,
                 tools:list[BaseTool]|None=None,
                 compactor:Compactor|None=None,
                 agent_file_name:str="main",
                 )->None:
        self.config = config
        self.tools  = tools
        self.compactor = compactor
        self.agent_file_name = agent_file_name
        
        # okay now we shall read the agent file and get the variables 
        # from that. to change config if anything needs to be changed
    
    def _get_agent_data(self)->dict:
        
        # the agent file
        self.agent_file_name
        # agents file path
        agent_md = AGENT_DIR / f"{self.agent_file_name}.md"
        
        # let's try to read it
        with open(agent_md, 'r', encoding='utf-8') as file:
            post = frontmatter.load(file)
            agent_content = {
                "name":post.get("name"),
                "tools":post.get("tools"),
                "color":post.get("color"),
                "description":post.get("description"),
                "content":post.content
            }
        
        self.name           = agent_content["name"]
        self.tools          = agent_content["tools"]    # list type
        self.color          = agent_content["color"]
        self.description    = agent_content["description"]
        self.content        = agent_content["content"]
        
        ## Now we use these settings and build our harness
        # And also use these settings to call the model from ModelFactory.

        return {
            "name":self.name,
            "tools":self.tools,
            "color":self.color,
            "description":self.description,
            "content":self.content
        }
        
        
class Momo:
    def __init__(self, name):
        self.name = name
    
    def graph(self):
        
        def compaction(state:AgentState)->AgentState:
            pass
        
        def reasoning(state:AgentState)->AgentState:
            pass
        
        
        
if __name__=="__main__":
    agent = Agent(agent_file_name="main")
    agent._get_agent_data()