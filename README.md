# MOMO
## Introduction
This is what I would call harness, above one layer. It manages several agents, and each agent class has its the loop but idfferent instructions set and tools set. The Tools section indicates the whole set of tools. The main agent has only 2 tools Read & Bash. I didn't think I need any more. I just added the Write tool as the model was finding it hard to use the Bash tool to Write files. It can do most of the other things.


# Tools
[Bash, Read, Write, Search*, Fetch*, Grep*, Subagent*]
*Tools are not imeplemented yet.


# Agent class
- main
- subagent
- functions
To add new agents add file in harness/agents/<agent-name>.md

# Agent as a .md file
```md
---
name: <agent-name>
tools: list of tools you want to give it eg. [Bash, Write]
color: color you want to distinguish the agent with eg."#cb5b1f" 
description: This is a optional description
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

### Settings menu (`/config`)

`/config` (or `python -m utils.config`) opens a keyboard-only settings screen built from `config.json` at every open. Nothing in the menu is hard-coded, so adding or removing a section or key in `config.json` changes the menu by itself.

| Key | Action |
|---|---|
| ↑ / ↓, PageUp / PageDown, Home / End | move |
| Enter | toggle a true/false value, take the next choice, or open the inline editor |
| ← / → | previous / next choice (flips a toggle) |
| type | filter by setting name or description |
| Esc | clear the filter, or close the menu when no filter is set |
| Ctrl+C | close |

While editing: Enter saves, Esc cancels, ← → Home End move the cursor. Every change is written to `config.json` immediately, and the agent is rebuilt with the new values.

How `config.json` maps to the menu:
- each top-level object (`main`, `researcher`, `harness`, ...) is a group; each key inside it is a setting
- the editor depends on the value type: `true/false` toggles, numbers and text use an inline editor, lists/objects/null use a JSON editor
- top-level keys with plain values are listed under `general`
- keys starting with `_` are metadata, never shown as groups:

```json
"_options":      { "provider": ["openrouter", "unsloth", "ollama"] },
"_descriptions": { "num_ctx": "Context window size in tokens" }
```

`_options` makes a key a choice (Enter/arrows cycle through the list). `_descriptions` adds a help line under the menu. Each can use the plain key (applies to every section that has it) or `section.key` (applies to one setting only).

## Todo
- [x] Model class with agent config
- [x] Config class done. Now updatable within the harness using slash commands(cli entrypoint slash command needs to call ConfigManager().config_manager())
- [x] Agent Class that can take a agent.md and config and make a new agent harness with the model instantiating at once.
- [x] Make the entry point to wire everything togather.
- [x] Session store and management implementation.
- [x] cli entry point design.


```text

(.env) ┌╴ ~/Desktop/code/agent
└╴ ❱  python .momo/scripts/get_file_tree.py
├── .sessions/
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
├── momobot.egg-info/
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

## .Env filling
- Provide the Unsloth API KEY to connect it to local inference engine.
- Only Unsloth is supported for now.[I don't need any other currently. Working with local models]

## Installation Guide and Usages
### Installation
```bash
cd momo
pip install -e .
```
### Running
```bash
momobot
```


## Slash Commands

1. /help        Get the list of commands and for what they are used.
2.  /config      To edit the config setttings of the harness.
3.  /exit        Exit the Harness
4.  /clear       Clear the Current sessions messages list.
5.  /new         Save the previous and start a new settion.
6.  /status      Show agent configuration
7.  /title       Show or set title of a session.
8.  /sessions    List the previous sessions.
9.  /session     Show current session details
10. /resume      Resume some session /resume [session id]
11. /compact     Manual compact. Auto compat happens at 75% context.