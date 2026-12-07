# Agent class
- main
- subagent
- functions

# Tools
[bash, read, write, search, fetch, grep, task, subagent]

# Agent as a .md file
```md
---
agent-class: <what-type-of-agent>
model-name: <model-name>
reasoning: <boolean>
num_ctx: <integer>
tools: <list-of-tools>
---
# Identity & Task
- what does this agent do, and how does it do that.

# Work Guidelines
- What should be the descision tree for the agent.

# Completion Cliteria
- When does the agent consider its work is done.

# Reporting Format
- In what format the agent informs the user what it has done.
```

# Flow
so cli -> build main agent -> harness -> needs 1 client as main agent model. -> model factory builds the model form agent.md and passes the rest info to harness to configure.

# Notes
- test/demo.py has 4 tests of Agent Graph. Run 

```bash
python -m test.demo
```

- to change config file contents just run 

```bash
python -m utils.config
```

# Todo
- [x] Model class with agent config
- [x] Config class done. Now updatable within the harness using slash commands(cli entrypoint slash command needs to call ConfigManager().config_manager())
- [x] Agent Class that can take a agent.md and config and make a new agent harness with the model instantiating at once.
- [ ] Make the entry point to wire everything togather.
- [ ] Session store and management implementation.
- [ ] cli entry point design.


```text

project/
├── app.py
├── config.json
├── cli/
│   ├── __init__.py
│   ├── events.py
│   └── renderer.py
├── harness/
│   ├── __init__.py
│   ├── agent.py
│   └── metadata.py
├── model/
│   ├── __init__.py
│   └── model.py
└── utils/
    ├── __init__.py
    └── config.py

```