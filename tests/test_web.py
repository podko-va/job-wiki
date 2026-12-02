import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobwiki.export import md_to_txt
from jobwiki.web import create_app, slugify

from .test_jobwiki import EXAMPLES, FakeLLM


@pytest.fixture
def client(tmp_path):
    root = tmp_path / "wiki"
    shutil.copytree(EXAMPLES, root)
    return TestClient(create_app(root, llm_factory=lambda provider: FakeLLM(), background=False)), root


def test_slugify():
    assert slugify("Amazon - AI Engineer II") == "amazon-ai-engineer-ii"


def test_md_to_txt():
    md = "<!-- generated -->\n# Alex\n## Experience\n### Job A\n- **Built** a *thing* with [Langfuse](https://x.io)\n---\n"
    assert md_to_txt(md) == "ALEX\n\nEXPERIENCE\n\nJob A\n- Built a thing with Langfuse (https://x.io)\n"


def test_upload_generate_download(client):
    c, root = client
    r = c.post(
        "/upload",
        data={"company": "Amazon", "role": "AI Engineer", "job_text": "Need Python and AWS.",
              "company_text": "Big store."},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/job/amazon-ai-engineer?event=1"
    assert "Need Python and AWS." in (root / "jobs/amazon-ai-engineer/job.md").read_text()

    page = c.get("/job/amazon-ai-engineer")
    assert "Make resume + cover letter" in page.text and "Download resume" not in page.text

    r = c.post("/job/amazon-ai-engineer/generate", data={"provider": "gemini"}, follow_redirects=False)
    assert r.status_code == 303
    page = c.get("/job/amazon-ai-engineer")
    assert "Download resume (.txt)" in page.text
    assert "Result: how I match this job" in page.text
    assert not (root / "jobs/amazon-ai-engineer/stories.md").exists()

    txt = c.get("/job/amazon-ai-engineer/download/resume.txt")
    assert txt.status_code == 200
    assert "attachment" in txt.headers["content-disposition"]
    assert "<!--" not in txt.text


def test_upload_file_and_same_name_gets_new_slug(client):
    c, root = client
    for _ in range(2):
        c.post("/upload", data={"company": "Acme", "role": "Dev"},
               files={"job_file": ("job.txt", b"Job from file", "text/plain")})
    assert (root / "jobs/acme-dev/job.md").exists()
    assert "Job from file" in (root / "jobs/acme-dev-2/job.md").read_text()


def test_upload_without_job_text_shows_error(client):
    c, _ = client
    r = c.post("/upload", data={"company": "Acme", "role": "Dev"})
    assert r.status_code == 400 and "Please add the job post" in r.text


def test_download_missing_and_bad_names(client):
    c, _ = client
    assert c.get("/job/example-acme-backend/download/resume.txt").status_code == 404
    assert c.get("/job/example-acme-backend/download/match.txt").status_code == 404
    assert c.get("/job/no-such-job").status_code == 404


def test_research_button_and_interview_sheet(client):
    c, root = client
    c.post("/upload", data={"company": "Amazon", "role": "SDE", "job_text": "Need Python."})
    page = c.get("/job/amazon-sde")
    assert "Search with all models" in page.text and "Not searched yet" in page.text

    r = c.post("/job/amazon-sde/research", data={"providers": ["gemini"], "merger": "claude"},
               follow_redirects=False)
    assert r.status_code == 303
    assert (root / "jobs/amazon-sde/company-research.md").exists()
    page = c.get("/job/amazon-sde")
    assert "Search again" in page.text and "Customer Obsession" in page.text

    c.post("/job/amazon-sde/generate", data={"provider": "gemini"})
    page = c.get("/job/amazon-sde")
    assert "Before the interview" in page.text
    assert c.get("/job/amazon-sde/download/interview.txt").status_code == 200


MATCH_MD = """<!-- generated -->
## Score

7 / 10, strong on Python, no AWS.

## Must have

| Requirement | Match | Proof from my sources |
|---|---|---|
| Python | Yes | "built FastAPI service" |
| AWS | No | none |

## Nice to have

| Requirement | Match | Proof from my sources |
|---|---|---|
| Docker | Partly | "used Docker locally" |
"""


def test_parse_match_and_links():
    from jobwiki.events import find_links, parse_match

    score, skills = parse_match(MATCH_MD)
    assert score.startswith("7 / 10")
    assert [(s["requirement"], s["match"]) for s in skills] == [("Python", "yes"), ("AWS", "no"), ("Docker", "partly")]
    links = find_links("Big. ([About](https://a.com/x)) and https://b.com/y.")
    assert [l["url"] for l in links] == ["https://a.com/x", "https://b.com/y"]


def test_every_request_is_an_event(client):
    import io, json, zipfile

    from jobwiki.events import list_events

    c, root = client

    class MatchLLM:
        name = "fake:match"

        def generate(self, prompt, system=None, json=False):
            if "Return JSON only" in prompt:
                return '{"keywords": ["python"], "must_have": ["Python"], "nice_to_have": [], "tone": "x"}'
            if "Check how well I match" in prompt:
                return MATCH_MD
            return "# Alex\n- Python work"

        def research(self, prompt, system=None):
            return "## About\n\nThey sell things. ([About us](https://acme.com/about))"

    from fastapi.testclient import TestClient
    from jobwiki.web import create_app
    c = TestClient(create_app(root, llm_factory=lambda p: MatchLLM(), background=False))

    r = c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Python."}, follow_redirects=False)
    assert "event=" in r.headers["location"]
    c.post("/job/acme-dev/research", data={"providers": ["gemini"], "merger": "claude"})
    c.post("/job/acme-dev/generate", data={"provider": "gemini"})

    evs = list_events(root, job_slug="acme-dev")
    assert [e["kind"] for e in evs] == ["generate", "research", "upload"]
    assert all(e["status"] == "ok" for e in evs)
    gen = evs[0]
    assert gen["model"] == "fake:match" and gen["score"].startswith("7 / 10")
    assert {s["match"] for s in gen["skills"]} == {"yes", "no", "partly"}
    assert gen["links"][0]["url"] == "https://acme.com/about"
    assert "generate: saved resume.md" in gen["log"]

    page = c.get(f"/events/{gen['id']}")
    assert page.status_code == 200
    for text in ("Match with the job", "Missing (1)", "https://acme.com/about", "Resume", "Log"):
        assert text in page.text
    assert "Acme" in c.get("/events?q=acme").text

    z = zipfile.ZipFile(io.BytesIO(c.get(f"/events/{gen['id']}/download.zip").content))
    names = z.namelist()
    assert {"event.json", "log.txt", "match-summary.txt", "links.txt"} <= set(names)
    assert "acme-dev-resume.txt" in names
    assert "MISSING (1)" in z.read("match-summary.txt").decode()
    assert json.loads(c.get(f"/events/{gen['id']}/event.json").text)["id"] == gen["id"]
    assert c.get(f"/events/{gen['id']}/field/resume.txt").status_code == 200
    assert (root / "events.log").read_text().count("\n") == 3


def test_failed_request_is_saved_as_error_event(tmp_path):
    import shutil

    from fastapi.testclient import TestClient
    from jobwiki.events import list_events
    from jobwiki.web import create_app

    from .test_jobwiki import EXAMPLES

    root = tmp_path / "wiki"
    shutil.copytree(EXAMPLES, root)

    def broken(provider):
        raise RuntimeError("GEMINI_API_KEY is not set")

    c = TestClient(create_app(root, llm_factory=broken, background=False))
    c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Python."})
    r = c.post("/job/acme-dev/generate", data={"provider": "gemini"})
    assert r.status_code == 200 and "task-bar" in r.text  # page with the progress card
    assert "GEMINI_API_KEY is not set" in r.text and "See event #" in r.text
    ev = list_events(root, job_slug="acme-dev")[0]
    assert ev["status"] == "error" and "GEMINI_API_KEY" in ev["error"]
    assert c.get(f"/events/{ev['id']}").status_code == 200
    assert c.get("/events/9999").status_code == 404


class NamedLLM:
    """Fake model that knows its provider name, for multi-model research."""

    def __init__(self, provider, fail=False):
        self.name = f"{provider}:fake"
        self.fail = fail

    def research(self, prompt, system=None):
        if self.fail:
            raise RuntimeError("quota")
        p = self.name.split(":")[0]
        return f"## Values\n\n**Ownership:** own it. ([{p} page](https://{p}.example/values))"

    def generate(self, prompt, system=None, json=False):
        assert "SOURCE: WEB RESEARCH BY gemini" in prompt and "SOURCE: WEB RESEARCH BY claude" in prompt
        assert "SOURCE: WEB RESEARCH BY openai" not in prompt  # openai failed
        return (
            "## Values\n\n- **Ownership** ([g](https://gemini.example/values)) [gemini] [claude]\n\n"
            "## Common interview questions\n\n- Tell me about a time... (behavioral)\n\n"
            "## Why I am a good fit for them\n\n- They need evals -> I built the evaluation framework.\n\n"
            "## Why they are a good fit for me\n\n- I want scale, and they have it."
        )


def test_research_with_all_models_then_merge(client):
    from fastapi.testclient import TestClient
    from jobwiki.events import list_events
    from jobwiki.web import create_app

    _, root = client
    c = TestClient(create_app(root, llm_factory=lambda p: NamedLLM(p, fail=(p == "openai")), background=False))
    c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Python."})
    r = c.post("/job/acme-dev/research",
               data={"providers": ["gemini", "claude", "openai"], "merger": "claude"})
    assert r.status_code == 200  # after redirect

    folder = root / "jobs/acme-dev"
    assert sorted(f.name for f in (folder / "research").glob("*.md")) == ["claude.md", "gemini.md"]
    merged = (folder / "company-research.md").read_text()
    assert "## Values" in merged and "## All links by model" in merged
    assert "Why I am a good fit" not in merged
    assert "evaluation framework" in (folder / "fit.md").read_text()

    ev = list_events(root, job_slug="acme-dev")[0]
    assert ev["kind"] == "research" and ev["status"] == "ok"
    assert "openai:fake FAILED: RuntimeError: quota" in ev["log"]
    assert ev["fit_for_them"].startswith("- They need evals")
    assert ev["fit_for_me"].startswith("- I want scale")
    assert set(ev["research_raw"]) == {"gemini", "claude"}
    assert {(l["provider"], l["url"]) for l in ev["links"]} >= {
        ("gemini", "https://gemini.example/values"), ("claude", "https://claude.example/values")}

    page = c.get(f"/events/{ev['id']}")
    for text in ("Why I am a good fit for them", "Why they are a good fit for me",
                 "What gemini found", "Proof: links", "Download links"):
        assert text in page.text
    assert "== gemini ==" in c.get(f"/events/{ev['id']}/links.txt").text
    assert c.get(f"/events/{ev['id']}/research/claude.md").status_code == 200

    import io, zipfile
    names = zipfile.ZipFile(io.BytesIO(c.get(f"/events/{ev['id']}/download.zip").content)).namelist()
    assert {"research-by-gemini.md", "research-by-claude.md", "links.txt"} <= set(names)
    assert "acme-dev-why-i-fit-them.txt" in names and "acme-dev-why-they-fit-me.txt" in names


def test_old_database_gets_new_columns(tmp_path):
    import sqlite3

    from jobwiki.events import get_event, record

    con = sqlite3.connect(tmp_path / "events.db")
    con.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,"
                " kind TEXT NOT NULL, job_slug TEXT, company TEXT, role TEXT, model TEXT, status TEXT NOT NULL,"
                " error TEXT, duration_s REAL, job_post TEXT, company_info TEXT, resume TEXT, cover_letter TEXT,"
                " match TEXT, interview TEXT, links TEXT, score TEXT, skills TEXT, log TEXT)")
    con.commit(); con.close()
    with record(tmp_path, "upload") as ev:
        ev.set(fit_for_me="yes")
    assert get_event(tmp_path, ev.id)["fit_for_me"] == "yes"


