# events.py
from __future__ import annotations
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

class EventType(str, Enum):
    USER_MESSAGE     = "user_message"
    ASSISTANT_TEXT   = "assistant_text"
    ASSISTANT_THINK  = "assistant_think"
    SUBAGENT_START   = "subagent_start"
    TOOL_CALL        = "tool_call"
    COMPACTION       = "compaction"
    USAGE            = "usage"
    ERROR            = "error"
    TURN_END         = "turn_end"

@dataclass
class Event:
    type: EventType
    payload: dict[str, Any]
    agent: str = ""                                          # agent that produced it
    node: str = ""                                           # node that produced it  ← NEW
    session_id: str = ""
    seq: int = 0
    ts: float = field(default_factory=time.time)             # ← time of emission