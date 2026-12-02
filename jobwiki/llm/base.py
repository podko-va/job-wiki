"""One small interface that every model provider follows."""

from __future__ import annotations

from typing import Protocol


class LLM(Protocol):
    name: str  # for example "gemini:gemini-2.5-flash", written into generated files

    def generate(self, prompt: str, system: str | None = None, json: bool = False) -> str:
        """Send one prompt, get text back. json=True asks the model for raw JSON."""
        ...

    def research(self, prompt: str, system: str | None = None) -> str:
        """Same, but the model may search the web. Returns text + a "## Links" list."""
        ...


def links_section(links: list[tuple[str, str]]) -> str:
    """Real links from the API (not from the model's text), no duplicates."""
    seen, lines = set(), []
    for url, title in links:
        if url and url not in seen:
            seen.add(url)
            lines.append(f"- [{title or url}]({url})")
    return "\n\n## Links the model used\n\n" + "\n".join(lines) if lines else ""
