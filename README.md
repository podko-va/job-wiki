# job-wiki

Tailor your resume, cover letter, and interview prep to each job, using **only your own facts
and your own words**.

You keep your real material in a private folder of Markdown files: your full resume, STAR stories,
and "Tell me about yourself". For each job you paste the job post. The app:

- picks the stories that match the job,
- asks a model (Gemini, Claude, or OpenAI) to cut and reorder your material for this job,
- searches the web for the company's values, interview questions, and take-home tasks, with a link for every fact,
- shows what changed compared to your master resume, so the model cannot quietly invent a bullet,
- saves every request and everything you sent, so you know what you told each company.

It runs on your computer. Your data never goes into git.

## Your data stays private

| Where | What | In git? |
|---|---|---|
| `wiki/` | Your resume, stories, jobs, form answers, history (`events.db`), logs | **No** (git-ignored) |
| `.env` | Your API keys | **No** (git-ignored) |
| `examples/wiki/` | A fake person, so you can try the app | Yes |
| `templates/` | Empty forms for every file | Yes |

Before you push, check with `git status` that nothing from `wiki/` or `.env` is listed.

## Setup

Python 3.11+.

```bash
git clone <this repo>
cd job-wiki
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m jobwiki init        # makes ./wiki from examples/wiki (fake data to try the app)
cp env.example .env           # then put your API keys in .env
```

You only need a key for the providers you use. Get them here:
[Gemini](https://aistudio.google.com/apikey),
[Claude](https://console.anthropic.com/),
[OpenAI](https://platform.openai.com/api-keys).

## Add your own material

Start with the files in [templates/](templates/README.md). Each one has notes inside on how to fill it.

1. **Resume:** replace `wiki/me/resume-master.md` with your FULL resume, every job and every bullet.
   The app only picks and cuts. It never adds a bullet that is not here.
2. **Stories:** delete the example stories in `wiki/me/stories/`. Add one file per STAR story
   from [templates/me/stories/00-story.md](templates/me/stories/00-story.md). The `skills:` tags
   decide which story is picked for a job.
3. **Tell me about yourself:** `wiki/me/tmay.md`.
4. Optional: `wiki/me/skills.md`, `wiki/me/question-map.md`.

Tips:

- Write `[a gap like this]` when you don't know a fact yet. Brackets never go into a resume,
  and the app lists all open gaps for you.
- Text in `<!-- comments -->` and the `todo:` list are notes for you. They are never sent to the model.
- Write the way you talk. The model is told to keep your phrases.

## Web page

```bash
python -m jobwiki web          # open http://127.0.0.1:8000
```

1. **Add a job:** paste the job post and the company name.
2. **Find company info:** Gemini, Claude, and OpenAI search the web at the same time.
   Claude merges what they found: values, main tasks, interview process, common interview
   questions, take-home repos, culture. Every fact has a link. You also get
   "why I fit them" and "why they fit me".
3. **Make:** resume, cover letter, stories, match (score + have / missing), and a
   "before the interview" sheet. A progress bar and a live log show what the models do.
4. **Resume for this job:** what changed compared to your master resume (kept, shortened,
   rewritten, NOT in master), job skills highlighted, skill coverage. Download .docx
   (highlighted or clean), .html, or print to PDF.
5. **Application form answers:** save their form questions, your answers, and notes for yourself.
   Click **I applied** to save a copy of exactly what you sent.
6. **Practice:** download a .txt, attach it in a new Claude chat, and send "Start".
   Claude asks you interview questions one at a time and checks your answers against your stories.
7. **History:** every request is an event with its own page: model, tokens, links, all texts,
   the log. Download one event as a .zip.
8. **My answers:** all your form answers from all jobs, with search. Download all your notes as a .zip.

## Command line

```bash
python -m jobwiki jobs                                  # list jobs
python -m jobwiki models                                # model names your keys can use
python -m jobwiki research --job example-acme-backend   # all models search the web, Claude merges
python -m jobwiki generate --job example-acme-backend   # resume, cover letter, stories, match, interview
python -m jobwiki generate --job example-acme-backend --only resume --provider claude

# try several models on the same job, then keep the best draft
python -m jobwiki compare --job example-acme-backend --providers gemini claude openai --only resume
python -m jobwiki choose  --job example-acme-backend --from claude --only resume
```

## Settings (.env)

| Name | Default | What |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `claude`, or `openai` |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | | Your keys |
| `GEMINI_MODEL` | `gemini-2.5-flash` | |
| `CLAUDE_MODEL` | `claude-opus-5-5` | |
| `CLAUDE_EFFORT` | `medium` | `low`, `medium`, `high` |
| `OPENAI_MODEL` | `gpt-5` | |

## Folders

```
jobwiki/            the app (FastAPI web page, CLI, model clients in llm/)
prompts/            the prompts: rules.md is the system prompt for every file, one file per output
templates/          empty forms for your files
examples/wiki/      fake data; `init` copies it to wiki/
wiki/               YOUR data (git-ignored)
  me/               resume-master.md, tmay.md, stories/*.md
  jobs/<slug>/      job.md, company.md, notes.md, application.md,
                    generated files, research/, drafts/, history/
  events.db         history of every request
notes/              project notes for development (no personal data)
tests/              pytest, with fake models (no API calls)
```

## Prompts

All models get the same prompts, so comparing them is fair. Edit `prompts/*.md` freely.
The main rules (in `prompts/rules.md`): only facts from your files, keep your words,
simple natural American English.

Every generated file starts with a comment: which model, when, which stories.
If the model wrote a number that is not in your files, you get a `CHECK:` line.

## Tests

```bash
pytest
```
