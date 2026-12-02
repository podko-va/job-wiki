"""Local web page.

    python -m jobwiki web        # then open http://127.0.0.1:8000

Page 1: upload a job post + company info  ->  creates wiki/jobs/<slug>/
Page 2: "Find company info" (web search) -> company-research.md
        "Generate" -> resume + cover letter (.txt), match result, "before the interview" sheet
Every request is saved as an event (wiki/events.db): /events and /events/<id>
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

import frontmatter
import markdown
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from . import events as ev_db
from . import application as app_answers
from . import notes_export
from .applog import setup_logging
from .export import md_to_txt, strip_comments
from .resume_diff import STATUS_TEXT, build_report, changes_txt, html_line, to_docx
from .practice import practice_pack_for_event, practice_pack_for_job
from .tasks import TaskManager
from .llm import PROVIDERS, get_llm
from .pipeline import FIT_FILE, RESEARCH_DIR, RESEARCH_FILE, generate, needs_research, research_all
from .wiki import DEFAULT_ROOT, get_job, load_jobs

TEMPLATES = Path(__file__).resolve().parent / "templates"
WEB_OUTPUTS = ["resume", "cover-letter", "match", "interview"]
DOWNLOADS = ["resume", "cover-letter", "interview"]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "job"


async def _read_input(file: UploadFile | None, text: str) -> str:
    """Use the uploaded file if there is one, else the pasted text."""
    if file is not None and file.filename:
        return (await file.read()).decode("utf-8", errors="replace").strip()
    return (text or "").strip()


def _checks(path: Path) -> list[str]:
    if not path.exists():
        return []
    head = path.read_text()[:2000]
    return [c.strip() for c in re.findall(r"<!-- CHECK: (.*?) -->", head)]


def _generated_by(path: Path) -> str:
    head = path.read_text()[:500] if path.exists() else ""
    m = re.search(r"<!-- (?:generated|found on the web) by (\S+) on ([\d-]+)", head)
    return f"{m.group(1)} on {m.group(2)}" if m else ""


def _md_html(path: Path) -> str:
    if not path.exists():
        return ""
    return markdown.markdown(strip_comments(path.read_text()), extensions=["tables"])


def create_app(root: Path = DEFAULT_ROOT, llm_factory=get_llm, background: bool = True) -> FastAPI:
    """background=False runs model work right away, without threads (for tests)."""
    from dotenv import load_dotenv

    load_dotenv()
    root = Path(root)
    app = FastAPI(title="job-wiki")
    templates = Jinja2Templates(directory=TEMPLATES)
    setup_logging(root)
    tasks = TaskManager(background=background)
    templates.env.filters["num"] = lambda n: f"{int(n or 0):,}"
    templates.env.filters["striptags_comments"] = lambda t: strip_comments(t or "").strip()
    default_provider = os.environ.get("LLM_PROVIDER", "gemini")

    def _file(text: str, filename: str, media: str = "text/plain; charset=utf-8") -> Response:
        return Response(text, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    def _job_or_404(slug: str):
        try:
            return get_job(slug, root)
        except KeyError:
            raise HTTPException(404, f"No job '{slug}'")

    def _task_for(slug: str, task_id: str | None) -> dict | None:
        """The task to show on the page: the one in the URL, or one still running for this job."""
        task = (tasks.get(task_id) if task_id else None) or tasks.running_for(slug)
        return task.as_dict() if task and task.slug == slug else None

    def render_job(request: Request, slug: str, error: str = "", status: int = 200, event_id: int | None = None):
        job = _job_or_404(slug)
        company = job.folder / "company.md"
        files = {name: (job.folder / f"{name}.md").exists() for name in WEB_OUTPUTS}
        checks = {name: _checks(job.folder / f"{name}.md") for name in WEB_OUTPUTS}
        return templates.TemplateResponse(
            request,
            "job.html",
            {
                "job": job,
                "company_text": frontmatter.load(company).content if company.exists() else "",
                "files": files,
                "checks": {k: v for k, v in checks.items() if v},
                "generated_by": _generated_by(job.folder / "resume.md"),
                "match_html": _md_html(job.folder / "match.md"),
                "interview_html": _md_html(job.folder / "interview.md"),
                "research_html": _md_html(job.folder / RESEARCH_FILE),
                "fit_html": _md_html(job.folder / FIT_FILE),
                "raw_html": {
                    f.stem: _md_html(f) for f in sorted((job.folder / RESEARCH_DIR).glob("*.md"))
                } if (job.folder / RESEARCH_DIR).exists() else {},
                "research_by": _generated_by(job.folder / RESEARCH_FILE),
                "needs_research": needs_research(job),
                "providers": PROVIDERS,
                "default_provider": default_provider,
                "error": error,
                "event_id": event_id or request.query_params.get("event"),
                "task": _task_for(slug, request.query_params.get("task")),
                "events": ev_db.list_events(root, job_slug=slug, limit=50),
                "answers": app_answers.load(job.folder),
                "today": date.today().isoformat(),
            },
            status_code=status,
        )

    @app.get("/")
    def home(request: Request):
        return templates.TemplateResponse(
            request, "home.html",
            {"jobs": load_jobs(root), "error": "", "form": {}, "events": ev_db.list_events(root, limit=5)},
        )

    @app.post("/upload")
    async def upload(
        request: Request,
        company: str = Form(...),
        role: str = Form(...),
        link: str = Form(""),
        job_text: str = Form(""),
        job_file: UploadFile | None = File(None),
        company_text: str = Form(""),
        company_file: UploadFile | None = File(None),
    ):
        job_body = await _read_input(job_file, job_text)
        company_body = await _read_input(company_file, company_text)
        if not job_body:
            return templates.TemplateResponse(
                request,
                "home.html",
                {
                    "jobs": load_jobs(root),
                    "error": "Please add the job post: upload a .txt file or paste the text.",
                    "form": {"company": company, "role": role, "link": link, "company_text": company_body},
                },
                status_code=400,
            )

        base = slugify(f"{company}-{role}")
        slug, n = base, 2
        while (root / "jobs" / slug).exists():
            slug, n = f"{base}-{n}", n + 1
        folder = root / "jobs" / slug
        folder.mkdir(parents=True)

        post = frontmatter.Post(
            job_body, company=company.strip(), role=role.strip(), status="saved",
            link=link.strip() or None, added=date.today().isoformat(),
        )
        (folder / "job.md").write_text(frontmatter.dumps(post, sort_keys=False) + "\n")
        notes = frontmatter.Post(company_body, title=f"{company.strip()} - company notes")
        (folder / "company.md").write_text(frontmatter.dumps(notes) + "\n")

        job = get_job(slug, root)
        with ev_db.record(root, "upload", job) as ev:
            ev.log(f"job post: {len(job_body)} chars" + (" (from file)" if job_file and job_file.filename else ""))
            ev.log(f"company info: {len(company_body)} chars" if company_body else "company info: empty, the model will search the web")
            ev.snapshot(job, outputs=[])
        return RedirectResponse(f"/job/{slug}?event={ev.id}", status_code=303)

    @app.get("/job/{slug}")
    def job_page(request: Request, slug: str):
        return render_job(request, slug)

    def _start(slug: str, kind: str, total: int, work):
        """Run work in the background, then open the job page that shows the progress bar."""
        running = tasks.running_for(slug)
        task = running or tasks.start(slug, kind, total, work)
        return RedirectResponse(f"/job/{slug}?task={task.id}", status_code=303)

    def _with_event(task, kind: str, job, model: str, body) -> str:
        """Save the work as an event, and send its log lines to the progress bar."""
        with ev_db.record(root, kind, job, model=model) as ev:
            task.event_id = ev.id
            ev.listeners.append(task.on_log)
            task.usage = ev.usage  # the bar shows tokens while it works
            return body(ev)

    @app.post("/job/{slug}/generate")
    def job_generate(slug: str, provider: str = Form(...)):
        job = _job_or_404(slug)
        if provider not in PROVIDERS:
            raise HTTPException(400, "Unknown provider")
        total = len(WEB_OUTPUTS) + (0 if job.meta.get("must_have") else 1) + (1 if needs_research(job) else 0)

        def work(task):
            def body(ev):
                llm = llm_factory(provider)
                ev.set(model=llm.name)
                generate(job, llm, root, only=WEB_OUTPUTS, log=ev.log)
                ev.snapshot(get_job(slug, root), outputs=WEB_OUTPUTS)
                return f"/job/{slug}?event={ev.id}#result"
            return _with_event(task, "generate", job, provider, body)

        return _start(slug, "generate", total, work)

    @app.post("/job/{slug}/research")
    def job_research(
        request: Request, slug: str,
        providers: list[str] = Form([]), merger: str = Form("claude"),
    ):
        job = _job_or_404(slug)
        providers = [p for p in providers if p in PROVIDERS]
        if not providers or merger not in PROVIDERS:
            return render_job(request, slug, error="Choose at least one model to search.", status=400)

        def work(task):
            def body(ev):
                llms = []
                for p in providers:
                    try:
                        llms.append(llm_factory(p))
                    except Exception as e:  # for example, no key for this model
                        ev.log(f"✗ research: {p} skipped: {e}")
                if not llms:
                    raise RuntimeError("No model could start. Check the keys in .env.")
                merge_llm = llm_factory(merger)
                ev.set(model=f"{' + '.join(l.name for l in llms)} -> merged by {merge_llm.name}")
                research_all(job, llms, merge_llm, root, ev.log)
                ev.snapshot(job, outputs=[])
                return f"/job/{slug}?event={ev.id}#company"
            return _with_event(task, "research", job, f"{'+'.join(providers)} -> {merger}", body)

        return _start(slug, "research", len(providers) + 1, work)

    @app.get("/tasks/{task_id}")
    def task_status(task_id: str):
        task = tasks.get(task_id)
        if not task:
            raise HTTPException(404, "No such task (the server was restarted?)")
        return task.as_dict()

    def _report(slug: str):
        job = _job_or_404(slug)
        if not (job.folder / "resume.md").exists():
            raise HTTPException(404, "No resume for this job yet. Click Make first.")
        return build_report(job, root)

    def _resume_ctx(slug: str, r) -> dict:
        from markupsafe import Markup

        return {"r": r, "slug": slug, "status_text": {**STATUS_TEXT, "cut": "cut", "moved up": "moved up"},
                "hl": lambda text: Markup(html_line(text, r))}

    @app.get("/job/{slug}/resume")
    def resume_page(request: Request, slug: str):
        r = _report(slug)
        return templates.TemplateResponse(request, "resume_view.html", _resume_ctx(slug, r))

    @app.get("/job/{slug}/resume-changes.txt")
    def resume_changes(slug: str):
        return _file(changes_txt(_report(slug)), f"{slug}-resume-changes.txt")

    @app.get("/job/{slug}/resume.html")
    def resume_html(request: Request, slug: str):
        r = _report(slug)
        page = templates.get_template("resume_export.html").render(_resume_ctx(slug, r))
        return _file(page, f"{slug}-resume.html", "text/html; charset=utf-8")

    @app.get("/job/{slug}/resume.docx")
    def resume_docx(slug: str, clean: int = 0):
        r = _report(slug)
        name = f"{slug}-resume{'' if clean else '-highlighted'}.docx"
        return Response(to_docx(r, highlight=not clean), headers={
            "Content-Disposition": f'attachment; filename="{name}"'},
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    # ---------- application form answers, and "I applied" ----------

    @app.get("/job/{slug}/application")
    def application_page(request: Request, slug: str):
        job = _job_or_404(slug)
        return templates.TemplateResponse(request, "application_edit.html", {
            "job": job, "answers": app_answers.load(job.folder)})

    @app.post("/job/{slug}/application")
    async def application_save(request: Request, slug: str):
        job = _job_or_404(slug)
        form = await request.form()
        qs, ans, notes = form.getlist("question"), form.getlist("answer"), form.getlist("notes")
        answers = [app_answers.Answer(q.strip(), a.strip(), n.strip())
                   for q, a, n in zip(qs, ans, notes) if q.strip()]
        app_answers.save(job.folder, answers)
        with ev_db.record(root, "application", job) as ev:
            ev.log(f"saved {len(answers)} application answers")
            gaps = sum(len(a.gaps) for a in answers)
            if gaps:
                ev.log(f"{gaps} [gaps] still to fill")
            ev.snapshot(get_job(slug, root), outputs=[])
        return RedirectResponse(f"/job/{slug}?event={ev.id}#application", status_code=303)

    @app.get("/job/{slug}/application.txt")
    def application_txt(slug: str, notes: int = 1):
        job = _job_or_404(slug)
        return _file(app_answers.as_text(app_answers.load(job.folder), with_notes=bool(notes)),
                     f"{slug}-application-answers.txt")

    @app.post("/job/{slug}/sent")
    def job_sent(slug: str, applied: str = Form(""), via: str = Form("")):
        job = _job_or_404(slug)
        applied = applied or date.today().isoformat()
        path = job.folder / "job.md"
        post = frontmatter.load(path)
        post["status"] = "applied"
        post["applied"] = applied
        if via.strip():
            post["applied_via"] = via.strip()
        path.write_text(frontmatter.dumps(post, sort_keys=False) + "\n")
        job = get_job(slug, root)
        with ev_db.record(root, "sent", job) as ev:
            sent = [n for n in ("resume", "cover-letter") if (job.folder / f"{n}.md").exists()]
            answers = app_answers.load(job.folder)
            ev.log(f"applied on {applied}" + (f" via {via.strip()}" if via.strip() else ""))
            ev.log("sent: " + ", ".join(sent + ([f"{len(answers)} form answers"] if answers else [])) or "nothing saved")
            ev.snapshot(job)
        return RedirectResponse(f"/events/{ev.id}", status_code=303)

    @app.get("/job/{slug}/notes.txt")
    def job_notes(slug: str):
        job = _job_or_404(slug)
        return _file(notes_export.job_notes_txt(job, root), f"{slug}-notes.txt")

    @app.get("/answers/download.txt")
    def answers_download(q: str = ""):
        name = "my-answers" + (f"-{slugify(q)}" if q else "") + ".txt"
        return _file(notes_export.all_answers_txt(root, q), name)

    @app.get("/notes.zip")
    def notes_zip():
        return Response(notes_export.all_notes_zip(root), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="my-notes-{date.today().isoformat()}.zip"'})

    @app.get("/answers")
    def answers_page(request: Request, q: str = ""):
        rows = []
        for job in load_jobs(root):
            for a in app_answers.load(job.folder):
                text = f"{a.question} {a.answer} {a.notes} {job.meta.get('company', '')}".lower()
                if not q or q.lower() in text:
                    rows.append((job, a))
        return templates.TemplateResponse(request, "answers.html", {"rows": rows, "q": q})

    @app.get("/job/{slug}/practice.txt")
    def job_practice(slug: str):
        job = _job_or_404(slug)
        return _file(practice_pack_for_job(job, root), f"{slug}-practice-for-claude.txt")

    @app.get("/job/{slug}/download/{name}.txt")
    def download(slug: str, name: str):
        job = _job_or_404(slug)
        path = job.folder / f"{name}.md"
        if name not in DOWNLOADS or not path.exists():
            raise HTTPException(404, "Not generated yet")
        return Response(
            md_to_txt(path.read_text()),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}-{name}.txt"'},
        )

    # ---------- events ----------

    def _event_or_404(event_id: int) -> dict:
        ev = ev_db.get_event(root, event_id)
        if not ev:
            raise HTTPException(404, f"No event #{event_id}")
        return ev

    @app.get("/events")
    def events_page(request: Request, q: str = ""):
        return templates.TemplateResponse(
            request, "events.html", {"events": ev_db.list_events(root, q=q), "q": q}
        )

    @app.get("/events/{event_id}")
    def event_page(request: Request, event_id: int):
        ev = _event_or_404(event_id)
        html = {f: _md_text_html(ev.get(f)) for f in ("company_info", "match", "interview", "fit_for_them", "fit_for_me")}
        raw_html = {p: _md_text_html(t) for p, t in ev["research_raw"].items()}
        by_provider: dict[str, list] = {}
        for l in ev["links"]:
            by_provider.setdefault(l.get("provider") or "links", []).append(l)
        groups = {v: [s for s in ev["skills"] if s["match"] == v] for v in ("yes", "partly", "no")}
        totals = ev_db.usage_totals(ev["usage"])
        return templates.TemplateResponse(
            request, "event.html",
            {"ev": ev, "html": html, "groups": groups, "fields": EVENT_FIELDS,
             "raw_html": raw_html, "links_by_provider": by_provider, "totals": totals},
        )

    @app.get("/events/{event_id}/download.zip")
    def event_zip(event_id: int):
        ev = _event_or_404(event_id)
        practice = {"practice-for-claude.txt": practice_pack_for_event(ev, root)} if ev["job_slug"] else {}
        try:
            if ev["job_slug"] and ev.get("resume"):
                practice["resume-changes.txt"] = changes_txt(build_report(get_job(ev["job_slug"], root), root))
        except Exception:  # the job folder may be gone; the zip still works
            pass
        return Response(ev_db.event_zip(ev, practice), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="event-{event_id}-{ev["job_slug"] or "x"}.zip"'})

    @app.get("/events/{event_id}/event.json")
    def event_json(event_id: int):
        return _file(ev_db.event_json(_event_or_404(event_id)), f"event-{event_id}.json",
                     "application/json; charset=utf-8")

    @app.get("/events/{event_id}/log.txt")
    def event_log(event_id: int):
        return _file(_event_or_404(event_id)["log"] or "", f"event-{event_id}-log.txt")

    @app.get("/events/{event_id}/match-summary.txt")
    def event_match(event_id: int):
        return _file(ev_db.match_summary_txt(_event_or_404(event_id)), f"event-{event_id}-match-summary.txt")

    @app.get("/events/{event_id}/practice.txt")
    def event_practice(event_id: int):
        ev = _event_or_404(event_id)
        return _file(practice_pack_for_event(ev, root), f"event-{event_id}-practice-for-claude.txt")

    @app.get("/events/{event_id}/application.txt")
    def event_application(event_id: int):
        ev = _event_or_404(event_id)
        answers = [app_answers.Answer(a["question"], a["answer"], a.get("notes", "")) for a in ev["application"]]
        return _file(app_answers.as_text(answers), f"event-{event_id}-application-answers.txt")

    @app.get("/events/{event_id}/tokens.txt")
    def event_tokens(event_id: int):
        return _file(ev_db.usage_txt(_event_or_404(event_id)["usage"]), f"event-{event_id}-tokens.txt")

    @app.get("/events/{event_id}/links.txt")
    def event_links(event_id: int):
        return _file(ev_db.links_txt(_event_or_404(event_id)["links"]), f"event-{event_id}-links.txt")

    @app.get("/events/{event_id}/research/{provider}.md")
    def event_raw(event_id: int, provider: str):
        raw = _event_or_404(event_id)["research_raw"]
        if provider not in raw:
            raise HTTPException(404, "No research from this model")
        return _file(strip_comments(raw[provider]).strip() + "\n", f"event-{event_id}-research-{provider}.md",
                     "text/markdown; charset=utf-8")

    @app.get("/events/{event_id}/field/{field}.txt")
    def event_field(event_id: int, field: str):
        ev = _event_or_404(event_id)
        if field not in EVENT_FIELDS or not ev.get(field):
            raise HTTPException(404, "Empty field")
        return _file(md_to_txt(ev[field]), f"event-{event_id}-{field.replace('_', '-')}.txt")

    return app


EVENT_FIELDS = {
    "fit_for_them": "Why I am a good fit for them",
    "fit_for_me": "Why they are a good fit for me",
    "resume": "Resume",
    "cover_letter": "Cover letter",
    "interview": "Interview sheet",
    "company_info": "Company info",
    "match": "Match (full)",
    "job_post": "Job post",
}


def _md_text_html(text: str | None) -> str:
    return markdown.markdown(strip_comments(text), extensions=["tables"]) if text else ""
