"""Pick the stories that best match a job's keywords. No model, plain Python.

Score per keyword:
    +3  keyword is in the story's `skills` or `lps` tags
    +2  keyword is in the title
    +1  keyword appears in the body
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .wiki import Page

TAG_WEIGHT = 3
TITLE_WEIGHT = 2
BODY_WEIGHT = 1


@dataclass
class Match:
    page: Page
    score: int
    hits: list[str]


def _norm(text: str) -> str:
    return text.strip().lower()


def _contains(text: str, keyword: str) -> bool:
    # whole-word match, so "go" does not match "google"
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None


def score_story(story: Page, keywords: list[str]) -> Match:
    tags = {_norm(str(t)) for key in ("skills", "lps") for t in story.meta.get(key) or []}
    title = _norm(story.title)
    body = _norm(story.body)
    score, hits = 0, []
    for kw in {_norm(k) for k in keywords if k.strip()}:
        s = 0
        if kw in tags:
            s += TAG_WEIGHT
        if _contains(title, kw):
            s += TITLE_WEIGHT
        if _contains(body, kw):
            s += BODY_WEIGHT
        if s:
            score += s
            hits.append(kw)
    return Match(page=story, score=score, hits=sorted(hits))


def pick_stories(stories: list[Page], keywords: list[str], top: int = 3) -> list[Match]:
    matches = [score_story(s, keywords) for s in stories]
    matches = [m for m in matches if m.score > 0]
    matches.sort(key=lambda m: (-m.score, m.page.title))
    return matches[:top]
