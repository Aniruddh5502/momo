"""
This file shall build the tools list from spec sheet

# Will Implement
- Tool execution permission gate.
- Tool output token limit.
- Hand Tested tools.
- Bash, Read, Write, Search, Fetch, Agent["Researcher", "Tester"]
"""
"""Momo's bash tool. On Windows it runs commands in PowerShell; elsewhere it uses /bin/sh."""

import html
import platform
import re
import shutil
import subprocess
import json
from langchain_community.tools import DuckDuckGoSearchResults

# for View Tool
import base64
import mimetypes


from langchain_core.tools import tool
from pathlib import Path
from tools.context import ToolContext

IS_WINDOWS = platform.system() == "Windows"

# Whole words only, case-insensitive so PowerShell aliases and cmdlets match.
# "python -c" and "py -c" are gated too.
NEEDS_APPROVAL = re.compile(
    r"\b(rm|rmdir|rd|del|erase|ri|unlink|remove-item)\b|\bpy(?:thon3?)?\s+-c\b",
    re.IGNORECASE,
)

PROTECTED_PROMPTS = ("soul.md", "tool.md", "user.md")

# Absolute-path detector.
# - Drive paths (C:\x, C:/x) and UNC paths (\\server\share) are always absolute.
# - Rooted paths (/etc, \foo) need exactly one leading separator, so URLs like https://x are ignored,
#   and at least two characters after it, so switches like /s are ignored.
_DRIVE_OR_UNC = r"""[A-Za-z]:[\\/][^\s'"]*|\\\\[^\s'"]+"""
_ROOTED = r"""[/\\](?![/\\])[^\s'"]{2,}"""
ABSOLUTE_PATH = re.compile(
    r"(?:^|(?<=[\s'\"=:(]))(?:" + _DRIVE_OR_UNC + "|" + _ROOTED + ")"
)

# Runs before every command. Keeps output as UTF-8 so non-ASCII file names survive.
# Profile path for current user
PROFILE_PATH = r"C:\Users\Administrator\Documents\PowerShell\Microsoft.PowerShell_profile.ps1"

# Runs before every command. Keeps output as UTF-8 so non-ASCII file names survive.
PS_PREAMBLE = (
    "try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}\n"
    "$ProgressPreference = 'SilentlyContinue'\n"
)

# Windows caps a process command line at 32,767 characters. -EncodedCommand is base64 of
# UTF-16, which grows text by about 2.67x, so the raw command has a much smaller limit.
MAX_ENCODED_CHARS = 30000

_CLIXML_ERRORS = re.compile(r'<S S="Error">(.*?)</S>', re.DOTALL)
_CLIXML_BLOCK = re.compile(r"#< CLIXML\r?\n?<Objs.*?</Objs>", re.DOTALL)
_XML_CHAR = re.compile(r"_x([0-9A-Fa-f]{4})_")


def _clean_stderr(text: str) -> str:
    """Windows PowerShell can write errors to stderr as CLIXML. Return only the readable messages."""
    if "#< CLIXML" not in text:
        return text.strip()
    errors = [
        _XML_CHAR.sub(lambda m: chr(int(m.group(1), 16)), html.unescape(e)).strip()
        for e in _CLIXML_ERRORS.findall(text)
    ]
    if errors:
        return "\n".join(e for e in errors if e)
    return _CLIXML_BLOCK.sub("", text).strip()


def _ps_executable() -> str:
    # PowerShell 7 (pwsh) if installed, otherwise the built-in Windows PowerShell 5.1.
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"


