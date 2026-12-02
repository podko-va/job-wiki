"""Resume for one job, compared with my master resume. No model call.

For each line of the job resume it says what happened to my master text:

    kept       same words
    reordered  same words, different order (for example, skills in a line)
    shortened  my words, some cut out
    changed    my bullet, a few words swapped (shows old -> new)
    rewritten  big changes: check it is still true
    new        not in my master resume: check it carefully

Also: bullets that were cut, bullets that moved up, and the job's skills
found in the resume (highlighted on the page, in .docx and .html).
"""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from .events import parse_match
from .export import strip_comments

STATUS_TEXT = {
    "kept": "kept",
    "reordered": "same words, new order",
    "shortened": "shortened",
    "changed": "words changed",
    "rewritten": "rewritten: check it",
    "new": "NOT in my master: check it",
}


# ---------- parse a resume ----------

@dataclass
class Line:
    kind: str            # h1 | h2 | h3 | bullet | text
    text: str
    section: str = ""    # "## ..." title
    job: str = ""        # "### ..." title (the job or role)
    index: int = 0       # position of the bullet under its section/job
    # filled by compare():
    status: str = ""
    master: str = ""     # the master text it came from
    moved_from: int | None = None
    swaps: list[tuple[str, str]] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    merged: list[str] = field(default_factory=list)  # other master bullets joined into this one


def _body(md: str) -> str:
    md = re.sub(r"^---\n.*?\n---\n", "", md or "", flags=re.S)
    return strip_comments(md)


def parse_resume(md: str) -> list[Line]:
    lines: list[Line] = []
    section = job = ""
    counter: dict[tuple[str, str], int] = {}
    for raw in _body(md).splitlines():
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", s)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            if level == 1:
                lines.append(Line("h1", title))
            elif level == 2:
                section, job = title, ""
                lines.append(Line("h2", title, section=section))
            else:
                job = title
                lines.append(Line("h3", title, section=section, job=job))
            continue
        b = re.match(r"^[-*+]\s+(.*)", s)
        key = (section, job)
        counter[key] = counter.get(key, 0) + 1
        lines.append(Line("bullet" if b else "text", (b.group(1) if b else s).strip(),
                          section=section, job=job, index=counter[key]))
    return lines


# ---------- compare with the master ----------

