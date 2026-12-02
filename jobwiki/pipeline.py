"""The pipeline: job post -> analysis -> pick material -> generated files.

    extract(job)   model reads the job post, writes keywords / must_have / ... into job.md
    research(job)  model searches the web about the company -> company-research.md
    research_all(job)  every model searches, then one model (Claude) merges -> company-research.md + fit.md
    generate(job)  model writes resume.md, cover-letter.md, stories.md, match.md, interview.md

Prompts live in ./prompts/*.md and use {{name}} placeholders.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import frontmatter

from .llm.base import LLM
from .select import pick_stories
from .wiki import DEFAULT_ROOT, Job, Page, load_resume, load_stories, read_page

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
OUTPUTS = ["resume", "cover-letter", "stories", "match", "interview"]
RESEARCH_FILE = "company-research.md"   # merged research (or one model's)
RESEARCH_DIR = "research"                # research/<provider>.md, one file per model
FIT_FILE = "fit.md"                      # why I fit them / why they fit me
FIT_SECTIONS = ["Why I am a good fit for them", "Why they are a good fit for me"]
Log = Callable[[str], None]


def _nolog(message: str) -> None:
    pass


ANALYSIS_KEYS = ["keywords", "must_have", "nice_to_have", "tone"]


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text()


def fill(template: str, **values: str) -> str:
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    return template


def parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


# ---------- step 1: read the job post ----------

def extract(job: Job, llm: LLM, root: Path = DEFAULT_ROOT, log: Log = _nolog) -> dict:
    log(f"extract: {llm.name} reads the job post")
    tags = sorted({str(t).lower() for s in load_stories(root) for t in s.meta.get("skills", [])})
    prompt = fill(load_prompt("extract"), job_post=job.body, tags=", ".join(tags) or "(none yet)")
    data = parse_json(llm.generate(prompt, json=True))

    path = job.folder / "job.md"
    post = frontmatter.load(path)
    for key in ANALYSIS_KEYS:
        if key in data:
            post[key] = data[key]
            job.meta[key] = data[key]
    path.write_text(frontmatter.dumps(post, sort_keys=False) + "\n")
    log(f"✓ extract: must_have = {data.get('must_have')}")
    return data


# ---------- step 1b: find company info on the web ----------

def needs_research(job: Job) -> bool:
    """True if I gave no company info and the model did not search yet."""
    if (job.folder / RESEARCH_FILE).exists():
        return False
    company = job.folder / "company.md"
    return not (company.exists() and read_page(company).body.strip())


def research(job: Job, llm: LLM, log: Log = _nolog) -> Path:
    log(f"research: {llm.name} searches the web about {job.meta.get('company') or job.slug}")
    text = _clean(llm.research(_research_prompt(job)))
    header = (
        f"<!-- found on the web by {llm.name} on {datetime.now():%Y-%m-%d %H:%M}."
        " Check it: the model can be wrong. Edit this file if you want. -->\n"
    )
    path = job.folder / RESEARCH_FILE
    _save(path, header + "\n" + text + "\n")
    log(f"✓ research: saved {path.name} ({len(text)} chars, {text.count('](http')} links)")
    return path


def _research_prompt(job: Job) -> str:
    return fill(
        load_prompt("research"),
        company=str(job.meta.get("company") or job.slug),
        role=str(job.meta.get("role") or ""),
        link=str(job.meta.get("link") or "(none)"),
        job_post=job.body,
    )


def _clean(text: str) -> str:
    return re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", text.strip())


def provider_of(llm: LLM) -> str:
    return llm.name.split(":")[0]


def split_sections(md: str) -> list[tuple[str, str]]:
    """'## Title' sections in order: [(title, body), ...]. Text before the first ## is dropped."""
    parts = re.split(r"^##\s+(.+?)\s*$", md, flags=re.M)
    return [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def links_by_provider(job: Job) -> dict[str, list[dict]]:
    """Links in each research/<provider>.md: {"gemini": [{"title", "url"}], ...}."""
    from .events import find_links

    folder = job.folder / RESEARCH_DIR
    if not folder.exists():
        return {}
    return {f.stem: find_links(f.read_text()) for f in sorted(folder.glob("*.md"))}


def _links_md(links: dict[str, list[dict]]) -> str:
    out = ["## All links by model", ""]
    for provider, items in links.items():
        out.append(f"### {provider} ({len(items)})")
        out += [f"- [{l['title']}]({l['url']})" for l in items] or ["- (none)"]
        out.append("")
    return "\n".join(out)


def research_all(
    job: Job,
    llms: list[LLM],
    merger: LLM,
    root: Path = DEFAULT_ROOT,
    log: Log = _nolog,
) -> dict[str, Path]:
    """Every model searches the web at the same time. Then `merger` joins the results.

    Writes research/<provider>.md (raw, one per model), company-research.md (merged),
    fit.md (why I fit them, why they fit me). A model that fails is skipped.
    """
    import contextvars
    from concurrent.futures import ThreadPoolExecutor, as_completed

    prompt = _research_prompt(job)
    company = str(job.meta.get("company") or job.slug)
    folder = job.folder / RESEARCH_DIR
    folder.mkdir(parents=True, exist_ok=True)

    def one(llm: LLM) -> tuple[LLM, str | None, str | None]:
        try:
            return llm, _clean(llm.research(prompt)), None
        except Exception as e:  # one broken model should not stop the others
            return llm, None, f"{type(e).__name__}: {e}"

    log(f"research: {', '.join(l.name for l in llms)} search the web about {company} (at the same time)")
    found: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=len(llms) or 1) as pool:
        # copy_context: each thread still reports its tokens to the running event
        futures = [pool.submit(contextvars.copy_context().run, one, llm) for llm in llms]
        for future in as_completed(futures):
            llm, text, error = future.result()
            if error:
                log(f"✗ research: {llm.name} FAILED: {error}")
                continue
            path = folder / f"{provider_of(llm)}.md"
            header = f"<!-- found on the web by {llm.name} on {datetime.now():%Y-%m-%d %H:%M} -->\n"
            _save(path, header + "\n" + text + "\n")
            found[provider_of(llm)] = text
            log(f"✓ research: {llm.name} found {len(text)} chars, {text.count('](http')} links")
    if not found:
        raise RuntimeError("No model could search the web. See the log for each error.")

    research_text = "\n".join(
        _section(f"SOURCE: WEB RESEARCH BY {p}", t) for p, t in found.items()
    )
    sources, _ = build_sources(job, root, top=4, with_research=False)
    merge_prompt = fill(
        load_prompt("research-merge"), company=company, role=str(job.meta.get("role") or ""),
        job_post=job.body, research=research_text, sources=sources,
    )
    log(f"merge: {merger.name} joins {len(found)} research results")
    merged = _clean(merger.generate(merge_prompt, system=load_prompt("rules")))

    sections = split_sections(merged)
    fit = [(t, b) for t, b in sections if t in FIT_SECTIONS]
    facts = [(t, b) for t, b in sections if t not in FIT_SECTIONS] or [("Summary", merged)]
    links = links_by_provider(job)
    stamp = f"{datetime.now():%Y-%m-%d %H:%M}"

    company_md = (
        f"<!-- found on the web by {merger.name} on {stamp} | merged from: {', '.join(found)}."
        " Check it: models can be wrong. [gemini] [claude] [openai] = which model found it. -->\n\n"
        + "\n\n".join(f"## {t}\n\n{b}" for t, b in facts)
        + "\n\n" + _links_md(links) + "\n"
    )
    fit_md = (
        f"<!-- generated by {merger.name} on {stamp} | from my sources + research -->\n\n"
        + "\n\n".join(f"## {t}\n\n{b}" for t, b in fit) + "\n"
    )
    paths = {"company": job.folder / RESEARCH_FILE, "fit": job.folder / FIT_FILE}
    _save(paths["company"], company_md)
    _save(paths["fit"], fit_md)
    warnings = unknown_numbers("\n".join(b for _, b in fit), sources + research_text)
    if warnings:
        log(f"merge: CHECK numbers in fit.md not in sources: {', '.join(warnings)}")
    log(f"✓ merge: saved {RESEARCH_FILE}, {FIT_FILE}, {len(links)} link lists")
    return paths


