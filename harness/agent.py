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
import json, time
from typing import TypedDict
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    ToolMessage,
    SystemMessage,
)
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from agent.model.model import config

# local imported
from agent.cli.events import Event, EventType

MAX_MALFORMED       =   3
DISPLAY_MAX_CHARS   =   1000
STEPS_PER_ITERATION =   3
RECURSION_SLACK     =   20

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
from a .md file. So take the controls from config.json and override
them with controls from agent.md if the clash
"""
class Agent:
    def __init__(self,
                 agent_file_name:str,
                 )