def _words(text: str) -> list[str]:
    """Lowercase words without punctuation around them ("requirements." == "requirements")."""
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\*\*|__|`", "", text).lower()
    words = (w.strip(".,;:!?()[]\"'") for w in text.split())
    return [w for w in words if w and re.search(r"\w", w)]


def _norm_title(title: str) -> str:
    return " ".join(_words(title))


def _classify(new: str, old: str) -> tuple[str, float, list[tuple[str, str]]]:
    a, b = _words(old), _words(new)
    if a == b:
        return "kept", 1.0, []
    if sorted(a) == sorted(b):
        return "reordered", 1.0, []
    sm = SequenceMatcher(None, a, b, autojunk=False)
    ratio = sm.ratio()
    ops = [op for op in sm.get_opcodes() if op[0] != "equal"]
    if all(op[0] == "delete" for op in ops):
        return "shortened", ratio, []
    swaps = [(" ".join(a[i1:i2]) or "—", " ".join(b[j1:j2]) or "—") for op, i1, i2, j1, j2 in ops if op != "delete"]
    added = sum(j2 - j1 for op, i1, i2, j1, j2 in ops if op in ("replace", "insert"))
    if ratio >= 0.75 and added <= max(4, len(b) // 6):
        return "changed", ratio, swaps
    if ratio >= 0.35:
        return "rewritten", ratio, swaps
    return "new", ratio, []


def compare(job_md: str, master_md: str) -> tuple[list[Line], list[Line]]:
    """Return (job resume lines with status, master bullets that were cut)."""
    lines = parse_resume(job_md)
    master = [l for l in parse_resume(master_md) if l.kind in ("bullet", "text")]
    used: set[int] = set()

    def same_place(l: Line, m: Line) -> bool:
        return _norm_title(l.section) == _norm_title(m.section) and _norm_title(l.job) == _norm_title(m.job)

    for line in lines:
        if line.kind not in ("bullet", "text") or not line.section:
            continue  # the header (name, contacts) comes from the frontmatter, not compared
        best, best_score, best_result = None, 0.0, None
        for i, m in enumerate(master):
            if i in used:
                continue
            status, ratio, swaps = _classify(line.text, m.text)
            score = ratio + (0.05 if same_place(line, m) else 0)
            if status == "kept":
                score = 2
            if score > best_score:
                best, best_score, best_result = i, score, (status, swaps)
        if best is None or best_result[0] == "new":
            line.status = "new"
            continue
        used.add(best)
        m = master[best]
        line.status, line.swaps = best_result
        line.master = m.text
        if line.kind == "bullet" and same_place(line, m) and line.index < m.index:
            line.moved_from = m.index

    # a rewritten or new line can join 2 master bullets: find the other ones it uses
    for line in lines:
        if line.status not in ("rewritten", "new"):
            continue
        new_list = _words(line.text)
        new_words = set(new_list)
        for i, m in enumerate(master):
            if i in used or m.kind != "bullet":
                continue
            old = _words(m.text)
            if not old:
                continue
            share = sum(w in new_words for w in old) / len(old)
            run = SequenceMatcher(None, old, new_list, autojunk=False).find_longest_match().size
            if share >= 0.4 or run >= 4:  # many of its words, or 4+ words in a row
                used.add(i)
                line.merged.append(m.text)
                if line.status == "new":
                    line.status = "rewritten"

    cut = [m for i, m in enumerate(master) if i not in used and m.kind == "bullet"]
    return lines, cut


# ---------- job skills ----------

def job_terms(job_meta: dict, match_md: str = "") -> list[str]:
    """Short skill words from the job: keywords, short must/nice-to-haves, short match rows."""
    terms: list[str] = []
    for key in ("keywords", "must_have", "nice_to_have"):
        for t in job_meta.get(key) or []:
            t = str(t).strip()
            if t and len(t.split()) <= 3:
                terms.append(t)
    _, skills = parse_match(match_md)
    terms += [s["requirement"] for s in skills if len(s["requirement"].split()) <= 3]
    # keep the short form: "kubernetes" covers "Kubernetes in production"
    seen, short = set(), []
    for t in sorted(terms, key=len):
        low = t.lower()
        if low in seen or any(re.search(r"(?<![\w-])" + re.escape(x) + r"(?![\w-])", low) for x in seen):
            continue
        seen.add(low)
        short.append(t)
    return sorted(short, key=len, reverse=True)  # long first: "ai agents" before "ai"


def _term_regex(terms: list[str]) -> re.Pattern | None:
    if not terms:
        return None
    parts = [r"(?<![\w-])" + re.escape(t) + r"(?![\w-])" for t in terms]
    return re.compile("|".join(parts), re.I)


def segments(text: str, rx: re.Pattern | None) -> list[tuple[str, bool, bool]]:
    """Split a line into (text, bold, highlighted) pieces. Handles **bold** and [text](url)."""
    text = re.sub(r"\[([^\]]+)\]\((\S+?)\)", r"\1 (\2)", text)
    out = []
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        bold = i % 2 == 1
        pos = 0
        for m in rx.finditer(part) if rx else []:
            if m.start() > pos:
                out.append((part[pos:m.start()], bold, False))
            out.append((m.group(0), bold, True))
            pos = m.end()
        if pos < len(part):
            out.append((part[pos:], bold, False))
    return [s for s in out if s[0]]


@dataclass
class Report:
    lines: list[Line]
    cut: list[Line]
    terms: list[str]
    found: dict[str, int]       # job skill -> how many times in my job resume
    missing: list[str]          # job skills not in my job resume
    score: str
    have: list[str]
    partly: list[str]
    no: list[str]
    counts: dict[str, int]
    rx: re.Pattern | None
    name: str
    company: str
    role: str

    @property
    def coverage(self) -> int:
        return round(100 * len(self.found) / len(self.terms)) if self.terms else 0


def build_report(job, root: Path) -> Report:
    folder = job.folder
    resume_md = (folder / "resume.md").read_text()
    master_md = (Path(root) / "me" / "resume-master.md").read_text()
    match_md = (folder / "match.md").read_text() if (folder / "match.md").exists() else ""

    lines, cut = compare(resume_md, master_md)
    terms = job_terms(job.meta, match_md)
    rx = _term_regex(terms)
    plain = " ".join(l.text for l in lines)
    found = {}
    for t in terms:
        n = len(re.findall(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])", plain, re.I))
        if n:
            found[t] = n
    for l in lines:
        if rx and l.kind in ("bullet", "text"):
            hits = {m.group(0).lower() for m in rx.finditer(l.text)}
            l.skills = sorted(hits)
    score, skills = parse_match(match_md)
    counts: dict[str, int] = {}
    for l in lines:
        if l.status:
            counts[l.status] = counts.get(l.status, 0) + 1
    counts["cut"] = len(cut)
    counts["moved up"] = sum(1 for l in lines if l.moved_from)
    h1 = next((l.text for l in lines if l.kind == "h1"), "")
    return Report(
        lines=lines, cut=cut, terms=terms, found=found,
        missing=[t for t in terms if t not in found], score=score,
        have=[s["requirement"] for s in skills if s["match"] == "yes"],
        partly=[s["requirement"] for s in skills if s["match"] == "partly"],
        no=[s["requirement"] for s in skills if s["match"] == "no"],
        counts=counts, rx=rx, name=h1,
        company=str(job.meta.get("company") or ""), role=str(job.meta.get("role") or ""),
    )


# ---------- exports ----------

def _tag(line: Line) -> str:
    tags = [STATUS_TEXT.get(line.status, line.status)]
    if line.merged:
        tags.append(f"joins {len(line.merged) + 1} master bullets")
    if line.moved_from:
        tags.append(f"moved up from #{line.moved_from}")
    return ", ".join(tags)


def changes_txt(r: Report) -> str:
    out = [f"RESUME CHANGES FOR {r.company.upper()} - {r.role}", ""]
    out.append("MATCH")
    if r.score:
        out.append(f"Score: {r.score}")
    out.append(f"Job skills in this resume: {len(r.found)} of {len(r.terms)} ({r.coverage}%)")
    if r.found:
        out.append("  Found: " + ", ".join(r.found))
    if r.missing:
        out.append("  Not in this resume: " + ", ".join(r.missing))
    for title, items in (("I have", r.have), ("Partly", r.partly), ("Missing", r.no)):
        if items:
            out.append(f"  {title}: " + "; ".join(items))
    out.append("")
    out.append("SUMMARY OF CHANGES: " + ", ".join(f"{k} {v}" for k, v in r.counts.items() if v))
    warn = [l for l in r.lines if l.status in ("rewritten", "new")]
    if warn:
        out += ["", "!!! CHECK THESE: they are not word for word from my master resume"]
        for l in warn:
            out.append(f"  - [{_tag(l)}] {l.text}")
            for m in ([l.master] if l.master else []) + l.merged:
                out.append(f"      master: {m}")
    out.append("")

    for l in r.lines:
        if l.kind == "h1":
            continue
        if l.kind == "h2":
            out += ["", l.text.upper()]
        elif l.kind == "h3":
            out += ["", l.text]
        else:
            text = re.sub(r"\*\*(.+?)\*\*", r"\1", l.text)
            out.append(f"- {text}" if l.kind == "bullet" else text)
            if not l.status:
                continue
            out.append(f"    [{_tag(l)}]" + (f"  skills: {', '.join(l.skills)}" if l.skills else ""))
            if l.status == "changed":
                for old, new in l.swaps:
                    out.append(f"      {old}  ->  {new}")
            if l.status in ("shortened", "rewritten") and l.master:
                out.append(f"      master: {re.sub(r'[*][*]', '', l.master)}")
            for m in l.merged:
                out.append(f"      + merged with master: {m}")

    if r.cut:
        out += ["", "CUT FROM MY MASTER RESUME (not in this version)"]
        last = None
        for c in r.cut:
            where = c.job or c.section
            if where != last:
                out.append(f"  {where}")
                last = where
            out.append(f"    - {c.text}")
    return "\n".join(out).rstrip() + "\n"


def html_line(text: str, r: Report, highlight: bool = True) -> str:
    out = []
    for piece, bold, hit in segments(text, r.rx if highlight else None):
        s = html.escape(piece)
        if hit:
            s = f"<mark>{s}</mark>"
        if bold:
            s = f"<b>{s}</b>"
        out.append(s)
    return "".join(out)


def to_docx(r: Report, highlight: bool = True) -> bytes:
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX
    from docx.shared import Pt

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    def add_runs(par, text: str):
        for piece, bold, hit in segments(text, r.rx if highlight else None):
            run = par.add_run(piece)
            run.bold = bold or None
            if hit:
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    for l in r.lines:
        if l.kind == "h1":
            doc.add_heading(l.text, level=0)
        elif l.kind == "h2":
            doc.add_heading(l.text, level=1)
        elif l.kind == "h3":
            doc.add_heading(l.text, level=2)
        elif l.kind == "bullet":
            add_runs(doc.add_paragraph(style="List Bullet"), l.text)
        else:
            add_runs(doc.add_paragraph(), l.text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
