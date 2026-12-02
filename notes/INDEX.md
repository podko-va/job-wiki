# job-wiki — Index

Start here. This file lists every note, every change, and every idea.
Update it at the end of each work session.

## Notes

| File | What is inside |
|---|---|
| [summary.md](summary.md) | The whole project in one file: goal, how it works, structure, how to run, decisions |
| [sessions/2026-11-25.md](sessions/2026-11-25.md) | Session notes: steps 1–4, what we decided and why |
| [ideas/](ideas/) | One file per idea (see the list below) |

Personal data is NOT here. It lives in `wiki/` (git-ignored):
`wiki/me/amazon-lp-map.md` has the "fill before interview" checklist.

## Changes (newest first)

| Date | Change |
|---|---|
| 2026-12-01 | Ready for GitHub: `.gitignore` covers `wiki/`, `.env*`, `*.db`, `*.log`, downloads, `.claude/`. `templates/` = empty forms for every wiki file (resume, story, TMAY, skills, question map, job, company, notes, application) + README. `env.example`. New README. Personal details removed from code comments, tests, and notes. First commit |
| 2026-12-01 | Notes downloads (`jobwiki/notes_export.py`, no model call): per job `/job/<slug>/notes.txt` (what I sent, form answers + notes, fit, what to improve, interview sheet, history); `/answers/download.txt` (all answers + notes, follows search); `/notes.zip` (all of it + open gaps in my stories) |
| 2026-12-01 | Application form answers (`jobwiki/application.py`, `wiki/jobs/<slug>/application.md`: `## Q:` + answer + `### Notes`). Edit in the browser (char count, gaps, copy). "I applied" button → event `sent` with a copy of the resume, cover letter, and form answers; job.md status=applied, applied date, applied_via. Page `/answers` (all answers, all jobs, search). Answers go to the model as SOURCE (notes do not); interview sheet gets "What I wrote in their form"; practice file gets answers + notes. Event: column `application`, card, .txt, in .zip |
| 2026-12-01 | "Resume for this job" page (`jobwiki/resume_diff.py`, no model call): compares resume.md with the master line by line (kept / same words new order / shortened / words changed / rewritten / NOT in master; moved up; joins 2 master bullets; cut list), job skills highlighted, skill coverage %, match score + have/partly/missing. Downloads: changes .txt, .docx highlighted + clean (python-docx), standalone .html, print to PDF. Changes .txt also in the event .zip |
| 2026-11-25 | Tokens per model call: `applog.model_call` records model, what, seconds, input/output tokens, web searches, ok/error → running event (ContextVar `usage_sink`, copied into research threads). Event: new columns `usage` (JSON per call), `tokens_in`, `tokens_out`. Shown: event page "Tokens" table + totals by model, History column, job history, progress bar (live), live log; `tokens.txt` download + in .zip. Gemini thinking tokens count as output, Claude cache tokens as input |
| 2026-11-25 | Practice file for a Claude chat (`jobwiki/practice.py`, no model call): coach prompt (one question at a time, score, STAR + numbers check against my stories, English fixes, better answer from my words, repeat weak questions, commands next / hint / show answer / harder / TMAY / summary) + questions + TMAY + all stories + fit + gaps + company research + job post. Button on the job page and the event page, also in the event .zip |
| 2026-11-25 | App log (`jobwiki/applog.py`): every model request → terminal + `wiki/app.log` (model, what, prompt size, time, tokens, web searches, errors) + pipeline steps. Progress bar: generate / research run as background tasks (`jobwiki/tasks.py`), page polls `/tasks/<id>` every second: bar, step N of M, time, live log, then opens the result. Finished steps in logs start with ✓ / ✗ |
| 2026-11-25 | Multi-model research: gemini + claude + openai search the web at the same time (`research/<model>.md`, a failed model is skipped), Claude merges → `company-research.md` (values, main tasks, interview process, common questions, take-home repos, culture; marks [gemini]/[claude]/[openai], "models disagree"; all links by model) + `fit.md` (why I fit them / why they fit me). Event: new fields `fit_for_them`, `fit_for_me`, `research_raw`; links have `provider`; old DB gets new columns. New CLI `models` lists model names my keys can use |
| 2026-11-25 | Fix: "cannot import links_section" came from an old server still running old code. `web` now auto-reloads (uvicorn reload + watchfiles) on .py / .html / prompt changes. Checked all 3 providers reach their API (fake keys → 401/400 = request code OK) |
| 2026-11-25 | Event log: every request (upload / research / generate, web and CLI) is an event in SQLite `wiki/events.db` + one line in `wiki/events.log`. Each event keeps a snapshot: job post, company info + proof links, resume, cover letter, match (score + skills I have / partly / missing), interview sheet, step log. Pages `/events` (search) and `/events/<id>`; downloads: everything .zip, log .txt, all fields .json, each field .txt. Research prompt: a link after each fact |
| 2026-11-25 | Company research from the web (`research`, all 3 models with web search, real links added from the API) → `company-research.md`. New output `interview.md`: values → my stories, likely questions, tech to review, why this company, questions to ask, gaps, reminders. Web: "Find company info" button + "Before the interview" card + .txt download |
| 2026-11-25 | Project notes: this index, summary, session notes, ideas folder |
| 2026-11-25 | Resume, stories, TMAY: fixes from my answers (details in `wiki/`) |
| 2026-11-25 | Step 4: web page (FastAPI). Upload job + company → generate → download resume.txt / cover-letter.txt, match result on the page. `match.md` prompt: score first + "What to improve" |
| 2026-11-25 | STAR stories + TMAY + question map in `wiki/me/`. Stories matched by `skills` and `lps`. `todo` and `<!-- -->` notes are never sent to the model. Rule: [brackets] are not facts |
| 2026-11-25 | Step 3: Claude and OpenAI providers. `compare` (drafts per model) and `choose` commands |
| 2026-11-25 | Step 2: Gemini provider, prompts in `prompts/`, `extract` + `generate`, number check, `history/` |
| 2026-11-25 | Master resume written from the user's resume (wording unchanged) |
| 2026-11-25 | Step 1: wiki loader, job list, story picker, CLI, tests |

