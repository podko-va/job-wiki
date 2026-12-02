"""OpenAI provider. Needs OPENAI_API_KEY (in .env)."""

from __future__ import annotations

import os

from ..applog import model_call
from .base import links_section


def _tokens(resp) -> dict:
    """output_tokens already includes reasoning tokens."""
    u = getattr(resp, "usage", None)
    return {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens} if u else {}

DEFAULT_MODEL = "gpt-5"


class OpenAILLM:
    def __init__(self, model: str | None = None):
        from openai import OpenAI  # imported here so tests do not need the package

        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set. Put it in .env")
        self.client = OpenAI()
        self.model = model or os.environ.get("OPENAI_MODEL", DEFAULT_MODEL)
        self.name = f"openai:{self.model}"

    def generate(self, prompt: str, system: str | None = None, json: bool = False) -> str:
        kwargs = {}
        if json:
            kwargs["text"] = {"format": {"type": "json_object"}}
        with model_call(self.name, "generate" + (" json" if json else ""), prompt, system) as info:
            resp = self.client.responses.create(
                model=self.model,
                instructions=system,
                input=prompt,
                **kwargs,
            )
            info.update(text=resp.output_text or "", **_tokens(resp))
        return resp.output_text or ""

    def research(self, prompt: str, system: str | None = None) -> str:
        with model_call(self.name, "research (web search)", prompt, system) as info:
            resp = self.client.responses.create(
                model=self.model,
                instructions=system,
                input=prompt,
                tools=[{"type": "web_search"}],
            )
            searches = sum(1 for item in resp.output if item.type == "web_search_call")
            info.update(text=resp.output_text or "", searches=searches, **_tokens(resp))
        links = []
        for item in resp.output:
            for part in getattr(item, "content", None) or []:
                for a in getattr(part, "annotations", None) or []:
                    if a.type == "url_citation":
                        links.append((a.url, a.title))
        return (resp.output_text or "") + links_section(links)
