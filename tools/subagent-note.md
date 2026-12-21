# SUBAGENT Configuration
- Subagent should only be driven from .momo/agents/agent-name.md file
- Subagent only is built from the tools the agent-name.md file lists
- Subagent will have distinct color which will be added to the renders it produces.

# SUBAGENT FILE
Format
```markdown
---
name: agent_name e.g.: paper-reviewer
description: Use this agent to review papers
tools: [Write, Read, Bash, Search, Fetch]
color: "#FFFFFF"
---
# IDENTITY
# WORKFLOW
# CONSTRAINTS
# SCRIPTS & USAGES
# SUCCESS CRITERIA
```

# TOOL CALLING

```python
# get agents list
# dynamically list the agents for literal in the description 
# so that the main agent can figure out which agent to call based of the name
# they use
project_root = Path.cwd()
agents_dir = project_root / ".momo" / "agents" 
agents = agents_dir.rglob("*.md")

# make the names list
agents_list_str = ""
for item in agents:
    agents_list_str += f""" "{item}" """

@tool
def Subagent(agent:str="default",prompt:str, new_session:bool=False)->str:
    f"""
    Args:
        agent: [{agents_list_str}]
        prompt: The prompt main agent gives to the subagent
        new_session: If this a new session or not. If new session then use new_session=True. False is default.
    """
    # psudocode
    
    return agents_final_response

```