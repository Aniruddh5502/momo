"""
This file will handle models and interfacing
"""
import os, json
from dotenv import load_dotenv
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Union
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI, OpenAI
from langchain_ollama import ChatOllama

if TYPE_CHECKING:
    from langchain_core.runnables import Runnable

load_dotenv()

config_file = Path(__file__).parents[1]/"config.json"
config = json.loads(config_file.read_text())

"""
Message format for Unsloth

AIMessage(
    content="Hi there! 😊 Glad to hear from you. What's 
on your mind today — a project you're working on, a 
question you have, or just some chatting?",
    additional_kwargs={'refusal': None},
    response_metadata={
        'token_usage': {
            'completion_tokens': 90,
            'prompt_tokens': 27,
            'total_tokens': 117,
            'completion_tokens_details': {
                'accepted_prediction_tokens': 0,
                'audio_tokens': 0,
                'reasoning_tokens': 44,
                'rejected_prediction_tokens': 0
            },
            'prompt_tokens_details': {
                'audio_tokens': 0,
                'cache_write_tokens': None,
                'cached_tokens': 22
            }
        },
        'model_provider': 'openai',
        'model_name': 
'kaitchup/Inkling-2-Mini-dondon-GGUF',
        'system_fingerprint': None,
        'id': 'chatcmpl-f38477158945',
        'finish_reason': 'stop',
        'logprobs': None
    },
    id='lc_run--01a24149-4cd4-7d52-a6b2-227315d1e14f-0',
    tool_calls=[],
    invalid_tool_calls=[],
    usage_metadata={
        'input_tokens': 27,
        'output_tokens': 90,
        'total_tokens': 117,
        'input_token_details': {
            'audio': 0,
            'cache_read': 22
        },
        'output_token_details': {
            'audio': 0,
            'reasoning': 44
        }
    }
)

"""

# This UnslothChatOpenAI class is to parse the reasoning contents from 
# stream in Unsloth models case.
REASONING_FIELDS = ("reasoning_content", "reasoning")

