from store.session import Session

def draw_startpage(session:Session):
    import os, shutil
    from rich.console import Console
    from rich.panel import Panel
    from utils.config import ConfigManager
    
    config_mngr = ConfigManager()
    config = config_mngr.get_config()
    main_agent_spec = config.get("main")
    console = Console()
    width, height = shutil.get_terminal_size()

    book_cloth = "dim #d37a58"

    model               = str(main_agent_spec.get("model"))
    num_ctx             = int(main_agent_spec.get("num_ctx"))
    provider            = str(main_agent_spec.get("provider"))
    reasoning           = bool(main_agent_spec.get("reasoning"))
    effort              = str(main_agent_spec.get("reasoning_effort"))
    preserve_thinking   = bool(main_agent_spec.get("preserve_thinking"))
    
    console.print(Panel(f"""
Model              [{book_cloth}]{model[:(width-40)]}...[/]
Effort             [{book_cloth}]{effort}[/]
Conext Length      [{book_cloth}]{num_ctx:,} Tokens[/]
Session            [{book_cloth}]{session.id}[/]
[dim]/help for slash commands[/]
""", 
                            title="Momobot", 
                            subtitle="O x",
                            safe_box=True,
                            width=width-2,
                            padding=(0,2),))
    