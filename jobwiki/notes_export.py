"""Download my notes as plain text: per job, all form answers, and everything in one .zip.

No model call. Built from the files in wiki/ and the event database.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from pathlib import Path

from . import application as app_answers
from . import events as ev_db
from .export import md_to_txt
from .wiki import Job, load_jobs, load_stories

LINE = "=" * 60


def _title(text: str) -> str:
    return f"\n{LINE}\n{text}\n{LINE}\n"


def _sections(md: str) -> dict[str, str]:
    parts = re.split(r"^##\s+(.+?)\s*$", re.sub(r"<!--.*?-->", "", md or "", flags=re.S), flags=re.M)
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def _read(job: Job, name: str) -> str:
    f = job.folder / name
    return f.read_text() if f.exists() else ""


def job_notes_txt(job: Job, root: Path) -> str:
    m = job.meta
    out = [f"NOTES: {m.get('company') or job.slug} - {m.get('role') or ''}",
           f"Made on {date.today().isoformat()}", ""]
    for key in ("status", "added", "applied", "applied_via", "link"):
        if m.get(key):
            out.append(f"{key.replace('_', ' ').capitalize()}: {m[key]}")

    events = ev_db.list_events(root, job_slug=job.slug)
    sent = [e for e in events if e["kind"] == "sent"]
    if sent:
        out.append(_title("WHAT I SENT"))
        for e in sent:
            parts = [n for n, f in (("resume", "resume"), ("cover letter", "cover_letter")) if e.get(f)]
            if e.get("application"):
                parts.append(f"{len(e['application'])} form answers")
            out.append(f"- {e['created_at'][:10]}: {', '.join(parts) or 'nothing saved'} (event #{e['id']})")

    answers = app_answers.load(job.folder)
    if answers:
        out.append(_title("MY APPLICATION FORM ANSWERS (with my notes)"))
        out.append(app_answers.as_text(answers, with_notes=True))

    fit = _read(job, "fit.md")
    if fit.strip():
        out.append(_title("WHY WE FIT"))
        out.append(md_to_txt(fit).strip())

    match = _sections(_read(job, "match.md"))
    if match.get("Score") or match.get("What to improve"):
        out.append(_title("MATCH: SCORE AND WHAT TO IMPROVE"))
        if match.get("Score"):
            out.append("Score: " + md_to_txt(match["Score"]).strip() + "\n")
        if match.get("What to improve"):
            out.append(md_to_txt(match["What to improve"]).strip())

    interview = _read(job, "interview.md")
    if interview.strip():
        out.append(_title("BEFORE THE INTERVIEW"))
        out.append(md_to_txt(interview).strip())

    notes = _read(job, "notes.md")
    if notes.strip():
        out.append(_title("MY OTHER NOTES ABOUT THIS JOB"))
        out.append(md_to_txt(notes).strip())

    if events:
        out.append(_title("HISTORY (events)"))
        for e in events:
            tokens = (e.get("tokens_in") or 0) + (e.get("tokens_out") or 0)
            out.append(f"#{e['id']}  {e['created_at'].replace('T', ' ')[:16]}  {e['kind']:<11} {e['status']:<5}"
                       + (f"  {e['model']}" if e.get("model") else "")
                       + (f"  {tokens:,} tokens" if tokens else ""))
    return "\n".join(out).rstrip() + "\n"


def all_answers_txt(root: Path, q: str = "") -> str:
    out = [f"ALL MY APPLICATION ANSWERS (with notes)" + (f" - search: {q}" if q else ""),
           f"Made on {date.today().isoformat()}"]
    count = 0
    for job in load_jobs(root):
        answers = [a for a in app_answers.load(job.folder)
                   if not q or q.lower() in f"{a.question} {a.answer} {a.notes} {job.meta.get('company', '')}".lower()]
        if not answers:
            continue
        count += len(answers)
        head = f"{job.meta.get('company') or job.slug} - {job.meta.get('role') or ''}"
        if job.meta.get("applied"):
            head += f" (applied {job.meta['applied']})"
        out.append(_title(head))
        out.append(app_answers.as_text(answers, with_notes=True))
    if not count:
        out.append("\n(no answers yet)")
    return "\n".join(out).rstrip() + "\n"


def story_gaps_txt(root: Path) -> str:
    """Open to-dos and [gaps] in my stories: what I still have to fill before interviews."""
    out = ["OPEN GAPS IN MY STORIES", f"Made on {date.today().isoformat()}", ""]
    for page in load_stories(root):
        todo = [str(t) for t in page.meta.get("todo") or []]
        body = re.sub(r"<!--.*?-->", "", page.body, flags=re.S)
        gaps = re.findall(r"\[([^\]\n]+)\]", body)
        if not todo and not gaps:
            continue
        out.append(f"- {page.title} ({page.path.name})")
        out += [f"    to do: {t}" for t in todo]
        out += [f"    gap:   [{g}]" for g in dict.fromkeys(gaps)]
        out.append("")
    if len(out) == 3:
        out.append("No open gaps. Nice!")
    return "\n".join(out).rstrip() + "\n"


def all_notes_zip(root: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("all-answers.txt", all_answers_txt(root))
        z.writestr("open-gaps-in-my-stories.txt", story_gaps_txt(root))
        for job in load_jobs(root):
            z.writestr(f"jobs/{job.slug}-notes.txt", job_notes_txt(job, root))
    return buf.getvalue()