def test_progress_task_in_background(tmp_path):
    """Real background thread: the task reports steps, then a redirect to the event."""
    import shutil, time

    from fastapi.testclient import TestClient
    from jobwiki.web import create_app

    from .test_jobwiki import EXAMPLES, FakeLLM

    root = tmp_path / "wiki"
    shutil.copytree(EXAMPLES, root)
    c = TestClient(create_app(root, llm_factory=lambda p: FakeLLM()))
    c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Python.", "company_text": "x"})
    r = c.post("/job/acme-dev/generate", data={"provider": "gemini"}, follow_redirects=False)
    task_id = r.headers["location"].split("task=")[1]
    for _ in range(100):
        t = c.get(f"/tasks/{task_id}").json()
        if t["status"] != "running":
            break
        time.sleep(0.05)
    assert t["status"] == "ok" and t["percent"] == 100
    assert t["done"] == t["total"] == 5  # extract + 4 outputs
    assert t["redirect"].startswith("/job/acme-dev?event=")
    assert any("✓ generate: saved resume.md" in line for line in t["lines"])
    assert (root / "app.log").exists()
    assert c.get("/tasks/nope").status_code == 404


def test_practice_file_for_claude(client):
    c, root = client
    c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Need Python.", "company_text": "Shop."})
    c.post("/job/acme-dev/generate", data={"provider": "gemini"})
    r = c.get("/job/acme-dev/practice.txt")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    text = r.text
    for part in ("INSTRUCTIONS FOR CLAUDE", "ONE question at a time", "Never invent facts",
                 "QUESTIONS TO PRACTICE", "MY STORIES", "--- STORY:", "THE JOB POST", "Need Python."):
        assert part in text, part
    assert "<!--" not in text
    assert "Download for Claude practice" in c.get("/job/acme-dev").text

    from jobwiki.events import list_events
    ev = list_events(root, job_slug="acme-dev")[0]
    assert "INSTRUCTIONS FOR CLAUDE" in c.get(f"/events/{ev['id']}/practice.txt").text
    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/events/{ev['id']}/download.zip").content))
    assert "practice-for-claude.txt" in z.namelist()


