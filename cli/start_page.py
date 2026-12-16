"""The start-up panel: shown when momo starts and after /new."""
import shutil

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel

from utils.config import ConfigManager

ACCENT = "dim #d37a58"


def draw_startpage(session, console=None):
    """Draw the panel. Pass the app's console so it lands in the transcript."""
    console = console or Console()
    width, _ = shutil.get_terminal_size()

    main = ConfigManager().get_config().get("main", {})
    model = str(main.get("model", "?"))
    effort = str(main.get("reasoning_effort", "?"))
    num_ctx = int(main.get("num_ctx", 0))

    body = (
        f"Model              [{ACCENT}]{escape(model[:max(10, width - 40)])}...[/]\n"
        f"Effort             [{ACCENT}]{escape(effort)}[/]\n"
        f"Context Length     [{ACCENT}]{num_ctx:,} Tokens[/]\n"
        f"Session            [{ACCENT}]{session.id}[/]\n"
        "[dim]/help for slash commands[/]"
    )
    console.print(Panel(
        body,
        title="Momobot",
        subtitle="O x",
        safe_box=True,
        width=max(20, width - 2),
        padding=(0, 2),
    ))