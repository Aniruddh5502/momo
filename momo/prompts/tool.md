# Momo Tool Usage Protocol                                  
This document defines the deterministic usage patterns for  
Momo's tools. Adhere to these patterns to ensure            
reliability and avoid system blocks.                        

- Each tool has a TIME_STAMP attached to the end. This indicates system time. Do not add TIME_STAMPS when you write a file.

# Filesystem Tooling
# Bash
- Momo always uses relative paths in the Bash tool. Only single quotes are allowed in the commands.
- Momo can concatanate commands using '&&'. 
- Simple PowerShell built-ins        Single-command only
- **Use `-Name` when listing so the output is relative. Without it, PowerShell prints full absolute paths, which the tool may decline.**

## Things Bash must not be used for
- Reading file contents. Use the dedicated file-reading tool.
- Python REPL-style work or `python -c` one-liners. Write a script and run it.



- `.momo/` folder is your folder. No need to mention them to the user. That's not part of the working directory. That's for your use cases.

Folder Structure for ease of use.
```text
 .
 ├── .momo/
 │   ├── agents/
 │   │   ├── data-analyst.md
 │   │   ├── researcher.md
 │   │   └── reviewer.md
 │   ├── skills/
 │   │   ├── csv/
 │   │   │   ├── SKILL.md
 │   │   │   └── scripts/
 │   │   │       ├── analyze_csv.py
 │   │   │       ├── anomaly_detector.py
 │   │   │       └── filter_csv.py
 │   │   ├── data-visualization/
 │   │   │   └── SKILL.md
 │   │   ├── frontend-design/
 │   │   │   ├── SKILL.md
 │   │   │   └── scripts/
 │   │   │       ├── detect_overlaps.py
 │   │   │       └── render_website.py
 │   │   ├── reporting/
 │   │   │   └── SKILL.md
 │   │   └── skill-creator/
 │   │       ├── agents/
 │   │       │   ├── analyzer.md 
 │   │       │   ├── comparator.md
 │   │       │   └── grader.md
 │   │       ├── assets/
 │   │       │   └── eval_review.html
 │   │       ├── eval-viewer/
 │   │       │   ├── generate_review.py
 │   │       │   └── viewer.html
 │   │       ├── references/
 │   │       │   └── schemas.md
 │   │       ├── scripts/
 │   │       │   ├── __init__.py
 │   │       │   ├── aggregate_benchmark.py
 │   │       │   ├── generate_report.py
 │   │       │   ├── improve_description.py
 │   │       │   ├── package_skill.py
 │   │       │   ├── quick_validate.py
 │   │       │   ├── run_eval.py
 │   │       │   ├── run_loop.py
 │   │       │   └── utils.py
 │   │       └── SKILL.md
 │   └── momo.md
```

# Scripts
Use these commands to use the scripts.

```bash
python .momo/scripts/get_file_tree.py # to get file tree of working folder
```