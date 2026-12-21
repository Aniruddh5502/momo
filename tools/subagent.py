import frontmatter
from pathlib import Path
from harness.agent import Agent
from model.model import ModelFactory
from harness.harness import Harness
from store.session import SessionStore
from tools.context import ToolContext
from cli.animation import ThinkingAnimation
from tools.tools import get_system_tools

#from tools.context import ToolContext
from langchain_core.tools import tool

# DECLARATIVES
PROJECT_ROOT    =   Path(__file__).parent.parent # For test purposes
AGENTS_DIR      =   PROJECT_ROOT / ".momo" / "agents"
ANIMATION       =   ThinkingAnimation()

@tool
def Subagent(name:str, prompt:str, new_session:bool=False)->dict:
    """This is the subagent tool.
    Args:
        name: name of the subagent you want to call e.g. "paper-reviewer", "researcher" or if anything else is listed as agent file in .momo/agents/agent-name.md
        prompt: the prompt you want to give to the subagent
        new_session: if you want to start a new session. Default is False
    """
    agent_spec = {}
    # first we shall take the name and parse the
    try:
        agent_md = AGENTS_DIR / f"{name}.md"
    except Exception as e:
        return f"{name} Agent not found in {AGENTS_DIR}. Please check and verify"
    
    # if we get the agent file then we need to parse the contents
    try:
        with open(agent_md, 'r', encoding='utf-8') as file:
            post = frontmatter.load(file)
        
        # now I should build the tools list
        wanted = post.get("tools") or []
        if not isinstance(wanted, list):
            raise ValueError(f"'tools' must be a list in {agent_md}, got {type(post.get("tools"))}")
        
        
        # and also if new_session is false then we need to load the
        # last session from the agent file [session_1, session_2] 
        # oldest to latest as they will be appended [max 2 sessions idk man]
        # in this format
        # [{session_id: "xxxxxxxx", title:"session title"},] list[dict]
        if not new_session:
            sessions = list(post.get("sessions"))
    
    except Exception as e:
        return f"Error Occured while reading the file: {e}"
    
    # considering no error occured till now
    # Making an instance of the Subagent and running it with the 
    # users prompt [I think I need to add a session somewhere]
    
    # ======================================================================
    # SESSION
    # ======================================================================
    # okay if new_session=True create new session
    store  = SessionStore()
    if new_session:
        session = store.create(agent_type=name, project_root=PROJECT_ROOT)
    
    
    
    # ======================================================================
    # TOOLS
    # ======================================================================
    ctx = ToolContext(
        project_root=PROJECT_ROOT,
        confirm=True,       # adding the permission to run commands
    )
    # get_system_tools(ctx) returns the tools list total
    # get system tool only sends Write, Read, Bash, Search, Fetch
    # Subagent will be seperately added to the main agent
    available = {t.name: t for t in get_system_tools(ctx=ctx)}
    missing = [n for n in wanted if n not in available]
    if missing:
        raise ValueError(f"Agent {name} wants tools {missing} but only {sorted(available)} are available")
    
    tools           =   [available[n] for n in wanted]
    system_prompt   =   post.content
    
    try:
        # we shall now build the agent
        factory = ModelFactory(agent_name=name)
        agent = Agent(
            agent_type=name,
            model_factory=factory,
            system_prompt=post.content,
            tools=tools,
            on_progress=ANIMATION.add_tokens,
        )
        agent.compile_graph()
    except Exception as e:
        print(f"ERROR Occured: {e}")
    
    # now the agent building is done.
    # we will run turn with it.

if __name__=="__main__":
    tool_result = Subagent.invoke({"name":"researcher","prompt":"hi there","new_session":"False"})
    print(f"\n\nThis is the tool returned:\n{tool_result}")
    