class TokenLLM:
    """Fake model that reports tokens through applog.model_call, like the real providers."""

    def __init__(self, provider):
        self.name = f"{provider}:fake"

    def _call(self, what, prompt, text, tin, tout, searches=0):
        from jobwiki.applog import model_call

        with model_call(self.name, what, prompt) as info:
            info.update(text=text, input_tokens=tin, output_tokens=tout, searches=searches)
        return text

    def research(self, prompt, system=None):
        return self._call("research (web search)", prompt, "## Values\n\n- Ownership (https://x.example)", 1000, 200, 3)

    def generate(self, prompt, system=None, json=False):
        if "Return JSON only" in prompt:
            return self._call("generate json", prompt, '{"keywords": ["python"], "must_have": ["Python"]}', 50, 10)
        return self._call("generate", prompt, "## Why I am a good fit for them\n\n- yes", 300, 100)


def test_tokens_saved_per_call_and_shown(client):
    from fastapi.testclient import TestClient
    from jobwiki.events import list_events, usage_totals
    from jobwiki.web import create_app

    _, root = client
    c = TestClient(create_app(root, llm_factory=TokenLLM, background=False))
    c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Python."})
    c.post("/job/acme-dev/research", data={"providers": ["gemini", "claude", "openai"], "merger": "claude"})

    ev = list_events(root, job_slug="acme-dev")[0]
    assert ev["kind"] == "research"
    # 3 searches in parallel threads + 1 merge: all counted
    assert len(ev["usage"]) == 4
    assert ev["tokens_in"] == 3 * 1000 + 300 and ev["tokens_out"] == 3 * 200 + 100
    totals = usage_totals(ev["usage"])
    assert totals["claude:fake"]["calls"] == 2 and totals["all"]["searches"] == 9
    assert "tokens total: in 3,300, out 700, 4 model calls" in ev["log"]

    page = c.get(f"/events/{ev['id']}").text
    assert "Tokens: 4,000" in page and "Total gemini:fake" in page
    assert "TOTAL all" in c.get(f"/events/{ev['id']}/tokens.txt").text
    assert "4,000" in c.get("/events").text

    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/events/{ev['id']}/download.zip").content))
    assert "tokens.txt" in z.namelist()


