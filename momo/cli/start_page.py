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
    num_ctx = os.environ.get("NUM_CTX")
    provider = os.environ.get("PROVIDER")

    console.print(Panel.fit(f"""
Model           :   [{book_cloth}]{model[:(width-30)]}...[/]
Conext Length   :   [{book_cloth}]{num_ctx} Tokens[/]
Provider        :   [{book_cloth}]{provider}[/]
Session         :   [{book_cloth}]{session.id[:8]}
/help for slash commands
""", 
                            title="Momobot", 
                            subtitle="O x",
                            safe_box=True,
                            width=width))