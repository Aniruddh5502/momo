"""
Momo's system tools: Bash, Write, Read, Edit, Search, Fetch, View.

Bash now runs commands through Git Bash on Windows (bash.exe from Git for Windows).
Elsewhere it uses the system bash.

# Will Implement
- Tool execution permission gate.
- Tool output token limit.
- Hand Tested tools.
- Agent["Researcher", "Tester"]
"""

import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from langchain_community.tools import DuckDuckGoSearchResults
from langchain_core.tools import tool

from tools.context import ToolContext

IS_WINDOWS = sys.platform == "win32"

# Whole words only. rm / rmdir / unlink and "python -c" / "py -c" need approval.
NEEDS_APPROVAL = re.compile(
    r"\b(rm|rmdir|unlink)\b|\bpy(?:thon3?)?\s+-c\b",
    re.IGNORECASE,
)

PROTECTED_PROMPTS = ("soul.md", "tool.md", "user.md")

# Absolute-path detector.
# - Drive paths (C:\x, C:/x) and UNC paths (\\server\share) are always absolute.
# - Rooted paths (/etc, /c/Users) need exactly one leading separator, so URLs like https://x
#   are ignored, and at least two characters after it, so flags like -l are ignored.
_DRIVE_OR_UNC = r"""[A-Za-z]:[\\/][^\s'"]*|\\\\[^\s'"]+"""
_ROOTED = r"""[/\\](?![/\\])[^\s'"]{2,}"""
ABSOLUTE_PATH = re.compile(
    r"(?:^|(?<=[\s'\"=:(]))(?:" + _DRIVE_OR_UNC + "|" + _ROOTED + ")"
)


