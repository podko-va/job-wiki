"""Google Gemini provider. Needs GEMINI_API_KEY (in .env)."""

from __future__ import annotations

import os

from ..applog import model_call
from .base import links_section


def _tokens(resp) -> dict:
    """Thinking tokens are paid as output, search prompt tokens as input."""
    u = getattr(resp, "usage_metadata", None)
    if not u:
        return {}
    return {
        "input_tokens": (u.prompt_token_count or 0) + (u.tool_use_prompt_token_count or 0),
        "output_tokens": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0),
    }

DEFAULT_MODEL = "gemini-2.5-flash"


class GeminiLLM:
    def __init__(self, model: str | None = None, api_key: str | None = None, temperature: float = 0.3):
        from google import genai  # imported here so tests do not need the package

        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set. Put it in .env")
        self.client = genai.Client(api_key=key)
        self.model = model or os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)
        self.temperature = temperature
        self.name = f"gemini:{self.model}"

    def generate(self, prompt: str, system: str | None = None, json: bool = False) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=self.temperature,
            response_mime_type="application/json" if json else None,
        )
        with model_call(self.name, "generate" + (" json" if json else ""), prompt, system) as info:
            resp = self.client.models.generate_content(model=self.model, contents=prompt, config=config)
            info.update(text=resp.text or "", **_tokens(resp))
        return resp.text or ""

    def research(self, prompt: str, system: str | None = None) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=self.temperature,
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )
        with model_call(self.name, "research (web search)", prompt, system) as info:
            resp = self.client.models.generate_content(model=self.model, contents=prompt, config=config)
            meta = resp.candidates[0].grounding_metadata if resp.candidates else None
            searches = len(meta.web_search_queries or []) if meta else 0
            info.update(text=resp.text or "", searches=searches, **_tokens(resp))
        links = []
        for cand in resp.candidates or []:
            meta = cand.grounding_metadata
            for chunk in (meta.grounding_chunks or []) if meta else []:
                if chunk.web:
                    links.append((chunk.web.uri, chunk.web.title or chunk.web.domain))
        return (resp.text or "") + links_section(links)