class UnslothChatOpenAI(ChatOpenAI):
    """ChatOpenAI that keeps the model's reasoning in both directions.

    ChatOpenAI follows the official OpenAI schema and drops `reasoning_content` from
    streamed deltas. It also never writes it back into assistant messages, so
    `preserve_thinking` had nothing to preserve. This subclass fixes both:
      - reads reasoning from each delta into additional_kwargs["reasoning_content"];
      - when preserve_thinking is on, sends that text back on assistant turns.
    """

    preserve_thinking: bool = True
    def _convert_chunk_to_generation_chunk(self, chunk, default_chunk_class, base_generation_info):
        gen = super()._convert_chunk_to_generation_chunk(chunk, default_chunk_class, base_generation_info)
        choices = chunk.get("choices") or []
        if gen is None or not choices:
            return gen
        delta = choices[0].get("delta") or {}
        for field_name in REASONING_FIELDS:
            text = delta.get(field_name)
            if text:
                gen.message.additional_kwargs["reasoning_content"] = text
                break
        return gen

    def _get_request_payload(self, input_, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        if not self.preserve_thinking:
            return payload
        # The payload's messages line up one-to-one with the input messages.
        source = self._convert_input(input_).to_messages()
        wire = payload.get("messages", [])
        if len(wire) != len(source):
            return payload
        for lc_msg, wire_msg in zip(source, wire):
            if isinstance(lc_msg, AIMessage) and wire_msg.get("role") == "assistant":
                text = lc_msg.additional_kwargs.get("reasoning_content")
                if text:
                    wire_msg["reasoning_content"] = text
        return payload


class ModelFactory():
    def __init__(self,
                 agent_name:str="main",
                 reasoning:bool|None=None):
        """
        There will be some controls on each call the harness will be able to do
        like force reasoning, in sessions where reasoning is set to false
        """
        # This is a override control from / commands
        if reasoning:
            config[agent_name][reasoning] = True
        
        base_url_list = {
            "unsloth":"http://localhost:8888/v1",
            "ollama":"http://localhost:11434",
            "openrouter":"https://openrouter.ai/api/v1",
        }
        api_key_alias = {
            "unsloth":"UNSLOTH_API_KEY",
            "ollama":"OLLAMA_API_KEY",
            "openrouter":"OPENROUTER_API_KEY",
        }
        
        self.agent_name         = str(agent_name)
        self.provider           = str(config[agent_name]["provider"])
        self.model              = str(config[agent_name]["model"])
        self.num_ctx            = int(config[agent_name]["num_ctx"])
        self.preserve_thinking  = bool(config[agent_name]["preserve_thinking"])     # To preserve thinking traces in multi turn conversations
        self.reasoning          = bool(config[agent_name]["reasoning"])             # This is reasoning control
        self.reasoning_effort   = str(config[agent_name]["reasoning_effort"])
        
        self.clients : dict[str, ChatOllama|ChatOpenAI] = {}
        
        try:
            self.base_url = base_url_list[f"{self.provider}"]
            self.api_key  = os.environ.get(f"{api_key_alias[f'{self.provider}']}","not_found_or_not_needed")
        except Exception as e:
            print(f"model/model.py def init try block\nERROR {e}")

    def client(self):
        
        if self.provider == "ollama":
            self.clients[self.agent_name] = ChatOllama(
                model               =   self.model,
                base_url            =   self.base_url,
                temperature         =   self.temperature,
                reasoning           =   self.reasoning,
                disable_streaming   =   self.disable_streaming,
                keep_alive          =   -1,
                num_ctx             =   self.num_ctx,
                repeat_last_n       =   1000,
                repeat_penalty      =   1.05)
            
            return self.clients[self.agent_name]
        
        if self.provider == "unsloth":
            self.clients[self.agent_name] = UnslothChatOpenAI(
                model               =   self.model,
                base_url            =   self.base_url,
                api_key             =   self.api_key,
                temperature         =   1,
                disable_streaming   =   False,
                stream_usage        =   True,
                reasoning_effort    =   self.reasoning_effort,
                preserve_thinking   =   self.preserve_thinking,
                max_retries         =   3,
                extra_body          =   {
                    # Chat-template switches go under chat_template_kwargs; llama.cpp-style
                    # servers read them there. The top-level copies are kept for servers
                    # that read them directly.
                    "chat_template_kwargs":{
                        "enable_thinking"   :   self.reasoning,
                        "preserve_thinking" :   self.preserve_thinking,
                    },
                    "enable_thinking"   :   self.reasoning,
                    "preserve_thinking" :   self.preserve_thinking,
                }   
            )
            return self.clients[self.agent_name]
    
    def build(self, tools: list[BaseTool]|None=None) -> "Runnable": 
        llm = self.client()
        return llm.bind_tools(tools) if tools else llm

    def close(self):
        """Close the HTTP connections held by every cached client. Safe to call twice."""
        if not self.clients:
            return "no clients to close"

        closed_any = False
        for agent_name, llm in self.clients.items():
            root = getattr(llm, "root_client", None)   # openai.OpenAI | None (ChatOllama has none)
            if root is None or not hasattr(root, "close"):
                continue
            try:
                root.close()
                closed_any = True
            except Exception as e:
                print(f"Problem closing client for '{agent_name}': {e}")
                return "failed to close connection"

        self.clients.clear()
        return "closed connection" if closed_any else "nothing to close"


if __name__ == "__main__":
    from rich.console import Console
    from rich.pretty import Pretty
    
    console = Console()
    
    from langchain_core.messages import SystemMessage, AIMessage, BaseMessage, HumanMessage
    
    # usages
    model = ModelFactory(agent_name="main")
    # this loads settings from config.json
    # now we bind tools
    model = model.build()
    
    human_message = "Hi there!!"
    
    in_reasoning = False
    for chunk in model.stream([SystemMessage(content="You are a helpfull Assistant")] + [HumanMessage(content=human_message)]):
        reasoning = chunk.additional_kwargs.get("reasoning_content")
        if reasoning:
            console.print(reasoning, end="", style="dim")
            in_reasoning = True

        if chunk.content:
            if in_reasoning:
                console.print()          # ← newline the moment the answer starts
                in_reasoning = False
            console.print(chunk.content, end="", style="bold green")

    console.print()                      # trailing newline for the shell prompt

"""        
(.env) ┌╴ ~/Desktop/code/agent
└╴ ❱  python model/model.py
User    :   Hi there!!
Agent   :   Hi there! 😊 Great to hear from you. What are you working on today — want help with something, or just looking to chat?


Printing the total response as a reference: 

AIMessage(
    content='Hi there! 😊 Great to hear from you. What are you working on today — want help with something, or just looking to chat?',
    additional_kwargs={'refusal': None},
    response_metadata={
        'token_usage': {
            'completion_tokens': 82,
            'prompt_tokens': 27,
            'total_tokens': 109,
            'completion_tokens_details': {
                'accepted_prediction_tokens': 0,
                'audio_tokens': 0,
                'reasoning_tokens': 46,
                'rejected_prediction_tokens': 0
            },
            'prompt_tokens_details': {'audio_tokens': 0, 'cache_write_tokens': None, 'cached_tokens': 23}
        },
        'model_provider': 'openai',
        'model_name': 'kaitchup/Inkling-2-Mini-dondon-GGUF',
        'system_fingerprint': None,
        'id': 'chatcmpl-1be726be0ddc',
        'finish_reason': 'stop',
        'logprobs': None
    },
    id='lc_run--01a2416e-0f86-7ff1-9438-2f16473adf4c-0',
    tool_calls=[],
    invalid_tool_calls=[],
    usage_metadata={
        'input_tokens': 27,
        'output_tokens': 82,
        'total_tokens': 109,
        'input_token_details': {'audio': 0, 'cache_read': 23},
        'output_token_details': {'audio': 0, 'reasoning': 46}
    }
)


Streaming Case

AIMessageChunk(
    content='',
    additional_kwargs={'reasoning_content': ' friendly'},
    response_metadata={'model_provider': 'openai'},
    id='lc_run--01a2416e-5699-7921-9d05-fb6e1f354545',
    tool_calls=[],
    invalid_tool_calls=[],
    tool_call_chunks=[]
)
AIMessageChunk(
    content='',
    additional_kwargs={'reasoning_content': ' and'},
    response_metadata={'model_provider': 'openai'},
    id='lc_run--01a2416e-5699-7921-9d05-fb6e1f354545',
    tool_calls=[],
    invalid_tool_calls=[],
    tool_call_chunks=[]
)
AIMessageChunk(
    content='',
    additional_kwargs={'reasoning_content': ' light'},
    response_metadata={'model_provider': 'openai'},
    id='lc_run--01a2416e-5699-7921-9d05-fb6e1f354545',
    tool_calls=[],
    invalid_tool_calls=[],
    tool_call_chunks=[]
)
AIMessageChunk(
    content='',
    additional_kwargs={'reasoning_content': '.'},
    response_metadata={'model_provider': 'openai'},
    id='lc_run--01a2416e-5699-7921-9d05-fb6e1f354545',
    tool_calls=[],
    invalid_tool_calls=[],
    tool_call_chunks=[]
)
AIMessageChunk(
    content='Hi',
    additional_kwargs={},
    response_metadata={'model_provider': 'openai'},
    id='lc_run--01a2416e-5699-7921-9d05-fb6e1f354545',
    tool_calls=[],
    invalid_tool_calls=[],
    tool_call_chunks=[]
)
AIMessageChunk(
    content=' there',
    additional_kwargs={},
    response_metadata={'model_provider': 'openai'},
    id='lc_run--01a2416e-5699-7921-9d05-fb6e1f354545',
    tool_calls=[],
    invalid_tool_calls=[],
    tool_call_chunks=[]
)

(.env) ┌╴ ~/Desktop/code/agent
└╴ ❱  
"""