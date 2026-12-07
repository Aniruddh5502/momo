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

(.env) ┌╴ ~/Desktop/code/agent
└╴ ❱  python .momo/scripts/get_file_tree.py
├── .sessions
│   ├── 34dc633cae81.json
│   ├── 34dc633cae81.meta.json
│   ├── 3c47a13bc5dd.json
│   ├── 3c47a13bc5dd.meta.json
│   ├── 488075ab67b6.json
│   ├── 488075ab67b6.meta.json
│   ├── 54e3bf648ad0.json
│   ├── 54e3bf648ad0.meta.json
│   ├── 57734307863d.json
│   ├── 57734307863d.meta.json
│   ├── 5a8632c46d68.json
│   ├── 5a8632c46d68.meta.json
│   ├── 7d00bcd56a10.json
│   ├── 7d00bcd56a10.meta.json
│   ├── a429b595ccf2.json
│   ├── a429b595ccf2.meta.json
│   ├── b515d2126b45.json
│   ├── b515d2126b45.meta.json
│   ├── bf3a03b9c3f7.json
│   ├── bf3a03b9c3f7.meta.json
│   ├── c2f4c00c9ead.json
│   ├── c2f4c00c9ead.meta.json
│   ├── caacd9630cc6.json
│   ├── caacd9630cc6.meta.json
│   ├── db2df4ef41d9.json
│   ├── db2df4ef41d9.meta.json
│   ├── e60536c79379.json
│   ├── e60536c79379.meta.json
│   ├── ea1626092af1.json
│   └── ea1626092af1.meta.json
├── cli
│   ├── animation.py
│   ├── commands.py
│   ├── events.py
│   ├── renderer.py
│   └── start_page.py
├── harness
│   ├── agents
│   │   └── main.md
│   ├── momo
│   │   ├── skills
│   │   ├── system
│   │   └── momo.md
│   ├── agent.py
│   ├── compactor.py
│   ├── harness.py
│   └── metadata.py
├── model
│   └── model.py
├── momobot.egg-info
│   ├── dependency_links.txt
│   ├── entry_points.txt
│   ├── PKG-INFO
│   ├── requires.txt
│   ├── SOURCES.txt
│   └── top_level.txt
├── store
│   └── session.py
├── test
│   ├── __init__.py
│   ├── agent.py
│   └── demo.py
├── tools
│   ├── context.py
│   └── tools.py
├── utils
│   ├── __init__.py
│   └── config.py
├── .env
├── .gitignore
├── app.py
├── config.json
├── pyproject.toml
├── README.md
└── requirements.txt
```