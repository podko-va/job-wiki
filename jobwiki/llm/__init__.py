"""Pick the model provider.

Default comes from .env: LLM_PROVIDER=gemini | claude | openai
Each provider also reads its own model name: GEMINI_MODEL, CLAUDE_MODEL, OPENAI_MODEL.
"""

from __future__ import annotations

import os

from .base import LLM

PROVIDERS = ["gemini", "claude", "openai"]


def get_llm(provider: str | None = None, model: str | None = None) -> LLM:
    from dotenv import load_dotenv

    load_dotenv()
    provider = (provider or os.environ.get("LLM_PROVIDER") or "gemini").lower()
    if provider == "gemini":
        from .gemini import GeminiLLM

        return GeminiLLM(model=model)
    if provider == "claude":
        from .claude import ClaudeLLM

        return ClaudeLLM(model=model)
    if provider == "openai":
        from .openai import OpenAILLM

        return OpenAILLM(model=model)
    raise ValueError(f"Unknown provider '{provider}'. Use one of: {', '.join(PROVIDERS)}")


__all__ = ["LLM", "PROVIDERS", "get_llm"]