## Ideas

Status: 💡 idea · 🔜 next · ✅ done

| Idea | Status | File |
|---|---|---|
| First real run with real keys, then tune prompts | 🔜 | [ideas/first-real-run.md](ideas/first-real-run.md) |
| First git commit | 🔜 | — |
| Fact check with a second model call | 💡 | [ideas/fact-check-pass.md](ideas/fact-check-pass.md) |
| Compare models side by side on the web page | 💡 | [ideas/web-compare.md](ideas/web-compare.md) |
| Export to PDF / DOCX | 💡 | [ideas/export-pdf-docx.md](ideas/export-pdf-docx.md) |
| Job tracker on the web page (status, dates); can build on events.db | 💡 | [ideas/job-tracker.md](ideas/job-tracker.md) |
| Interview prep page: stories + TMAY for this job | ✅ (interview.md) |
| Application questions: draft answers from my stories with a model | 💡 (now written with Claude in chat, saved by hand) | [ideas/interview-prep-page.md](ideas/interview-prep-page.md) |
| Load the job post from a URL (web search code can help now) | 💡 | [ideas/job-from-url.md](ideas/job-from-url.md) |
| Cost and time per run (tokens + time are saved now; only $ prices are missing) | 💡 | [ideas/cost-tracking.md](ideas/cost-tracking.md) |
| Edit stories and resume on the web page | 💡 | [ideas/web-editor.md](ideas/web-editor.md) |

## Known problems

- No real model call with a real key has been tested by Claude (sandbox can't read `.env`). With fake keys all 3 providers reach the API, so the request code is OK.
- `extract` rewrites `job.md` frontmatter, so `# comments` in it are lost.
- Default model names (`gemini-2.5-flash`, `gpt-5`) may be old. Check and set them in `.env`.
- Progress bar moves per finished step, not inside one model call (one call can be 30–90 s; the stripes show it is alive).
- Tasks live in memory: if the server restarts (for example, auto-reload after a code change), a running task is lost. The event stays as "running".
- Web research can be wrong or old. Interview sites are opinions (marked "people say"). Check the links.
- Auto-research inside "Make" still uses one model (fast). The full 3-model search is the button in card 2.
- Take-home repos on GitHub are often candidates' own solutions, not official tasks.
- Master resume has a note inside a bullet: "(you can use a different verb here that makes sense)". It goes to the model as text. Move it into a <!-- comment -->.
- Events made before this change have no token numbers.
- Practice file from an event uses my CURRENT stories and TMAY (the event does not copy them).
- Each event copies the full texts, so `events.db` grows (fine for one person, a few MB).
- Match summary is parsed from the match.md table. If a model breaks the table format, the skill chips are empty (full text is still saved).
- Gemini links are Google redirect links, not the real page URLs.
