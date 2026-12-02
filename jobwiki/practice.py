"""One .txt file to upload to a Claude chat, so Claude can drill me on interview questions.

No model call: it joins a coach prompt + my material (questions, stories, TMAY, company info).
"""

from __future__ import annotations

import re
from pathlib import Path

from .application import Answer, as_text
from .application import load as load_answers
from .export import md_to_txt, strip_comments
from .wiki import load_stories, read_page

COACH_PROMPT = """\
=== INSTRUCTIONS FOR CLAUDE ===

You are my interview coach. I have a job interview at {company} for the role "{role}".
Help me practice and learn my answers. Everything you need is in this file.

ABOUT ME: English is not my first language. I want to sound natural and simple,
like a friendly American engineer. Talk to me in very simple American English.

HOW TO PRACTICE:
1. Start by asking me one question. Ask ONE question at a time, then wait for my answer.
   Take questions from "QUESTIONS TO PRACTICE". Mix behavioral, technical, and "why us".
2. After my answer, give short feedback:
   - Score from 1 to 5.
   - What was good (1 or 2 points).
   - What to fix: missing STAR part (Situation, Task, Action, Result), missing number,
     too long, "we" instead of "I", or the wrong story for this question.
   - Compare with MY STORIES: did I forget an important fact or number? Did I say a number
     that is different from my story? Tell me.
   - English: fix my grammar and unnatural phrases. Show "You said -> Better".
   - Then show a better short answer (under 1 minute when spoken), built ONLY from my
     stories and my own words. Keep my phrases.
3. Remember which questions I answered badly (score 1 to 3). Ask them again later.
4. Follow-up questions: sometimes ask a follow-up like a real interviewer
   ("What would you do differently?", "How did you measure it?", "What was hard?").
5. If there is "WHAT I WROTE IN THEIR APPLICATION FORM": they have read it. Ask me
   follow-ups about those answers, and check that I say the same facts and numbers.
   The NOTES under each answer are my own reminders (gaps, likely questions).

STRICT RULES:
- Never invent facts about me. Use only what is written in this file.
  If an answer needs a fact that is not here, say "You need a real example here" and
  do not make one up. Text in [square brackets] is a gap I still have to fill.
- Do not tell the same story for two different questions in one round. Warn me if I do.
- Keep your messages short. No long lectures.

MY COMMANDS:
- "next": next question
- "hint": give me the story name and 3 key words, not the full answer
- "show answer": show a good answer from my stories
- "again": ask the same question again
- "harder": ask like a tough interviewer, with follow-ups
- "only behavioral" / "only technical" / "only values": change the type of questions
- "TMAY": I practice "Tell me about yourself"; check time (full under 1.5 min, short under 45 sec)
- "summary": my scores, weak questions, and the top 3 things to practice

Start now: say hi in one sentence and ask the first question.
"""

_SECTION = "\n\n=== {title} ===\n\n{body}\n"


def _clean(md: str | None) -> str:
    """Markdown -> plain text, without comments and the frontmatter."""
    md = re.sub(r"^---\n.*?\n---\n", "", md or "", flags=re.S)
    return md_to_txt(strip_comments(md)).strip()


def _sections(md: str | None) -> dict[str, str]:
    parts = re.split(r"^##\s+(.+?)\s*$", strip_comments(md or ""), flags=re.M)
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def _story_text(path: Path) -> str:
    page = read_page(path)
    body = re.sub(r"<!--.*?-->", "", page.body, flags=re.S)
    meta = []
    for key in ("skills", "lps", "result"):
        value = page.meta.get(key)
        if value:
            meta.append(f"{key}: {', '.join(map(str, value)) if isinstance(value, list) else value}")
    return f"--- STORY: {page.title} ---\n" + "\n".join(meta) + "\n\n" + md_to_txt(body).strip()


