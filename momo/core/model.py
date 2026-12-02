"""ModelFactory: builds OpenRouter chat models for specs.

One ChatOpenAI client is created per distinct model configuration and reused for every
turn, subagent call and summarizer. `bind_tools` is cheap, so tools are bound per call.
"""
from __future__ import annotations

import atexit
import json
import os
from typing import TYPE_CHECKING, Any, Optional

from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langchain_ollama import ChatOllama
from dotenv import load_dotenv
from momo.core.spec import AgentSpec

load_dotenv()

if TYPE_CHECKING:
    from langchain_core.runnables import Runnable

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# Field names some OpenAI-compatible servers use for the model's reasoning text.
REASONING_FIELDS = ("reasoning_content", "reasoning")


def env_bool(name: str, default: bool) -> bool:
    """Read a true/false setting from the environment.

    bool() on a string is wrong: bool("False") is True. Accept the usual spellings,
    and fall back to the default when the variable is unset or empty.
    """
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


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


class ModelFactory:
    def __init__(self,base_url: str = OPENROUTER_BASE_URL, api_key: str | None = None) -> None:
        self.provider = os.environ.get("PROVIDER","ollama")
        
        if self.provider    ==  "ollama":
            self.base_url   =   "http://localhost:11434"
            self.model      =   os.environ.get("MODEL_NAME","ornith-1.5:9b")
            self._clients: dict[tuple, ChatOllama] = {}
            atexit.register(self.close)
        
        if self.provider    ==  "openrouter":
            self.base_url   =   "https://openrouter.ai/api/v1"
            self.model      =   os.environ.get("MODEL_NAME", "nvidia/nemotron-3.5-lightning:free")
            self.api_key  = api_key or os.environ.get("OPENROUTER_API_KEY","")
            if not self.api_key:
                raise RuntimeError("OPENROUTER_API_KEY is not set in .env file.\nFormat should be OPENROUTER_API_KEY='api_key_string'")
            self._clients:dict[tuple, ChatOpenAI] = {}
            atexit.register(self.close)
        
        if self.provider    ==  "unsloth":
            self.base_url   =   "http://localhost:8888/v1"
            self.model      =   os.environ.get("MODEL_NAME","")
            self.api_key    =   api_key or os.environ.get("UNSLOTH_API_KEY","")
            if not self.api_key:
                raise RuntimeError("UNSLOTH_API_KEY is not set in the .env file")
            self._clients:dict[tuple, ChatOpenAI] = {}
            atexit.register(self.close)
    
    def build(self, spec: AgentSpec, tools: list[BaseTool]) -> "Runnable":
        llm = self._client(spec)
        return llm.bind_tools(tools) if tools else llm

    def _client(self, spec: AgentSpec) -> Any[ChatOpenAI, ChatOllama]:
        
        if self.provider == "openrouter":
            key = spec.name
            if key not in self._clients:
                self._clients[key] = ChatOpenAI(
                    model=spec.model,          # OpenRouter slug, e.g. "qwen/qwen-2.5-72b-instruct"
                    base_url=self.base_url,
                    api_key=self.api_key,
                    temperature=spec.temperature,
                    stream_usage=False,         # report token counts on the final streamed chunk
                    max_retries=2,
                )
            return self._clients[key]
        
        if self.provider == "ollama":
            key = spec.name
            self._clients[key]=ChatOllama(
                model=self.model,
                base_url=self.base_url,
                temperature=spec.temperature,
                reasoning=False,
                disable_streaming=False,
                keep_alive=-1,
                num_ctx=spec.num_ctx,
                num_thread=6,
                num_gpu=0,
                repeat_last_n=1000,
                repeat_penalty=1.05,
            )
            return self._clients[key]
        
        if self.provider=="unsloth":
            
            key=spec.name
            effort = os.environ.get("REASONING_EFFORT") or None
            reasoning = env_bool("REASONING", True)
            preserve_thinking = env_bool("PRESERVE_THINKING", True)

            self._clients[key]=UnslothChatOpenAI(
                model=self.model,
                base_url=self.base_url,
                api_key=self.api_key,
                temperature=1,
                disable_streaming=False,
                stream_usage=True,          # ask for the usage chunk, or the context meter has no real counts
                reasoning_effort=effort,
                preserve_thinking=preserve_thinking,
                extra_body={
                    # Chat-template switches go under chat_template_kwargs; llama.cpp-style
                    # servers read them there. The top-level copies are kept for servers
                    # that read them directly.
                    "chat_template_kwargs": {
                        "enable_thinking": reasoning,
                        "preserve_thinking": preserve_thinking,
                    },
                    "enable_thinking": reasoning,
                    "preserve_thinking": preserve_thinking,
                }
            )
            return self._clients[key]

    def close(self) -> None:
        """Close the HTTP connections held by every cached client. Safe to call twice."""
        for llm in self._clients.values():
            _close_quietly(getattr(llm, "root_client", None))
        self._clients.clear()


def _close_quietly(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass