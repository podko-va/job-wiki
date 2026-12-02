"""Event log: every request (upload, research, generate) is one row in a small SQLite database.

    wiki/events.db    the database (git-ignored, because wiki/ is)
    wiki/events.log   one text line per event, easy to read with `tail`

Each event keeps a snapshot of what I had at that moment: the job post, the company info
with links, the resume and cover letter, the match (which skills I have / miss), the
interview sheet, and a step-by-step log.

    with record(root, "generate", job, provider="claude") as ev:
        ev.log("started")
        ...
        ev.snapshot(job)          # copy the current files into the event
"""

from __future__ import annotations

import io
import json
import re
import sqlite3
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .applog import log as applog
from .applog import usage_sink
from .export import md_to_txt, strip_comments
from .wiki import Job

DB_NAME = "events.db"
LOG_NAME = "events.log"

TEXT_FIELDS = [
    "job_post", "company_info", "fit_for_them", "fit_for_me",
    "resume", "cover_letter", "match", "interview",
]
JSON_FIELDS = ["links", "skills", "research_raw", "usage", "application"]
COLUMNS = [
    "id", "created_at", "kind", "job_slug", "company", "role", "model", "status", "error",
    "duration_s", *TEXT_FIELDS, "links", "score", "skills", "research_raw", "log",
    "usage", "tokens_in", "tokens_out", "application",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,          -- upload | research | generate | application | sent
    job_slug TEXT,
    company TEXT,
    role TEXT,
    model TEXT,
    status TEXT NOT NULL,        -- running | ok | error
    error TEXT,
    duration_s REAL,
    job_post TEXT,
    company_info TEXT,           -- markdown, with links
    resume TEXT,
    cover_letter TEXT,
    match TEXT,                  -- full match.md
    interview TEXT,
    links TEXT,                  -- JSON: [{"provider", "title", "url"}]  proof for the company info
    score TEXT,                  -- "7 / 10, because ..."
    skills TEXT,                 -- JSON: [{"requirement", "match", "proof", "group"}]
    log TEXT
);
CREATE INDEX IF NOT EXISTS events_job ON events(job_slug);
"""

# columns added later: older databases get them on first open
NEW_COLUMNS = {
    "fit_for_them": "TEXT",   # why I am a good fit for them
    "fit_for_me": "TEXT",     # why they are a good fit for me
    "research_raw": "TEXT",   # JSON: {"gemini": "...", "claude": "...", "openai": "..."}
    "usage": "TEXT",          # JSON: one row per model call: model, what, seconds, input/output tokens
    "tokens_in": "INTEGER",   # sum of input tokens of all calls
    "tokens_out": "INTEGER",  # sum of output tokens of all calls
    "application": "TEXT",    # JSON: my answers to their form [{"question", "answer", "notes"}]
}


def _connect(root: Path) -> sqlite3.Connection:
    con = sqlite3.connect(Path(root) / DB_NAME)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(events)")}
    for name, kind in NEW_COLUMNS.items():
        if name not in have:
            con.execute(f"ALTER TABLE events ADD COLUMN {name} {kind}")
    return con


# ---------- parse helpers ----------

_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_BARE = re.compile(r"(?<![(\[])\bhttps?://[^\s)>\]]+")


def find_links(md: str) -> list[dict]:
    """All links in the text: [title](url) and bare URLs. No duplicates."""
    seen, out = set(), []
    for title, url in _LINK.findall(md or ""):
        if url not in seen:
            seen.add(url)
            out.append({"title": title, "url": url})
    for url in _BARE.findall(_LINK.sub("", md or "")):
        url = url.rstrip(".,;")
        if url not in seen:
            seen.add(url)
            out.append({"title": url, "url": url})
    return out


def parse_match(md: str) -> tuple[str, list[dict]]:
    """From match.md: the score line, and each requirement row (Yes / Partly / No)."""
    md = strip_comments(md or "")
    score = ""
    m = re.search(r"^##\s*Score\s*\n+(.+)", md, flags=re.M)
    if m:
        score = m.group(1).strip()

    skills, group = [], ""
    for line in md.splitlines():
        h = re.match(r"^##\s*(.+)", line)
        if h:
            group = h.group(1).strip()
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.strip().startswith("|") or len(cells) < 2:
            continue
        verdict = cells[1].strip("* ").lower()
        if verdict.startswith("yes"):
            match = "yes"
        elif verdict.startswith("partly") or verdict.startswith("partial"):
            match = "partly"
        elif verdict.startswith("no"):
            match = "no"
        else:  # header row or --- row
            continue
        skills.append({
            "requirement": cells[0],
            "match": match,
            "proof": cells[2] if len(cells) > 2 else "",
            "group": group,
        })
    return score, skills


# ---------- writing events ----------

class Event:
    def __init__(self, root: Path, event_id: int):
        self.root = Path(root)
        self.id = event_id
        self.lines: list[str] = []
        self.fields: dict = {}
        self.listeners: list = []
        self.usage: list[dict] = []  # one row per model call (see applog.model_call)

    def add_call(self, call: dict) -> None:
        """Called by applog.model_call after each model request (also from other threads)."""
        self.usage.append(call)
        short = call["model"].split(":")[0]
        if call["ok"]:
            self.log(f"tokens: {short} {call['what']}: in {call['input_tokens']:,}, "
                     f"out {call['output_tokens']:,}, {call['seconds']}s"
                     + (f", {call['searches']} web searches" if call["searches"] else ""))
        else:
            self.log(f"tokens: {short} {call['what']}: failed after {call['seconds']}s")

    def log(self, message: str) -> None:
        self.lines.append(f"{datetime.now():%H:%M:%S}  {message}")
        applog.info(f"event #{self.id}: {message}")
        for listener in self.listeners:  # for example, the progress bar
            listener(message)

    def set(self, **fields) -> None:
        self.fields.update(fields)

    def snapshot(self, job: Job, outputs: list[str] | None = None) -> None:
        """Copy the job's current files into the event."""
        def read(name: str) -> str:
            f = job.folder / name
            return f.read_text() if f.exists() else ""

        research = read("company-research.md")
        mine = read("company.md")
        company_info = research or mine
        if research and _body(mine):
            company_info = "## My own notes\n\n" + _body(mine) + "\n\n## From the web\n\n" + research

        # raw research of each model, and links split by model
        raw, links, seen = {}, [], set()
        folder = job.folder / "research"
        for f in sorted(folder.glob("*.md")) if folder.exists() else []:
            raw[f.stem] = f.read_text()
            for l in find_links(raw[f.stem]):
                if (f.stem, l["url"]) not in seen:
                    seen.add((f.stem, l["url"]))
                    links.append({"provider": f.stem, **l})
        known = {l["url"] for l in links}
        links += [{"provider": "notes" if not research else "summary", **l}
                  for l in find_links(company_info) if l["url"] not in known]
        self.set(job_post=job.body, company_info=company_info, links=links, research_raw=raw)

        from .application import load as load_answers

        self.set(application=[a.as_dict() for a in load_answers(job.folder)])

        fit = dict(_sections(read("fit.md")))
        self.set(fit_for_them=fit.get("Why I am a good fit for them", ""),
                 fit_for_me=fit.get("Why they are a good fit for me", ""))

        files = {"resume": "resume.md", "cover_letter": "cover-letter.md",
                 "match": "match.md", "interview": "interview.md"}
        for field, name in files.items():
            if outputs is None or name[:-3] in outputs:
                self.set(**{field: read(name)})
        if self.fields.get("match"):
            score, skills = parse_match(self.fields["match"])
            self.set(score=score, skills=skills)


def _sections(md: str) -> list[tuple[str, str]]:
    parts = re.split(r"^##\s+(.+?)\s*$", strip_comments(md or ""), flags=re.M)
    return [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def _body(md: str) -> str:
    """Text after the frontmatter, without comments."""
    md = re.sub(r"^---\n.*?\n---\n", "", md or "", flags=re.S)
    return strip_comments(md).strip()


@contextmanager
def record(root: Path, kind: str, job: Job | None = None, model: str = ""):
    """Write an event row. If the block fails, the event is saved with status=error."""
    root = Path(root)
    start = time.monotonic()
    with _connect(root) as con:
        cur = con.execute(
            "INSERT INTO events (created_at, kind, job_slug, company, role, model, status)"
            " VALUES (?, ?, ?, ?, ?, ?, 'running')",
            (
                datetime.now().isoformat(timespec="seconds"), kind,
                job.slug if job else None,
                str(job.meta.get("company") or "") if job else "",
                str(job.meta.get("role") or "") if job else "",
                model,
            ),
        )
        event_id = cur.lastrowid
    con.close()

    ev = Event(root, event_id)
    ev.log(f"{kind} started" + (f" with {model}" if model else ""))
    status, error = "ok", None
    sink_token = usage_sink.set(ev)  # model calls in this block report their tokens to ev
    try:
        yield ev
    except Exception as e:
        status, error = "error", f"{type(e).__name__}: {e}"
        ev.log(f"ERROR {error}")
        raise
    finally:
        usage_sink.reset(sink_token)
        duration = round(time.monotonic() - start, 1)
        if ev.usage:
            t_in, t_out = usage_totals(ev.usage)["all"]["input"], usage_totals(ev.usage)["all"]["output"]
            ev.log(f"tokens total: in {t_in:,}, out {t_out:,}, {len(ev.usage)} model calls")
        ev.log(f"{kind} {status} in {duration}s")
        _finish(root, ev, status, error, duration)


def _finish(root: Path, ev: Event, status: str, error: str | None, duration: float) -> None:
    values = dict(ev.fields)
    for key in JSON_FIELDS:
        if key in values:
            values[key] = json.dumps(values[key], ensure_ascii=False)
    totals = usage_totals(ev.usage)["all"]
    values.update(
        status=status, error=error, duration_s=duration, log="\n".join(ev.lines),
        usage=json.dumps(ev.usage, ensure_ascii=False),
        tokens_in=totals["input"], tokens_out=totals["output"],
    )
    values = {k: v for k, v in values.items() if k in COLUMNS and k != "id"}
    with _connect(root) as con:
        con.execute(
            f"UPDATE events SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?",
            (*values.values(), ev.id),
        )
        row = con.execute("SELECT * FROM events WHERE id = ?", (ev.id,)).fetchone()
    con.close()
    with open(root / LOG_NAME, "a") as f:
        f.write(
            f"{row['created_at']}  #{ev.id}  {row['kind']:<8}  {row['status']:<5}  "
            f"{row['job_slug'] or '-'}  {row['model'] or '-'}  {duration}s"
            + (f"  {error}" if error else "") + "\n"
        )


# ---------- reading events ----------

def usage_totals(usage: list[dict]) -> dict:
    """{"all": {...}, "gemini:...": {...}}, each {"input", "output", "total", "calls", "seconds", "searches"}."""
    out: dict[str, dict] = {}
    for call in usage or []:
        for key in ("all", call["model"]):
            t = out.setdefault(key, {"input": 0, "output": 0, "total": 0, "calls": 0, "seconds": 0.0, "searches": 0})
            t["input"] += call["input_tokens"]
            t["output"] += call["output_tokens"]
            t["total"] += call["input_tokens"] + call["output_tokens"]
            t["calls"] += 1
            t["seconds"] = round(t["seconds"] + call["seconds"], 1)
            t["searches"] += call.get("searches", 0)
    out.setdefault("all", {"input": 0, "output": 0, "total": 0, "calls": 0, "seconds": 0.0, "searches": 0})
    return out


def usage_txt(usage: list[dict]) -> str:
    """Tokens table as plain text, for the .zip."""
    lines = [f"{'MODEL':<32} {'WHAT':<34} {'IN':>9} {'OUT':>9} {'SEC':>6}  OK"]
    for c in usage or []:
        lines.append(f"{c['model']:<32} {c['what'][:34]:<34} {c['input_tokens']:>9,} {c['output_tokens']:>9,} "
                     f"{c['seconds']:>6}  {'yes' if c['ok'] else 'NO'}")
    lines.append("")
    for model, t in usage_totals(usage).items():
        lines.append(f"TOTAL {model:<26} calls {t['calls']:>3}  in {t['input']:>9,}  out {t['output']:>9,}  "
                     f"all {t['total']:>9,}  {t['seconds']}s")
    return "\n".join(lines) + "\n"


def _decode(row: sqlite3.Row) -> dict:
    ev = dict(row)
    for key in JSON_FIELDS:
        empty = {} if key == "research_raw" else []
        ev[key] = json.loads(ev[key]) if ev.get(key) else empty
    return ev


def get_event(root: Path, event_id: int) -> dict | None:
    with _connect(root) as con:
        row = con.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    con.close()
    return _decode(row) if row else None


def list_events(root: Path, job_slug: str | None = None, q: str = "", limit: int = 500) -> list[dict]:
    sql = "SELECT * FROM events"
    where, args = [], []
    if job_slug:
        where.append("job_slug = ?")
        args.append(job_slug)
    if q:
        where.append("(company LIKE ? OR role LIKE ? OR job_slug LIKE ?)")
        args += [f"%{q}%"] * 3
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    with _connect(root) as con:
        rows = con.execute(sql, (*args, limit)).fetchall()
    con.close()
    return [_decode(r) for r in rows]


# ---------- export ----------

def event_json(ev: dict) -> str:
    return json.dumps(ev, ensure_ascii=False, indent=2)


def match_summary_txt(ev: dict) -> str:
    """Short match: score, then what I have, what is partly there, what is missing."""
    out = [f"Score: {ev.get('score') or '-'}", ""]
    for verdict, title in (("yes", "I HAVE"), ("partly", "PARTLY"), ("no", "MISSING")):
        items = [s for s in ev.get("skills") or [] if s["match"] == verdict]
        out.append(f"{title} ({len(items)})")
        out += [f"- {s['requirement']}" + (f"  ({s['proof']})" if s["proof"] and verdict != "no" else "")
                for s in items] or ["- (none)"]
        out.append("")
    return "\n".join(out)


def links_txt(links: list[dict]) -> str:
    """Links grouped by the model that found them."""
    out, current = [], None
    for l in links:
        provider = l.get("provider") or "links"
        if provider != current:
            out.append(f"\n== {provider} ==")
            current = provider
        out.append(f"{l['title']}\n  {l['url']}")
    return "\n".join(out).strip() + "\n"


def event_zip(ev: dict, extra: dict[str, str] | None = None) -> bytes:
    """Everything in one .zip: log, json, and each field as its own file."""
    slug = ev.get("job_slug") or "event"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("event.json", event_json(ev))
        for name, text in (extra or {}).items():
            z.writestr(name, text)
        z.writestr("log.txt", ev.get("log") or "")
        if ev.get("usage"):
            z.writestr("tokens.txt", usage_txt(ev["usage"]))
        if ev.get("application"):
            from .application import Answer, as_text

            answers = [Answer(a["question"], a["answer"], a.get("notes", "")) for a in ev["application"]]
            z.writestr("application-answers.txt", as_text(answers))
        z.writestr("match-summary.txt", match_summary_txt(ev))
        if ev.get("links"):
            z.writestr("links.txt", links_txt(ev["links"]))
        for provider, text in (ev.get("research_raw") or {}).items():
            z.writestr(f"research-by-{provider}.md", strip_comments(text))
        names = {"job_post": "job-post.txt", "company_info": "company-info.md",
                 "fit_for_them": "why-i-fit-them.txt", "fit_for_me": "why-they-fit-me.txt",
                 "resume": "resume.txt",
                 "cover_letter": "cover-letter.txt", "match": "match.md", "interview": "interview.txt"}
        for field, name in names.items():
            text = ev.get(field)
            if text:
                z.writestr(f"{slug}-{name}", md_to_txt(text) if name.endswith(".txt") else strip_comments(text))
    return buf.getvalue()
