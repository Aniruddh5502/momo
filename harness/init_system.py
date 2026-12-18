"""
This files code will init the configurations and create system prompt
If agent=main -> include skills, agents into the system prompt
if agent=anything else -> only take the content of the agent.md file
"""

from pathlib import Path
import frontmatter
import shutil

# local
from tools.context import ToolContext

class MomoSetup():
    def __init__(self, project_root:Path):
        self.project_root = project_root
        self.momo_dir_src = Path(__file__).parent / "momo"
        self.momo_dir_tar = self.project_root / ".momo"
    
    def _check_config(self)->bool:
        """If folder is not set up in project root then returns false"""
        
        # check directory
        momo_dir = self.project_root / ".momo"
        if momo_dir.exists():
            return True
        else:
            return False
    
    def _setup_config(self)->bool:
        """if folder is not set up then set it up"""

        # if config is false(not existant) we build that
        config_bool = self._check_config()
        if config_bool:
            return True
        try:
            if not config_bool:
                # copy the folder harness/momo/ to .momo/
                shutil.copytree(self.momo_dir_src, self.momo_dir_tar, dirs_exist_ok=True)
                return True
        except Exception as e:
            return False
        
    
if __name__=="__main__":
    # tests the modules and classes created here
    pass