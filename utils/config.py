import json, os, subprocess
from pathlib import Path
from rich.console import Console
from rich.markdown import Markdown

console = Console()

config_file = Path(__file__).parents[1] / "config.json"
DEFAULT_SESSIONS_DIR = Path(__file__).parents[1] / ".sessions"

def clear():
    if os.name == "nt":  # Windows
        subprocess.run("cls", shell=True)
    else:  # Unix / Linux / macOS
        subprocess.run("clear", shell=True)

class ConfigManager():
    def __init__(self, config_file:Path=config_file, agent_type:str="main"):
        self.config_file = config_file
        self.config      =  json.loads(self.config_file.read_text())
        self.agent_type = agent_type

    def get_config(self):
        return self.config
    
    def change(self, key:any, value:any):
        self.config[key] = value
    
    def update(self):
        with open(config_file, 'w', encoding='utf-8') as file:
            json.dump(self.config, file, indent=2)
        
        # loading updated value
        with open(config_file, 'r', encoding='utf-8') as file:
            self.config = json.load(file)
    
    def manage_config(self):
        try:
            while True:
                agents_params = self.config
                agents = list(agents_params.keys())
                
                console.print(" # Agents")
                for i, agent in enumerate(agents, start=1):
                    console.print(f"    {i:<4} {agent:<10}")
                user_input = input("    Enter which one to edit. 0 to exit: ")
                if not user_input.isdigit():
                    continue
                idx = int(user_input)
                if idx==0:
                    return
                if idx>0:
                    self.agent_type = agents[idx-1]
                    
                    console.print("\n")
                    keys = list(self.config[self.agent_type].keys())
                    for i, key in enumerate(keys, start=1):
                        val = str(self.config[self.agent_type][key])
                        console.print(f" {i:<3} {key[:15]:<25}   {val[:30]:<30}")
                    
                    raw = input("   Enter index to edit or 0 to exit: ").strip()
                    if not raw.isdigit():
                        continue
                    idx = int(raw)
                    
                    if idx == 0:
                        print("\n")
                        return  # or break; exit() kills the whole program
                    
                    if not 1 <= idx <= len(keys):
                        console.print("[red]Invalid index[/red]")
                        continue
                    
                    key = keys[idx - 1]
                    console.print(f"[dim bold]Parameter[/]      {key}")
                    console.print(f"[dim bold]Current Value:[/] {self.config[self.agent_type][key]}")
                    user_input = input("Enter new value: ")

                    # now we need to figure out the type of the variable that needs to be replaced
                        
                    if isinstance(self.config[self.agent_type][key], bool):
                        if user_input.strip().lower() in ("1", "true", "yes"):
                            self.config[self.agent_type][key] = True
                        elif user_input.strip().lower() in ("0", "false", "no"):
                            self.config[self.agent_type][key] = False
                        else:
                            console.print("[red]Invalid boolean value[/red]")
                            continue

                    elif isinstance(self.config[self.agent_type][key], int):
                        try:
                            self.config[self.agent_type][key] = int(user_input)
                        except ValueError:
                            console.print("[red]Not a valid integer[/red]")
                            continue

                    elif isinstance(self.config[self.agent_type][key], str):
                        self.config[self.agent_type][key] = user_input

                    self.update()

        except (KeyboardInterrupt, SystemExit, EOFError):
            from cli.renderer import Renderer
            renderer = Renderer(console=console)
            renderer.info("Exiting config manager")
        except Exception as e:
            print("\n")
            KeyboardInterrupt(e)
            

if __name__=="__main__":
    config = ConfigManager()
    config.manage_config()