# ---------- step 2: collect what the model may use ----------

def _section(title: str, text: str) -> str:
    return f"=== {title} ===\n{text.strip()}\n"


HIDDEN_META = {"todo"}  # notes for me, never sent to the model


def _page_text(page: Page) -> str:
    meta = "\n".join(
        f"{k}: {v}" for k, v in page.meta.items() if k not in HIDDEN_META and v not in (None, "", [])
    )
    body = re.sub(r"<!--.*?-->", "", page.body, flags=re.S)  # comments are notes for me
    return f"{meta}\n\n{body}".strip()


def build_sources(
    job: Job, root: Path, top: int | None, with_research: bool = True
) -> tuple[str, list[str]]:
    """Return the SOURCE block for prompts, and the titles of the picked stories.

    top=None means all stories (for the interview sheet).
    with_research=False leaves out company-research.md (the merge step makes a new one).
    """
    parts = [_section("SOURCE: MASTER RESUME", _page_text(load_resume(root)))]

    for name, title in (("skills.md", "SOURCE: MY SKILLS"), ("tmay.md", "SOURCE: TELL ME ABOUT YOURSELF")):
        f = root / "me" / name
        if f.exists():
            parts.append(_section(title, _page_text(read_page(f))))

    all_stories = load_stories(root)
    if top is None:
        matches = pick_stories(all_stories, job.keywords, top=len(all_stories))
        picked_pages = [m.page for m in matches]
        picked_pages += [p for p in all_stories if p not in picked_pages]
    else:
        picked_pages = [m.page for m in pick_stories(all_stories, job.keywords, top=top)]
    text = "\n\n---\n\n".join(_page_text(p) for p in picked_pages) or "(no stories)"
    parts.append(_section("SOURCE: MY STORIES", text))

    for name, title in (
        ("company.md", "SOURCE: COMPANY NOTES"),
        (RESEARCH_FILE, "SOURCE: COMPANY INFO FROM THE WEB"),
        ("notes.md", "SOURCE: MY NOTES ABOUT THIS JOB"),
    ):
        f = job.folder / name
        if name == RESEARCH_FILE and not with_research:
            continue
        if f.exists() and read_page(f).body.strip():
            parts.append(_section(title, _page_text(read_page(f))))

    from .application import as_text, load as load_answers

    answers = load_answers(job.folder)
    if answers:  # my own words; my private notes under each answer are left out
        parts.append(_section("SOURCE: WHAT I ALREADY WROTE IN THEIR APPLICATION FORM",
                              as_text(answers, with_notes=False)))

    return "\n".join(parts), [p.title for p in picked_pages]


