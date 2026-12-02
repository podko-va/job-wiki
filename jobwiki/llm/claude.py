"""Anthropic Claude provider. Needs ANTHROPIC_API_KEY (in .env)."""

from __future__ import annotations

import os

from ..applog import model_call
from .base import links_section

DEFAULT_MODEL = "claude-opus-5-5"
WEB_TOOLS = [
    {"type": "web_search_20260209", "name": "web_search", "max_uses": 10},
    {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 5},
]


class ClaudeLLM:
    def __init__(self, model: str | None = None):
        import anthropic  # imported here so tests do not need the package

        # The SDK reads ANTHROPIC_API_KEY (or an `ant auth login` profile) by itself.
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("CLAUDE_MODEL", DEFAULT_MODEL)
        # low / medium / high / xhigh / max. Opus 5.5 default is medium.
        self.effort = os.environ.get("CLAUDE_EFFORT", "medium")
        self.name = f"claude:{self.model}"

    def _create(self, messages: list, system: str | None, what: str = "generate", **extra):
        prompt = messages[0]["content"] if messages else ""
        with model_call(self.name, what, prompt, system) as info:
            resp = self._send(messages, system, **extra)
            u = resp.usage
            info["text"] = "".join(b.text for b in resp.content if b.type == "text")
            info["input_tokens"] = (
                u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
            )
            info["output_tokens"] = u.output_tokens
            tool_use = getattr(u, "server_tool_use", None)
            info["searches"] = (getattr(tool_use, "web_search_requests", 0) or 0) if tool_use else 0
            info["extra"] = f"stop={resp.stop_reason}"
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"Claude refused: {resp.stop_details}")
        return resp

    def _send(self, messages: list, system: str | None, **extra):
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=system or "",
            messages=messages,
            output_config={"effort": self.effort},
            # if a safety filter declines, the API retries on another model by itself
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **extra,
        )

    def generate(self, prompt: str, system: str | None = None, json: bool = False) -> str:
        if json:
            prompt += "\n\nReturn only the JSON object. No code fences, no other text."
        resp = self._create([{"role": "user", "content": prompt}], system, "generate" + (" json" if json else ""))
        return "".join(b.text for b in resp.content if b.type == "text")

    def research(self, prompt: str, system: str | None = None) -> str:
        messages = [{"role": "user", "content": prompt}]
        blocks = []
        for i in range(5):  # a long search can stop with "pause_turn"; send it back to continue
            what = "research (web search)" + (f" continue {i}" if i else "")
            resp = self._create(messages, system, what, tools=WEB_TOOLS)
            blocks += resp.content
            if resp.stop_reason != "pause_turn":
                break
            messages = [messages[0], {"role": "assistant", "content": blocks}]
        text, links = [], []
        for b in blocks:
            if b.type == "text":
                text.append(b.text)
                for c in getattr(b, "citations", None) or []:
                    if getattr(c, "url", None):
                        links.append((c.url, getattr(c, "title", "")))
        return "".join(text) + links_section(links)
