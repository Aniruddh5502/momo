"""
This file extracts metadata from AI Responses depending on their provider.
"""
from langchain_core.messages import AIMessageChunk
from utils.config import ConfigManager
from rich.console import Console
from rich.markdown import Markdown

console = Console()

config_manager = ConfigManager()

class AIMessageProcessor():
    def __init__(self, agent:str):
        self.agent_type = agent
        config_manager = ConfigManager(agent_type=self.agent_type)
        self.config = config_manager.get_config()
    
    def process_chunk(self, agent: str, chunk: AIMessageChunk) -> dict | None:
        provider = (self.config.get(agent) or {}).get("provider")

        if provider == "unsloth":
            return self._unsloth_chunk_processor(chunk=chunk)
        if provider == "ollama":
            console.print("[dim]Ollama metadata extraction not implemented — "
                        "harness/metadata.py[/]")
            return None

        console.print(f"[dim]No metadata processor for provider={provider!r}[/]")
        return None


    def _unsloth_chunk_processor(self, chunk: AIMessageChunk) -> dict | None:
        usage = chunk.usage_metadata
        if not usage:
            return None

        in_det  = usage.get("input_token_details")  or {}
        out_det = usage.get("output_token_details") or {}

        return {
            "input_tokens":  usage.get("input_tokens",  0),
            "output_tokens": usage.get("output_tokens", 0),
            "total_tokens":  usage.get("total_tokens",  0),
            "cache_read":    in_det.get("cache_read",   0),   # ← right level
            "reasoning":     out_det.get("reasoning",   0),   # ← right level
        }
        
            

        """
        This function processes the streaming chunks to extract information from them
        This processor processes the subclass UnslothChatOpenAI derived from ChatOpenAI
        
        AIMessageChunk(
            content='response content',
            additional_kwargs={
                'reasoning_content': 'reasoning contents'
                },
            response_metadata={
                'finish_reason': 'stop', 
                'model_name': 'kaitchup/Inkling-2-Mini-dondon-GGUF', 
                'model_provider': 'openai'
                },
            id='lc_run--01a24618-7f66-7e80-9852-d7b5409c48c0',
            tool_calls=[],
            invalid_tool_calls=[],
            usage_metadata={
                'input_tokens': 27,
                'output_tokens': 102,
                'total_tokens': 129,
                'input_token_details': {'audio': 0, 'cache_read': 23},
                'output_token_details': {'audio': 0, 'reasoning': 78}
            },
            tool_call_chunks=[]
        )
        """