def test_failed_model_call_is_counted():
    from jobwiki.applog import model_call, usage_sink

    class Sink:
        calls = []

        def add_call(self, call):
            self.calls.append(call)

    token = usage_sink.set(Sink())
    try:
        with model_call("x:y", "generate", "hi"):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    finally:
        usage_sink.reset(token)
    assert Sink.calls[0]["ok"] is False and "boom" in Sink.calls[0]["error"]


def test_resume_compare_statuses():
    from jobwiki.resume_diff import compare

    master = """---
name: Me
---
## Experience

### Dev — Acme (2020 – 2024)

- Built a Python service on AWS that handled 1,000 requests per day.
- Wrote tests for the payment flow and the user flow.
- Led a team of 3 people to ship the mobile app on time.
- Cut cloud costs by 20% by moving jobs to spot instances.
"""
    job = """# Me

## Experience

### Dev — Acme (2020 – 2024)

- Cut cloud costs by 20% by moving jobs to spot instances.
- Built a Python service on AWS that handled 1,000 requests per day.
- Wrote tests for the payment flow.
- Built a Kubernetes platform used by 50 teams.
"""
    lines, cut = compare(job, master)
    by_text = {l.text[:12]: l for l in lines if l.kind == "bullet"}
    assert by_text["Cut cloud co"].status == "kept" and by_text["Cut cloud co"].moved_from == 4
    assert by_text["Built a Pyth"].status == "kept"
    assert by_text["Wrote tests "].status == "shortened"
    assert by_text["Built a Kube"].status == "new"
    assert [c.text[:8] for c in cut] == ["Led a te"]


