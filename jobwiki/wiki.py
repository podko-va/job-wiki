"""Load the markdown wiki into memory.

Layout:
    wiki/me/resume-master.md
    wiki/me/stories/*.md
    wiki/jobs/<slug>/job.md (+ company.md, notes.md, generated files)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import frontmatter

DEFAULT_ROOT = Path(os.environ.get("JOBWIKI_DIR", "wiki"))


@dataclass
class Page:
    path: Path
    meta: dict
    body: str

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.path.stem)


@dataclass
class Job:
    slug: str
    folder: Path
    meta: dict
    body: str
    files: list[str] = field(default_factory=list)

    @property
    def keywords(self) -> list[str]:
        return [str(k) for k in self.meta.get("keywords", [])]


def read_page(path: Path) -> Page:
    post = frontmatter.load(path)
    return Page(path=path, meta=dict(post.metadata), body=post.content)


def load_stories(root: Path = DEFAULT_ROOT) -> list[Page]:
    folder = root / "me" / "stories"
    return [read_page(p) for p in sorted(folder.glob("*.md"))]


def load_resume(root: Path = DEFAULT_ROOT) -> Page:
    return read_page(root / "me" / "resume-master.md")


def load_jobs(root: Path = DEFAULT_ROOT) -> list[Job]:
    jobs = []
    for job_md in sorted((root / "jobs").glob("*/job.md")):
        page = read_page(job_md)
        folder = job_md.parent
        jobs.append(
            Job(
                slug=folder.name,
                folder=folder,
                meta=page.meta,
                body=page.body,
                files=sorted(p.name for p in folder.glob("*.md")),
            )
        )
    return jobs


def get_job(slug: str, root: Path = DEFAULT_ROOT) -> Job:
    for job in load_jobs(root):
        if job.slug == slug:
            return job
    raise KeyError(f"No job '{slug}' in {root / 'jobs'}")
