# job-wiki — Summary

Last update: 2026-12-01

## Goal

Make a resume, cover letter, and interview stories for each job,
from my own material. Keep everything about each job in one place.

## Main rules (decided)

- **No chat.** It is a pipeline: input → model → new files.
- **Only my facts.** The model is an editor, not a writer. It chooses, orders, and cuts.
  No new numbers, tools, or results.
- **Keep my words.** Copy my bullets and phrases as much as possible.
- **Simple, natural American English.** Short sentences. I must be able to read it and say it out loud.
- **[Square brackets] = gaps, not facts.** Never used in a resume or cover letter.
- **Stories:** short version first, then STAR, then "What I learned".
- **Personal data stays out of git.** `/wiki/` and `.env` are git-ignored. Only `examples/wiki/` is in git.

## How it works

```
job post + company info
   │
   ▼  1. extract (model)      → keywords, must_have, nice_to_have, tone → saved in job.md
   ▼  1b. research: gemini + claude + openai search the web in parallel → research/<model>.md
          Claude merges → company-research.md (with links) + fit.md (why I fit / why they fit me)
   ▼  2. pick (Python)         → best stories by skills + lps tags, plus resume, TMAY, company notes
   ▼  3. generate (model)      → resume.md, cover-letter.md, stories.md, match.md, interview.md
   ▼  4. number check (Python) → CHECK note if a number is not in my files
   ▼  5. event (Python)        → row in wiki/events.db + line in wiki/events.log
```

Every request (upload, research, generate; web or CLI) is an **event** with a snapshot:
job post, company info + proof links, resume, cover letter, match (score, have / partly / missing),
interview sheet, step log. Page `/events/<id>`, download everything as .zip.

The system prompt for every file is `prompts/rules.md`. Each output has its own task prompt.

## Structure

```
jobwiki/
  wiki.py          load resume, stories, jobs (md + frontmatter)
  select.py        score stories: tag +3, title +2, body +1
  pipeline.py      extract, generate, compare drafts, choose
  export.py        markdown → .txt
  events.py        SQLite event log, match/link parsing, .zip export
  applog.py        app log: model requests + steps → terminal and wiki/app.log
  tasks.py         background tasks for the progress bar
  practice.py      .txt for a Claude chat: coach prompt + questions + my stories
  web.py           FastAPI page
  templates/       home.html, job.html, events.html, event.html, base.html
  llm/             base.py, gemini.py, claude.py, openai.py
  __main__.py      CLI
prompts/           rules, extract, research, research-merge, resume, cover-letter, stories, match, interview
examples/wiki/     fake data for `init` (in git)
templates/         empty forms for every wiki file (in git)
wiki/              MY data (git-ignored)
  events.db, events.log   event history
  app.log          model requests and steps
  me/resume-master.md, me/tmay.md, me/amazon-lp-map.md, me/stories/*.md
  jobs/<slug>/     job.md, company.md, research/<model>.md, company-research.md, fit.md, generated files, drafts/<model>/, history/
notes/             these notes
tests/             pytest, fake model, no API calls
```

## How to run

```bash
source .venv/bin/activate
python -m jobwiki web                                 # web page: http://127.0.0.1:8000
python -m jobwiki research --job <slug>               # all 3 search, Claude merges
python -m jobwiki models                              # model names my keys can use
python -m jobwiki generate --job <slug> --provider claude
python -m jobwiki compare --job <slug> --providers gemini claude openai --only resume
python -m jobwiki choose --job <slug> --from claude
pytest
```

`.env`: `LLM_PROVIDER`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`,
optional `GEMINI_MODEL`, `CLAUDE_MODEL`, `CLAUDE_EFFORT`, `OPENAI_MODEL`.

## Models

- Gemini (default `gemini-2.5-flash`), Claude (default `claude-opus-5-5`, effort medium,
  server-side fallback on refusal), OpenAI (default `gpt-5`, Responses API).
- Same prompts for all, so comparing them is fair.

## Where we are

Steps 1–4 are done (CLI, 3 providers, compare/choose, stories, web page),
plus web research about the company and the interview sheet.
Next: first real run, tune prompts, first git commit. See [INDEX.md](INDEX.md).