def test_resume_page_and_downloads(client):
    c, root = client
    c.post("/upload", data={"company": "Acme", "role": "Dev", "job_text": "Need Python and AWS.", "company_text": "x"})
    assert c.get("/job/acme-dev/resume").status_code == 404  # no resume yet

    folder = root / "jobs/acme-dev"
    master = (root / "me/resume-master.md").read_text()
    body = master.split("---", 2)[2]
    (folder / "resume.md").write_text("# Name\n" + body + "\n- Built a brand new thing nobody did.\n")
    import frontmatter
    post = frontmatter.load(folder / "job.md")
    post["keywords"] = ["python", "aws"]
    (folder / "job.md").write_text(frontmatter.dumps(post) + "\n")

    page = c.get("/job/acme-dev/resume")
    assert page.status_code == 200
    assert "How my resume matches this job" in page.text and "<mark>" in page.text
    assert "Check these lines" in page.text and "brand new thing" in page.text
    assert "Resume for this job" in c.get("/job/acme-dev").text

    txt = c.get("/job/acme-dev/resume-changes.txt").text
    assert "RESUME CHANGES FOR ACME" in txt and "NOT in my master" in txt and "Job skills in this resume" in txt

    for url in ("/job/acme-dev/resume.docx", "/job/acme-dev/resume.docx?clean=1"):
        r = c.get(url)
        assert r.status_code == 200 and r.content[:2] == b"PK"  # .docx is a zip
    html = c.get("/job/acme-dev/resume.html")
    assert "attachment" in html.headers["content-disposition"] and "<mark>" in html.text


