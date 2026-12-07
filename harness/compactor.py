"""Compactor: summarize old messages and replace them with one summary message."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

SUMMARY_FLAG = "momo_summary"
SUMMARY_HEADER = "[Summary of the earlier conversation]\n"

SUMMARY_PROMPT = """You compress an agent conversation so work can continue after older messages are dropped.
Write a dense summary covering: the user's goals and constraints; decisions made; files, commands and results that matter; what is done; what remains.
Keep exact names, paths, numbers and error messages. Omit pleasantries and raw tool output you can describe in a line.
If the transcript begins with an earlier summary, merge it into your new summary instead of repeating it.
Output only the summary.

# Remember
- What you do not include in summary gets lost.
- Any critical information must be recorded.
- Think if you can recreate the actual findings if you could only read the summary.
- Write in a manner so you can extract all info from that compressed state.
- Don't include exact messages into summary. Make summary.
- Don't include full tool result end to end. Make summaries of those.
"""

_MAX_TEXT_CHARS = 4000
_MAX_TOOL_CHARS = 1500


class SummaryError(RuntimeError):
    """The summarizer's reply cannot be used. History is left unchanged."""


def _estimate(messages: list[BaseMessage]) -> int:
    """Rough token count. Only used to show before/after numbers in the UI."""
    total = 0
    for m in messages:
        text = m.content if isinstance(m.content, str) else str(m.content)
        total = total + (len(text) // 3) + 1
    return total


def _text_of(msg: BaseMessage) -> str:
    """Flatten message content (str or list of blocks) to plain text."""
    if isinstance(msg.content, str):
        return msg.content
    if isinstance(msg.content, list):
        parts = []
        for block in msg.content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                parts.append(str(block.get("text", "")))
        return "\n".join(parts)
    return str(msg.content)


@dataclass
class CompactionResult:
    messages: list[BaseMessage]
    summary: str
    tokens_before: int
    tokens_after: int
    dropped_ids: list[str] = field(default_factory=list)
    compacted: bool = False
    error: str | None = None


class Compactor:
    def __init__(self, summarizer, keep_recent: int = 8):
        self.summarizer = summarizer
        self.keep_recent = keep_recent

    def compact(self, messages: list[BaseMessage]) -> CompactionResult:
        before = _estimate(messages)
        cut = self._find_cut(messages)
        if cut <= 0:
            return CompactionResult(messages, "", before, before, [], compacted=False)

        old = messages[:cut]
        recent = messages[cut:]

        try:
            summary = self._summarize(old)
        except SummaryError as exc:
            return CompactionResult(messages, "", before, before, [], compacted=False, error=str(exc))

        summary_msg = HumanMessage(
            content=SUMMARY_HEADER + summary,
            additional_kwargs={SUMMARY_FLAG: True},
        )
        new_messages = [summary_msg] + recent
        after = _estimate(new_messages)

        dropped = []
        for m in old:
            if m.id:
                dropped.append(m.id)

        return CompactionResult(
            messages=new_messages,
            summary=summary,
            tokens_before=before,
            tokens_after=after,
            dropped_ids=dropped,
            compacted=True,
        )

    def _find_cut(self, messages: list[BaseMessage]) -> int:
        """Where 'recent' starts. Never leaves a ToolMessage first, so a tool_call
        and its replies stay on the same side of the cut."""
        n = len(messages)
        keep = self.keep_recent
        while keep > 0:
            cut = n - keep
            if cut <= 0:
                keep = keep - 1
                continue
            while cut > 0 and isinstance(messages[cut], ToolMessage):
                cut = cut - 1
            if cut <= 0:
                keep = keep - 1
                continue
            only_summary = True
            for m in messages[:cut]:
                if not m.additional_kwargs.get(SUMMARY_FLAG):
                    only_summary = False
                    break
            if only_summary:
                keep = keep - 1
                continue
            return cut
        return 0

    def _summarize(self, old: list[BaseMessage]) -> str:
        reply = self.summarizer.invoke([
            SystemMessage(content=SUMMARY_PROMPT),
            HumanMessage(content=self._transcript(old)),
        ])

        text = _text_of(reply)
        extra = getattr(reply, "additional_kwargs", None) or {}

        # if the server left reasoning inline ("...reasoning...</think>answer")
        if not extra.get("reasoning_content") and "</think>" in text:
            head, _, text = text.partition("</think>")

        meta = getattr(reply, "response_metadata", None) or {}
        if meta.get("finish_reason") == "length" or meta.get("done_reason") == "length":
            raise SummaryError("summarizer ran out of output tokens before finishing")

        text = text.strip()
        if "<think>" in text or "</think>" in text:
            raise SummaryError("summarizer's reply has an unclosed reasoning block")
        if not text:
            raise SummaryError("summarizer returned no text")

        return text

    @staticmethod
    def _transcript(messages: list[BaseMessage]) -> str:
        lines = []
        for m in messages:
            text = _text_of(m)
            if isinstance(m, ToolMessage):
                lines.append("[tool result: " + (m.name or "?") + "] " + text[:_MAX_TOOL_CHARS])
            elif isinstance(m, AIMessage):
                if text:
                    lines.append("[assistant] " + text[:_MAX_TEXT_CHARS])
                for call in m.tool_calls:
                    args = json.dumps(call.get("args", {}), default=str)[:500]
                    lines.append("[assistant tool call] " + str(call.get("name")) + "(" + args + ")")
            else:
                lines.append("[user] " + text[:_MAX_TEXT_CHARS])
        return "\n".join(lines)