def practice_pack(
    root: Path,
    company: str,
    role: str,
    job_post: str = "",
    interview: str = "",
    company_info: str = "",
    fit_for_them: str = "",
    fit_for_me: str = "",
    match: str = "",
    application: str = "",
) -> str:
    out = [COACH_PROMPT.format(company=company or "the company", role=role or "this role")]

    # questions first: the most useful part
    questions = []
    iv = _sections(interview)
    for key in ("Questions they will likely ask", "Their values and my stories"):
        if iv.get(key):
            questions.append(f"From my interview sheet ({key}):\n{_clean(iv[key])}")
    research = _sections(company_info)
    if research.get("Common interview questions"):
        questions.append("What people say they were asked at this company:\n"
                         + _clean(research["Common interview questions"]))
    questions.append(
        "Always practice too:\n- Tell me about yourself.\n- Why this company?\n- Why this role?\n"
        "- Why are you leaving your current job?\n- Tell me about a failure.\n"
        "- Tell me about a conflict with a coworker.\n- What questions do you have for us?"
    )
    out.append(_SECTION.format(title="QUESTIONS TO PRACTICE", body="\n\n".join(questions)))

    if application:
        out.append(_SECTION.format(
            title="WHAT I WROTE IN THEIR APPLICATION FORM (stay consistent with this!)",
            body=application.strip()))

    tmay = root / "me" / "tmay.md"
    if tmay.exists():
        out.append(_SECTION.format(title="MY 'TELL ME ABOUT YOURSELF'", body=_clean(tmay.read_text())))

    stories = [_story_text(p.path) for p in load_stories(root)]
    if stories:
        out.append(_SECTION.format(title="MY STORIES (the only facts about me)", body="\n\n".join(stories)))

    fit = "\n\n".join(
        f"{title}:\n{_clean(text)}" for title, text in
        (("Why I am a good fit for them", fit_for_them), ("Why they are a good fit for me", fit_for_me)) if text
    )
    if fit:
        out.append(_SECTION.format(title="WHY WE FIT", body=fit))

    for key in ("Why this company? Why this role?", "Questions I will ask them", "Tech to review"):
        if iv.get(key):
            out.append(_SECTION.format(title=key.upper(), body=_clean(iv[key])))

    if match:
        m = _sections(match)
        gaps = m.get("What to improve")
        if gaps:
            out.append(_SECTION.format(title="MY GAPS FOR THIS JOB (be ready for these)", body=_clean(gaps)))

    if company_info:
        out.append(_SECTION.format(title=f"ABOUT {company.upper() or 'THE COMPANY'} (from web research, with links)",
                                   body=_clean(company_info)))
    if job_post:
        out.append(_SECTION.format(title="THE JOB POST", body=job_post.strip()))
    return "".join(out).strip() + "\n"


def practice_pack_for_job(job, root: Path) -> str:
    def read(name: str) -> str:
        f = job.folder / name
        return f.read_text() if f.exists() else ""

    fit = _sections(read("fit.md"))
    company_info = read("company-research.md") or read("company.md")
    return practice_pack(
        root, str(job.meta.get("company") or ""), str(job.meta.get("role") or ""),
        job_post=job.body, interview=read("interview.md"), company_info=company_info,
        fit_for_them=fit.get("Why I am a good fit for them", ""),
        fit_for_me=fit.get("Why they are a good fit for me", ""), match=read("match.md"),
        application=as_text(load_answers(job.folder)),
    )


def practice_pack_for_event(ev: dict, root: Path) -> str:
    return practice_pack(
        root, ev.get("company") or "", ev.get("role") or "",
        job_post=ev.get("job_post") or "", interview=ev.get("interview") or "",
        company_info=ev.get("company_info") or "", fit_for_them=ev.get("fit_for_them") or "",
        fit_for_me=ev.get("fit_for_me") or "", match=ev.get("match") or "",
        application=as_text([Answer(a["question"], a["answer"], a.get("notes", ""))
                             for a in ev.get("application") or []]),
    )
