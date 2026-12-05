import json, os, subprocess
from pathlib import Path
from rich.console import Console
from rich.markdown import Markdown

console = Console()

config_file = Path(__file__).parents[1] / "config.json"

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
                    break
            
            while True:
                params = self.config[self.agent_type]
                print("\n\n")
                console.print(Markdown(f"## Config\n"))
                console.print(f"Agent [bold green]{self.agent_type}[/]")

                keys = list(params.keys())
                for i, key in enumerate(keys, start=1):
                    val = str(params[key])
                    console.print(f"    {i:<3} {key[:15]:<25}   {val[:30]:<30}")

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
                console.print(f"[dim bold]Current Value:[/] {params[key]}")
                user_input = input("Enter new value: ")
                
                # now we need to figure out the type of the variable that needs to be replaced
                    
                if isinstance(params[key], bool):
                    if user_input.strip().lower() in ("1", "true", "yes"):
                        params[key] = True
                    elif user_input.strip().lower() in ("0", "false", "no"):
                        params[key] = False
                    else:
                        console.print("[red]Invalid boolean value[/red]")
                        continue

                elif isinstance(params[key], int):
                    try:
                        params[key] = int(user_input)
                    except ValueError:
                        console.print("[red]Not a valid integer[/red]")
                        continue

                elif isinstance(params[key], str):
                    params[key] = user_input

                self.update()
                
        except Exception as e:
            print("\n")
            KeyboardInterrupt(e)
            

if __name__=="__main__":
    config = ConfigManager()
    config.manage_config()