def _run(command: str, cwd, timeout: int) -> subprocess.CompletedProcess:
    if IS_WINDOWS:
        # The script is base64-encoded and passed as an argument. Nothing is re-parsed by cmd.exe
        # and quotes, $ signs and non-ASCII characters reach PowerShell unchanged.
        script = PS_PREAMBLE + command
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        if len(encoded) > MAX_ENCODED_CHARS:
            raise ValueError(
                f"command is too long ({len(command)} characters); split it into smaller commands"
            )
        argv = [_ps_executable(),"-NoProfile","-NonInteractive", "-EncodedCommand", encoded]
        return subprocess.run(
            argv,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    return subprocess.run(
        command,
        shell=True,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def get_system_tools(ctx: ToolContext):
    def _shell_blurb() -> str:
        if IS_WINDOWS:
            return f"PowerShell ({_ps_executable()}, command sent with -EncodedCommand)"
        return "/bin/sh (shell=True, ignores $SHELL)"

    @tool
    def Bash(command: str, timeout: int = 30) -> str:
        """Executes a PowerShell command in the project root.
        Example Commands
        - New-Item, mkdir                    Creates directories files
        - Get-Location                       Shows current working dir
        - Test-Path                          Path existence check
        - Get-Content                        Read file contents
        - Set-Content                        Write files
        - Remove-Item                        Delete items (-Recurse -Force needed  
        Use `-Name` when listing so the output is relative.
        Args:
            command: The command to execute.
            timeout: in seconds.
        """
        # timestamping all responses
        try:
            match = ABSOLUTE_PATH.search(command)
            if match:
                return f"""<WARNING>
            Command contains an absolute path ({match.group(0)!r}) and has been declined.
            Momo must use relative paths. The working directory is already the project root,
            so drop any `cd` and write paths relative to it, e.g. `dir tests\\assisted_nn`.</WARNING>"""

            if NEEDS_APPROVAL.search(command):
                if ctx.confirm is None or not ctx.confirm(command):
                    return f"""<WARNING>User has Declined to run this command You must stop running commands like this and consult with the user</WARNING>
                """

            try:
                result = _run(command, ctx.project_root, timeout)
            except subprocess.TimeoutExpired:
                return f"Error: Command timed out after {timeout} seconds."
            except Exception as e:
                return f"Error executing command: {e}"

            output = (result.stdout or "").lstrip("\ufeff")
            error = _clean_stderr(result.stderr or "")
            if result.returncode != 0 and not error:
                error = f"Exit code {result.returncode}"

            if result.returncode == 0 and result.stdout=="":
                return f"Return Code: {result.returncode}"
            
            if error and not output:
                return f"Error: {error}"
            
            if output=="" and result.returncode!=0:
                output = "No output generated"
                
            return f"Output:\n{output}\n\nErrors:\n{error}" if error else str(output)
        
        except Exception as e:
            return f"Exception Occured: {e}"

    Bash.description = Bash.description + f"\n\nShell: {_shell_blurb()}"

    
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
                return f"""
You are not allowed to fully write/overwrite this file.
You should only use the edit tool to edit small sections at a time."""

            # Security check: prevent writing outside project root
            if not full_path.is_relative_to(ctx.project_root.resolve()):
                return f"Error: Access denied. Cannot write outside project root."
            
            # Create parent directories if they don't exist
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
            ALLOWED_NAMES = [".gitignore",".env.example"]
            
            if (full_path.suffix.lower() not in ALLOWED_SUFFIXES
                and full_path.name.lower() not in ALLOWED_NAMES):
                return f"""ERROR: You are not allowed to read {full_path.suffixes} file(file)
You should use python scripts to analyze the metadata of these files."""
            
            content = full_path.read_text(encoding='utf-8')
            if content == "":
                return f"File Is Empty."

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
            import os
            from pathlib import Path
            try:
                # Resolve path relative to project root
                full_path = Path(ctx.project_root) / path
                if not full_path.exists():
                    return f"Error: File not found at {full_path}"
    
                content = full_path.read_text(encoding="utf-8")
                
                # Count occurrences
                count = content.count(old_str)
                if count == 0:
                    return f"Error: old_str not found in {path}."
                if count > 1:
                    return f"Error: old_str found {count} times in {path}. Please provide more context to make it unique."
    
                # Perform replacement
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
            output_format='json',
            num_results=num_results,
            region='us-en',
        )

        max_trial = 4
        for trial in range(max_trial):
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
        result_num = 0
        for item in items:
            result += (
                f"Result No: {result_num}\n"
                f"Data  :   {item.get('snippet', '')}\n"
                f"Title :   {item.get('title', '')}\n"
                f"Link  :   {item.get('link', '')}\n\n"
            )
            result_num += 1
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
        import re
        import requests
        from bs4 import BeautifulSoup

        try:
            # Basic URL validation
            if not url.startswith(("http://", "https://")):
                return f"Error: Invalid URL '{url}'. Must start with http:// or https://."

            headers = {
                "User-Agent": "Mozilla/5.0 (compatible; MomoAgent/1.0)"
            }
            response = requests.get(url, headers=headers, timeout=30)
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "").lower()
            if "pdf" in content_type:
                return (
                    f"URL points to a PDF file, which Fetch cannot parse as HTML. "
                    f"Download it locally and inspect it with a Python script. URL: {url}"
                )

            soup = BeautifulSoup(response.content, "html.parser")

            # Remove non-content elements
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
    def View(filePath:str):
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
        mime = mime or "image/png" # fallback for unknown extensions
        b64 = base64.b64encode(full_path.read_bytes()).decode("utf-8")

        return {
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{b64}"},
        }
    
    return [Bash, Write, Read, Edit, Search, Fetch]


if __name__=="__main__":
    from pathlib import Path
    # here we shall test
    ctx = ToolContext(
        project_root=Path(__file__).parent.parent / "test",
        confirm=True
    )
    tools = {t.name: t for t in get_system_tools(ctx=ctx)}
    Search = tools["Search"]
    search_result = Search.invoke({'query':"Alpha Fold"})
    print("\n\nSearch Tool result for Alpha Fold\n")
    from rich.console import Console
    from rich.pretty import Pretty
    console = Console()
    console.print(search_result)
    
    # testing the fetch tool
    Fetch = tools["Fetch"]
    fetch_result = Fetch.invoke({'url':"https://www.google.com"})
    console.print("\n\nFetch Tool Result\n")
    console.print(fetch_result)