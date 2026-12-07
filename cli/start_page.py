from momo.store.sessions import Session

def draw_startpage(session:Session):
    import os, shutil
    from rich.console import Console
    from rich.panel import Panel
    from dotenv import load_dotenv
    
    load_dotenv()

    console = Console()
    width, height = shutil.get_terminal_size()

    book_cloth = "#d37a58"

    model = os.environ.get("MODEL_NAME")
    num_ctx = int(os.environ.get("NUM_CTX"))
    provider = os.environ.get("PROVIDER")
    reasoning = os.environ.get("REASONING")
    effort = os.environ.get("REASONING_EFFORT")
    
    console.print(Panel(f"""
Model           :   [{book_cloth}]{model[:(width-40)]}[/]
Reasoning       :   [{book_cloth}]{reasoning}[/]
Effort          :   [{book_cloth}]{effort}[/]
Conext Length   :   [{book_cloth}]{num_ctx:,} Tokens[/]
Provider        :   [{book_cloth}]{provider}[/]
Session         :   [{book_cloth}]{session.id[:8]}[/]

[dim]/help for slash commands[/]
""", 
                            title="Momobot", 
                            subtitle="O x",
                            safe_box=True,
                            width=width,
                            padding=(0,5),))
    print("\n"*2)