def test_application_answers_parse_roundtrip(tmp_path):
    from jobwiki.application import Answer, load, save

    answers = [Answer("Work status?", "Yes, no sponsorship needed.", "- short version ok"),
               Answer("An eval that pushed back", "They all scored 1. [why?]", "")]
    save(tmp_path, answers)
    back = load(tmp_path)
    assert [(a.question, a.answer, a.notes) for a in back] == [(a.question, a.answer, a.notes) for a in answers]
    assert back[1].gaps == ["why?"]


def test_application_sent_and_answers_page(client):
    c, root = client
    c.post("/upload", data={"company": "Acme", "role": "SWE", "job_text": "Need evals.", "company_text": "x"})
    c.post("/job/acme-swe/generate", data={"provider": "gemini"})
    assert "Add form answers" in c.get("/job/acme-swe").text

    r = c.post("/job/acme-swe/application", data={
        "question": ["Work status?", "Eval that pushed back", ""],
        "answer": ["Yes, no sponsorship needed.", "Judges gave 1 to all. [why?]", ""],
        "notes": ["short version", "they may ask: why 1?", ""],
    }, follow_redirects=False)
    assert r.status_code == 303
    page = c.get("/job/acme-swe").text
    assert "Application form answers (2)" in page and "Judges gave 1 to all" in page and "1 gap(s)" in page

    # the interview sheet and practice file see the answers; notes are not sent to the model
    from jobwiki.pipeline import build_sources
    from jobwiki.wiki import get_job
    src, _ = build_sources(get_job("acme-swe", root), root, top=4)
    assert "WHAT I ALREADY WROTE IN THEIR APPLICATION FORM" in src and "they may ask" not in src
    assert "WHAT I WROTE IN THEIR APPLICATION FORM" in c.get("/job/acme-swe/practice.txt").text

    r = c.post("/job/acme-swe/sent", data={"applied": "2026-12-01", "via": "company site"}, follow_redirects=False)
    ev_url = r.headers["location"]
    ev_page = c.get(ev_url).text
    assert "This is what I sent" in ev_page and "Application form answers (2)" in ev_page and "Resume" in ev_page
    assert "applied: '2026-12-01'" in (root / "jobs/acme-swe/job.md").read_text()
    assert "See exactly what I sent" in c.get("/job/acme-swe").text
    assert "no sponsorship needed" in c.get(f"{ev_url}/application.txt").text

    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(c.get(f"{ev_url}/download.zip").content))
    assert "application-answers.txt" in z.namelist()

    answers = c.get("/answers?q=sponsorship").text
    assert "Work status?" in answers and "Eval that pushed back" not in answers
    assert "My answers" in c.get("/").text
    assert c.get("/job/acme-swe/application").status_code == 200


def test_notes_downloads(client):
    import io, zipfile
    c, root = client
    c.post("/upload", data={"company": "Acme", "role": "SWE", "job_text": "Need evals.", "company_text": "x"})
    c.post("/job/acme-swe/application", data={"question": ["Work status?"], "answer": ["Yes."],
                                                "notes": ["no sponsorship needed"]})
    c.post("/job/acme-swe/sent", data={"applied": "2026-12-01", "via": "site"})

    t = c.get("/job/acme-swe/notes.txt")
    assert t.status_code == 200 and "attachment" in t.headers["content-disposition"]
    for part in ("NOTES: Acme - SWE", "Applied: 2026-12-01", "WHAT I SENT", "no sponsorship needed", "HISTORY (events)"):
        assert part in t.text, part
    assert "All notes for this job" in c.get("/job/acme-swe").text

    allq = c.get("/answers/download.txt?q=sponsorship").text
    assert "Work status?" in allq and "NOTES:" in allq
    assert "(no answers yet)" in c.get("/answers/download.txt?q=nothing-like-this").text

    z = zipfile.ZipFile(io.BytesIO(c.get("/notes.zip").content))
    assert {"all-answers.txt", "open-gaps-in-my-stories.txt", "jobs/acme-swe-notes.txt"} <= set(z.namelist())
    assert "All my notes (.zip)" in c.get("/answers").text
