"""My answers to a job's application form: wiki/jobs/<slug>/application.md

Easy to edit by hand:

    ---
    title: Application answers
    ---

    ## Q: Why are you interested in this role?

    I want to work on ...

    ### Notes

    - They may ask: "Which project are you most proud of?"

The notes are for me (gaps, what they may ask in the interview). They are NOT sent to the
model as facts in resumes, but they ARE shown in the interview sheet and the practice file.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

import frontmatter

FILE = "application.md"


@dataclass
class Answer:
    question: str
    answer: str
    notes: str = ""

    @property
    def gaps(self) -> list[str]:
        """[Square brackets] in the answer: things I still have to fill."""
        return re.findall(r"\[([^\]]+)\]", self.answer)

    def as_dict(self) -> dict:
        return {**asdict(self), "gaps": self.gaps, "chars": len(self.answer)}


def parse(md: str) -> list[Answer]:
    body = re.sub(r"^---\n.*?\n---\n", "", md or "", flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    parts = re.split(r"^##\s+Q:\s*(.+?)\s*$", body, flags=re.M)
    out = []
    for i in range(1, len(parts) - 1, 2):
        answer, notes = _split_notes(parts[i + 1])
        out.append(Answer(parts[i].strip(), answer.strip(), notes.strip()))
    return out


def _split_notes(text: str) -> tuple[str, str]:
    """Answer text, and the text under '### Notes' (if any)."""
    m = re.search(r"^###\s+Notes\s*$", text, flags=re.M)
    if not m:
        return text, ""
    return text[: m.start()], text[m.end():]


def dumps(answers: list[Answer], meta: dict | None = None) -> str:
    blocks = []
    for a in answers:
        block = f"## Q: {' '.join(a.question.split())}\n\n{a.answer.strip()}\n"
        if a.notes.strip():
            block += f"\n### Notes\n\n{a.notes.strip()}\n"
        blocks.append(block)
    post = frontmatter.Post("\n".join(blocks), **(meta or {"title": "Application answers"}))
    return frontmatter.dumps(post, sort_keys=False) + "\n"


def load(folder: Path) -> list[Answer]:
    f = Path(folder) / FILE
    return parse(f.read_text()) if f.exists() else []


def save(folder: Path, answers: list[Answer]) -> Path:
    f = Path(folder) / FILE
    meta = frontmatter.load(f).metadata if f.exists() else {"title": "Application answers"}
    f.write_text(dumps([a for a in answers if a.question.strip()], meta))
    return f


def as_text(answers: list[Answer], with_notes: bool = True) -> str:
    """Plain text: question, answer, notes. For downloads and the practice file."""
    out = []
    for i, a in enumerate(answers, 1):
        out.append(f"Q{i}. {a.question}\n\n{a.answer}\n")
        if with_notes and a.notes:
            out.append(f"   NOTES:\n" + "\n".join("   " + line for line in a.notes.splitlines()) + "\n")
    return "\n".join(out).strip() + "\n" if out else ""