def analysis_text(job: Job) -> str:
    lines = []
    for key in ANALYSIS_KEYS:
        value = job.meta.get(key)
        if isinstance(value, list):
            value = "\n".join(f"  - {v}" for v in value) or "  (none)"
            lines.append(f"{key.upper()}:\n{value}")
        elif value:
            lines.append(f"{key.upper()}: {value}")
    return "\n".join(lines)


# ---------- safety check: numbers the model made up ----------

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _NUM.findall(text)}


def unknown_numbers(output: str, allowed_text: str) -> list[str]:
    """Numbers in the output that are nowhere in the prompt. Single digits are ignored."""
    allowed = _numbers(allowed_text)
    return sorted(n for n in _numbers(output) - allowed if len(n.replace(".", "")) > 1)


# ---------- step 3: write the files ----------

@dataclass
class Result:
    name: str
    path: Path
    warnings: list[str]


def _save(path: Path, text: str) -> None:
    """Write the file. If an old version exists, move it to history/ first."""
    if path.exists():
        history = path.parent / "history"
        history.mkdir(exist_ok=True)
        stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y%m%d-%H%M%S")
        path.rename(history / f"{path.stem}-{stamp}.md")
    path.write_text(text)


def generate(
    job: Job,
    llm: LLM,
    root: Path = DEFAULT_ROOT,
    only: list[str] | None = None,
    top: int = 4,
    out_dir: Path | None = None,
    log: Log = _nolog,
) -> list[Result]:
    """Write the files into the job folder, or into out_dir (used by compare)."""
    names = only or OUTPUTS
    if not job.meta.get("must_have"):
        extract(job, llm, root, log)
    if needs_research(job) and any(n in names for n in ("cover-letter", "interview")):
        research(job, llm, log)

    system = load_prompt("rules")
    analysis = analysis_text(job)
    results = []

    for name in names:
        # the interview sheet maps every company value to a story, so it sees all stories
        sources, picked = build_sources(job, root, None if name == "interview" else top)
        log(f"generate: {name} with {llm.name}, stories: {', '.join(picked) or 'none'}")
        prompt = fill(load_prompt(name), analysis=analysis, job_post=job.body, sources=sources)
        text = llm.generate(prompt, system=system).strip()
        text = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", text)

        warnings = [f"number not in sources: {n}" for n in unknown_numbers(text, system + prompt)]
        header = (
            f"<!-- generated by {llm.name} on {datetime.now():%Y-%m-%d %H:%M}"
            f" | stories: {', '.join(picked) or 'none'} -->\n"
        )
        if warnings:
            header += "<!-- CHECK: " + "; ".join(warnings) + " -->\n"

        folder = out_dir or job.folder
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}.md"
        _save(path, header + "\n" + text + "\n")
        log(f"✓ generate: saved {path.name}" + (f", CHECK: {'; '.join(warnings)}" if warnings else ""))
        results.append(Result(name=name, path=path, warnings=warnings))

    return results


# ---------- compare models, then choose one ----------

def drafts_dir(job: Job, provider: str) -> Path:
    return job.folder / "drafts" / provider


def choose(job: Job, provider: str, only: list[str] | None = None) -> list[Path]:
    """Copy drafts/<provider>/*.md into the job folder. Old files go to history/."""
    src = drafts_dir(job, provider)
    if not src.exists():
        raise FileNotFoundError(f"No drafts from '{provider}'. Run compare first.")
    copied = []
    for name in only or OUTPUTS:
        f = src / f"{name}.md"
        if f.exists():
            dest = job.folder / f.name
            _save(dest, f.read_text())
            copied.append(dest)
    return copied