@lru_cache(maxsize=1)
def _find_git_bash() -> str | None:
    """Locate Git Bash (bash.exe from Git for Windows). Returns None if it is not installed."""
    if not IS_WINDOWS:
        return shutil.which("bash") or "/bin/bash"

    # 1. Explicit override.
    override = os.environ.get("GIT_BASH_PATH")
    if override and Path(override).is_file():
        return override

    # 2. Derive it from git.exe. Git is usually at ...\Git\cmd\git.exe, so bash is at ...\Git\bin\bash.exe.
    #    This avoids picking up the WSL launcher at C:\Windows\System32\bash.exe.
    git = shutil.which("git")
    if git:
        root = Path(git).resolve().parent.parent
        for candidate in (root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe"):
            if candidate.is_file():
                return str(candidate)

    # 3. Common install locations.
    roots = [
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("LOCALAPPDATA") and os.path.join(os.environ["LOCALAPPDATA"], "Programs"),
    ]
    for base in filter(None, roots):
        candidate = Path(base) / "Git" / "bin" / "bash.exe"
        if candidate.is_file():
            return str(candidate)

    return None


def _run(command: str, cwd, timeout: int) -> subprocess.CompletedProcess:
    bash = _find_git_bash()
    if bash is None:
        raise FileNotFoundError(
            "Git Bash was not found. Install Git for Windows or set GIT_BASH_PATH "
            "to the full path of bash.exe."
        )
    return subprocess.run(
        [bash, "-c", command],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        stdin=subprocess.DEVNULL,
    )


def get_system_tools(ctx: ToolContext):
    @tool
    def Bash(command: str, timeout: int = 30) -> str:
        """Executes a bash command in the project root using Git Bash.
        Example Commands
        - mkdir -p tests/assisted_nn         Creates directories
        - pwd                                Shows current working dir
        - test -e path/to/file               Path existence check
        - cat file.txt                       Read file contents
        - ls -1                              List names (relative)
        - rm -rf path                        Delete items (needs approval)
        Use relative paths. The working directory is already the project root.
        Args:
            command: The bash command to execute.
            timeout: in seconds.
        """
        try:
            match = ABSOLUTE_PATH.search(command)
            if match:
                return f"""<WARNING>
            Command contains an absolute path ({match.group(0)!r}) and has been declined.
            Momo must use relative paths. The working directory is already the project root,
            so drop any `cd` and write paths relative to it, e.g. `ls tests/assisted_nn`.</WARNING>"""

            if NEEDS_APPROVAL.search(command):
                if ctx.confirm is None or not ctx.confirm(command):
                    return """<WARNING>User has Declined to run this command. You must stop running commands like this and consult with the user</WARNING>
                """

            try:
                result = _run(command, ctx.project_root, timeout)
            except subprocess.TimeoutExpired:
                return f"Error: Command timed out after {timeout} seconds."
            except FileNotFoundError as e:
                return f"Error: {e}"
            except Exception as e:
                return f"Error executing command: {e}"

            output = (result.stdout or "").lstrip("\ufeff")
            error = (result.stderr or "").strip()

            if result.returncode != 0 and not error:
                error = f"Exit code {result.returncode}"

            if result.returncode == 0 and output == "":
                return f"Return Code: {result.returncode}"

            if error and not output:
                return f"Error: {error}"

            if output == "" and result.returncode != 0:
                output = "No output generated"

            return f"Output:\n{output}\n\nErrors:\n{error}" if error else str(output)

        except Exception as e:
            return f"Exception Occured: {e}"

    @tool
    def Write(filePath: str, content: str) -> str:
        """Writes content to a file in the project root. Overwrites if exists.

        Args:
            filePath: Path to the file relative to project root.
            content: The text content to write.
        """
        try:
            full_path = (ctx.project_root / filePath).resolve()

            # Block whole-file writes to the system prompt files. Compare resolved paths,
            # so forward/back slashes, "..", and symlinks can't get around the check.
            protected = {(ctx.project_root / ".momo" / "prompts" / name).resolve() for name in PROTECTED_PROMPTS}
            if full_path in protected:
                return """
You are not allowed to fully write/overwrite this file.
You should only use the edit tool to edit small sections at a time."""

            # Security check: prevent writing outside project root
            if not full_path.is_relative_to(ctx.project_root.resolve()):
                return "Error: Access denied. Cannot write outside project root."

            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content, encoding="utf-8")
            return f"Successfully wrote to {filePath}"
        except Exception as e:
            return f"Error writing file: {str(e)}"

    @tool
    def Read(filePath: str, start: int = 0, end: int = 500) -> str:
        """reading files with line specification.
        Args:
            filePath: relative path to the file you want to read | No default value
            start: from where you want to start reading. | Default value = 0
            end: to which line the tool should read. | Default value = 500
            - to read a file till the end, use end=-1
                Supported file types: .md, .txt, .py, .cpp, .c, .html, .css.
                Other extensions are rejected. Use a Python script to inspect the
                metadata of other file types instead.
        """
        try:
            full_path = (ctx.project_root / filePath).resolve()

            # Security check: Ensure the file is actually inside the project root
            if not full_path.is_relative_to(ctx.project_root.resolve()):
                return f"Error: Access denied. Path {filePath} is outside the project root."

            if not full_path.exists():
                return f"Error: File {filePath} not found."
            if not full_path.is_file():
                return f"Error: {filePath} is not a file."

            ALLOWED_SUFFIXES = [".md", ".txt", ".py", ".cpp", ".c", ".html", ".css", ".js", ".tex", ".bib"]
            ALLOWED_NAMES = [".gitignore", ".env.example"]

            if (full_path.suffix.lower() not in ALLOWED_SUFFIXES
                    and full_path.name.lower() not in ALLOWED_NAMES):
                return f"""ERROR: You are not allowed to read {full_path.suffixes} file(file)
You should use python scripts to analyze the metadata of these files."""

            content = full_path.read_text(encoding="utf-8")
            if content == "":
                return "File Is Empty."

            lines = content.splitlines(keepends=True)
            total = len(lines)

            # Normalize
            if start < 0:
                start = 0
            if end == -1 or end > total:
                end = total
            if end <= start:
                return f"Error: end ({end}) must be greater than start ({start})."

            selected = lines[start:end]
            body = "".join(selected)

            # Helpful header so the agent knows whether truncation occurred
            header = f"[Showing lines {start+1}-{min(end, total)} of {total}]\nFile Content:\n"
            return header + body

        except Exception as e:
            return f"Error reading file: {str(e)}"

    @tool
    def Edit(path: str, old_str: str, new_str: str) -> str:
        """
        Edit a specific string in a file without rewriting the whole file.
        The old_str must appear EXACTLY once in the file.

        Args:
            path: File path relative to workspace (e.g. 'src/main.py')
            old_str: Exact text to find - must appear exactly once, whitespace and indentation must match
            new_str: Replacement text
        """
        try:
            full_path = Path(ctx.project_root) / path
            if not full_path.exists():
                return f"Error: File not found at {full_path}"

            content = full_path.read_text(encoding="utf-8")

            count = content.count(old_str)
            if count == 0:
                return f"Error: old_str not found in {path}."
            if count > 1:
                return f"Error: old_str found {count} times in {path}. Please provide more context to make it unique."

            new_content = content.replace(old_str, new_str)
            full_path.write_text(new_content, encoding="utf-8")

            return f"Successfully updated {path}."
        except Exception as e:
            return f"Error during edit: {str(e)}"

    @tool
    def Search(query: str, num_results: int = 5) -> str:
        """
        Searches the query on Internet. Shows first lines.
        Args:
            query: (str type) The query you want to search
            num_results: (int type) Number of results listed. (default=5)
        """
        search = DuckDuckGoSearchResults(
            output_format="json",
            num_results=num_results,
            region="us-en",
        )

        max_trial = 4
        raw = None
        for _ in range(max_trial):
            try:
                raw = search.invoke(query)
                break
            except Exception as e:
                return f"Error Occured: {e}"
        try:
            items = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            return f"Search returned unparseable result: {raw[:200]}"

        if not items:
            return "No search results found."

        result = ""
        for result_num, item in enumerate(items):
            result += (
                f"Result No: {result_num}\n"
                f"Data  :   {item.get('snippet', '')}\n"
                f"Title :   {item.get('title', '')}\n"
                f"Link  :   {item.get('link', '')}\n\n"
            )
        return result.strip()

    @tool
    def Fetch(url: str, max_chars: int = 15000) -> str:
        """
        Fetches the full text content of a web page. Use this AFTER Search returns
        relevant URLs, to read the full article/page content.
        Strips scripts, styles, navigation; returns clean text up to max_chars.

        Args:
            url: The full URL of the page to fetch (must include http:// or https://).
            max_chars: Maximum characters to return. Defaults to 15000.
        """
        import requests
        from bs4 import BeautifulSoup

        try:
            if not url.startswith(("http://", "https://")):
                return f"Error: Invalid URL '{url}'. Must start with http:// or https://."

            headers = {"User-Agent": "Mozilla/5.0 (compatible; MomoAgent/1.0)"}
            response = requests.get(url, headers=headers, timeout=30)
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "").lower()
            if "pdf" in content_type:
                return (
                    f"URL points to a PDF file, which Fetch cannot parse as HTML. "
                    f"Download it locally and inspect it with a Python script. URL: {url}"
                )

            soup = BeautifulSoup(response.content, "html.parser")

            for elem in soup(["script", "style", "nav", "footer", "iframe", "aside", "header"]):
                elem.decompose()

            text = soup.get_text(separator="\n", strip=True)
            text = re.sub(r"\n{3,}", "\n\n", text)

            if not text:
                return f"Error: No readable text extracted from {url}."

            if len(text) > max_chars:
                text = text[:max_chars] + "\n\n...[Content truncated due to length]"

            return f"URL: {url}\n\n{text}"

        except requests.exceptions.Timeout:
            return f"Error: Request timed out after 30 seconds for {url}."
        except requests.exceptions.RequestException as e:
            return f"Error fetching URL '{url}': {e}"
        except Exception as e:
            return f"Error processing URL '{url}': {e}"

    @tool
    def View(filePath: str):
        """view image files
        Args:
            filePath: (str type) file path of the image you want to see"""
        try:
            full_path = (ctx.project_root / filePath).resolve()
            if not full_path.is_file():
                raise FileNotFoundError(f"Image not found: {filePath}")
        except Exception as e:
            return f"Error occured: {e}"

        mime, _ = mimetypes.guess_type(str(full_path))
        mime = mime or "image/png"
        b64 = base64.b64encode(full_path.read_bytes()).decode("utf-8")

        return {
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{b64}"},
        }

    return [Bash, Write, Read, Edit, Search, Fetch]


if __name__ == "__main__":
    # Quick manual check: python system_tools.py
    ctx = ToolContext(
        project_root=Path(__file__).parent.parent / "test",
        confirm=lambda cmd: True,
    )
    tools = {t.name: t for t in get_system_tools(ctx=ctx)}
    print("Git Bash:", _find_git_bash())
    print(tools["Bash"].invoke({"command": "pwd && echo hello from git bash"}))