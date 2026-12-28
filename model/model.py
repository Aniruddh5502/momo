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
from langchain_openrouter import ChatOpenRouter
from langchain_core.messages import AIMessage

if TYPE_CHECKING:
    from langchain_core.runnables import Runnable

load_dotenv()

config_file = Path(__file__).parents[1]/"config.json"
config = json.loads(config_file.read_text())


# This ReasoningChatOpenAI class keeps the model's reasoning in both directions.
# Used for OpenAI-compatible llama.cpp-style servers (unsloth, momo).
REASONING_FIELDS = ("reasoning_content", "reasoning")

class ReasoningChatOpenAI(ChatOpenAI):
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
        config = json.loads(config_file.read_text())

        # This is a override control from / commands
        if reasoning:
            config[agent_name]["reasoning"] = True

        base_url_list = {
            "unsloth":"http://localhost:8888/v1",
            "ollama":"http://localhost:11434",
            "openrouter":"https://openrouter.ai/api/v1",
            "momo": "http://127.0.0.1:8000/v1",   # must match llama-server --port
        }
        api_key_alias = {
            "unsloth":"UNSLOTH_API_KEY",
            "ollama":"OLLAMA_API_KEY",
            "openrouter":"OPENROUTER_API_KEY",
            "momo":"MOMO_API_KEY",
        }

        self.agent_name         = str(agent_name)
        self.provider           = str(config[agent_name]["provider"])
        self.model              = str(config[agent_name]["model"])
        self.num_ctx            = int(config[agent_name]["num_ctx"])
        self.preserve_thinking  = bool(config[agent_name]["preserve_thinking"])
        self.reasoning          = bool(config[agent_name]["reasoning"])
        self.reasoning_effort   = str(config[agent_name]["reasoning_effort"])
        self.temperature        = float(config[agent_name]["temperature"])

        self.clients : dict[str, ChatOllama|ChatOpenAI] = {}

        try:
            self.base_url = base_url_list[f"{self.provider}"]
            self.api_key  = os.environ.get(f"{api_key_alias[f'{self.provider}']}","not_found_or_not_needed")
        except Exception as e:
            print(f"model/model.py def init try block\nERROR {e}")

    def _llamacpp_extra_body(self) -> dict:
        """Chat-template switches for llama.cpp-style servers.

        llama-server reads thinking controls from chat_template_kwargs. The
        top-level copies are kept for servers that read them directly.
        """
        return {
            "chat_template_kwargs": {
                "reasoning_effort"  :   self.reasoning_effort,
                "enable_thinking"   :   self.reasoning,
                "preserve_thinking" :   self.preserve_thinking,
            },
            "reasoning_effort"  :   self.reasoning_effort,
            "enable_thinking"   :   self.reasoning,
            "preserve_thinking" :   self.preserve_thinking,
        }

    def client(self):

        if self.provider == "ollama":
            self.clients[self.agent_name] = ChatOllama(
                model               =   self.model,
                base_url            =   self.base_url,
                temperature         =   self.temperature,
                reasoning           =   self.reasoning,
                disable_streaming   =   False,
                keep_alive          =   -1,
                num_ctx             =   self.num_ctx,
                repeat_last_n       =   1000,
                repeat_penalty      =   1.05)

            return self.clients[self.agent_name]

        if self.provider in ("unsloth", "momo"):
            # Both are llama.cpp-style OpenAI-compatible servers.
            self.clients[self.agent_name] = ReasoningChatOpenAI(
                model               =   self.model,
                base_url            =   self.base_url,
                api_key             =   self.api_key,
                temperature         =   self.temperature,
                disable_streaming   =   False,
                stream_usage        =   True,
                preserve_thinking   =   self.preserve_thinking,
                max_retries         =   3,
                extra_body          =   self._llamacpp_extra_body(),
            )
            return self.clients[self.agent_name]

        if self.provider == "openrouter":
            # reasoning settings
            reasoning_config = (
                {"effort": self.reasoning_effort, "summary": "auto"}
                if self.reasoning
                else None
            )

            self.clients[self.agent_name] = ChatOpenRouter(
                model           =       self.model,
                base_url        =       self.base_url,
                api_key         =       self.api_key,
                temperature     =       self.temperature,
                max_retries     =       3,
                reasoning       =       reasoning_config,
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

    messages : list[BaseMessage] = []

    try:
        while True:
            print("")
            user_input = input(" ❱ ")

            # empty message check
            if user_input == "":
                continue
            messages.append(HumanMessage(content=user_input))
            reasoning_content = ""
            response_content = ""
            in_reasoning = False
            for chunk in model.stream([SystemMessage(content="You are a helpfull Assistant")] + messages):
                reasoning = chunk.additional_kwargs.get("reasoning_content")
                if reasoning:
                    reasoning_content += reasoning
                    console.print(reasoning, end="", style="dim")
                    in_reasoning = True

                if chunk.content:
                    if in_reasoning:
                        console.print()          # ← newline the moment the answer starts
                        in_reasoning = False
                        console.print("[bold white]⏺[/]  ",end="")
                    console.print(chunk.content, end="", style="white")
                    response_content += chunk.content
            ai_message = "<think>"+reasoning_content +"</think>" + response_content

            # appending ai message
            messages.append(AIMessage(content=ai_message))

            console.print()                      # trailing newline for the shell prompt
    except KeyboardInterrupt:
        print("")
        console.print("[dim]Exiting[/]")
        pass