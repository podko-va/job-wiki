"""Command line.

    python -m jobwiki init                         # copy examples into ./wiki
    python -m jobwiki jobs                         # list all jobs
    python -m jobwiki pick --job example-acme      # best stories for a job
    python -m jobwiki pick -k python aws           # best stories for keywords
    python -m jobwiki extract --job example-acme   # model reads job post -> keywords in job.md
    python -m jobwiki research --job example-acme  # all models search the web, Claude merges
    python -m jobwiki models                       # model names my keys can use (for .env)
    python -m jobwiki generate --job example-acme  # model writes resume, cover letter, stories, match
    python -m jobwiki generate --job example-acme --only resume match
    python -m jobwiki generate --job example-acme --provider claude --model claude-sonnet-5-5
    python -m jobwiki compare --job example-acme --providers gemini claude openai --only resume
    python -m jobwiki choose --job example-acme --from claude
    python -m jobwiki web                          # web page at http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from .select import pick_stories
from .wiki import DEFAULT_ROOT, get_job, load_jobs, load_stories

PACKAGE = Path(__file__).resolve().parent
EXAMPLES = PACKAGE.parent / "examples" / "wiki"


def cmd_init(args) -> int:
    root = Path(args.root)
    if root.exists():
        print(f"{root} already exists, nothing copied.")
        return 1
    shutil.copytree(EXAMPLES, root)
    print(f"Created {root} from examples. Now put your real resume and stories there.")
    return 0


def cmd_jobs(args) -> int:
    jobs = load_jobs(Path(args.root))
    if not jobs:
        print("No jobs yet.")
        return 0
    def field(job, name):
        value = job.meta.get(name)
        return "" if value is None else str(value)

    rows = [
        (j.slug, *(field(j, n) for n in ("company", "role", "status", "applied")))
        for j in jobs
    ]
    header = ("SLUG", "COMPANY", "ROLE", "STATUS", "APPLIED")
    widths = [max(len(r[i]) for r in rows + [header]) for i in range(len(header))]
    for row in [header, *rows]:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)))
    return 0


def cmd_pick(args) -> int:
    root = Path(args.root)
    if args.job:
        keywords = get_job(args.job, root).keywords
        if not keywords:
            print(f"Job '{args.job}' has no `keywords:` in job.md yet.")
            return 1
    else:
        keywords = args.keywords
    print("Keywords:", ", ".join(keywords))
    matches = pick_stories(load_stories(root), keywords, top=args.top)
    if not matches:
        print("No matching stories.")
        return 0
    for m in matches:
        print(f"{m.score:>3}  {m.page.title}  ({m.page.path.name})  hits: {', '.join(m.hits)}")
    return 0


def cmd_extract(args) -> int:
    from .llm import get_llm
    from .pipeline import extract

    root = Path(args.root)
    job = get_job(args.job, root)
    data = extract(job, get_llm(args.provider, args.model), root)
    for key, value in data.items():
        print(f"{key}: {value}")
    print(f"Saved to {job.folder / 'job.md'}")
    return 0


def cmd_research(args) -> int:
    from .events import record
    from .llm import get_llm
    from .pipeline import research_all

    root = Path(args.root)
    job = get_job(args.job, root)
    with record(root, "research", job, model=f"{'+'.join(args.providers)} -> {args.merger}") as ev:
        llms = []
        for p in args.providers:
            try:
                llms.append(get_llm(p))
            except Exception as e:
                print(f"  {p} skipped: {e}")
                ev.log(f"research: {p} skipped: {e}")
        merger = get_llm(args.merger)
        ev.set(model=f"{' + '.join(l.name for l in llms)} -> merged by {merger.name}")
        print(f"Searching with {', '.join(l.name for l in llms)}, merging with {merger.name}...")
        for name, path in research_all(job, llms, merger, root, ev.log).items():
            print(f"  wrote {path}")
        ev.snapshot(job, outputs=[])
    print(f"  saved as event #{ev.id}")
    return 0


def cmd_models(args) -> int:
    """Ask each API which models my key can use. Shows the exact names for .env."""
    from dotenv import load_dotenv

    load_dotenv()
    for provider in args.providers:
        print(f"\n== {provider} ==")
        try:
            names = _list_models(provider)
        except Exception as e:
            print(f"  cannot list: {type(e).__name__}: {str(e)[:200]}")
            continue
        for name in names:
            print(f"  {name}")
    print("\nPut the one you want in .env, for example: GEMINI_MODEL=<name>")
    return 0


def _list_models(provider: str) -> list[str]:
    if provider == "gemini":
        from google import genai

        client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
        return sorted(
            m.name.removeprefix("models/") for m in client.models.list()
            if "generateContent" in (m.supported_actions or []) and "gemini" in m.name
        )
    if provider == "openai":
        from openai import OpenAI

        return sorted(
            (m.id for m in OpenAI().models.list() if m.id.startswith(("gpt-", "o"))), reverse=True
        )
    if provider == "claude":
        import anthropic

        return [m.id for m in anthropic.Anthropic().models.list(limit=50)]
    raise ValueError(provider)


def cmd_generate(args) -> int:
    from .llm import get_llm
    from .pipeline import generate

    from .events import record

    root = Path(args.root)
    job = get_job(args.job, root)
    with record(root, "generate", job, model=args.provider or "") as ev:
        llm = get_llm(args.provider, args.model)
        ev.set(model=llm.name)
        print(f"Model: {llm.name}")
        _print_results(generate(job, llm, root, only=args.only, top=args.top, log=ev.log))
        ev.snapshot(get_job(args.job, root), outputs=args.only)
    print(f"  saved as event #{ev.id}")
    return 0


def _print_results(results) -> None:
    for r in results:
        print(f"  wrote {r.path}")
        for w in r.warnings:
            print(f"    CHECK: {w}")


def cmd_compare(args) -> int:
    from .llm import get_llm
    from .pipeline import drafts_dir, generate

    root = Path(args.root)
    job = get_job(args.job, root)
    failed = []
    for provider in args.providers:
        try:
            llm = get_llm(provider)
            print(f"Model: {llm.name}")
            out = drafts_dir(job, provider)
            _print_results(generate(job, llm, root, only=args.only, top=args.top, out_dir=out))
        except Exception as e:  # one broken provider should not stop the others
            print(f"  {provider} FAILED: {e}")
            failed.append(provider)
    print(f"\nRead the drafts in {job.folder / 'drafts'}/, then:")
    print(f"  python -m jobwiki choose --job {job.slug} --from <provider>")
    return 1 if failed else 0


def cmd_choose(args) -> int:
    from .pipeline import choose

    job = get_job(args.job, Path(args.root))
    for path in choose(job, args.source, only=args.only):
        print(f"  {path}")
    return 0


def cmd_web(args) -> int:
    import uvicorn

    print(f"Open http://{args.host}:{args.port}")
    # reload: the server restarts by itself when the code or prompts change
    os.environ["JOBWIKI_DIR"] = str(Path(args.root).resolve())
    uvicorn.run(
        "jobwiki.web:create_app", factory=True, host=args.host, port=args.port,
        reload=True, reload_dirs=[str(PACKAGE), str(PACKAGE.parent / "prompts")],
        reload_includes=["*.py", "*.html", "*.md"],
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobwiki")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="wiki folder (default: ./wiki)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="create ./wiki from examples").set_defaults(func=cmd_init)
    sub.add_parser("jobs", help="list jobs").set_defaults(func=cmd_jobs)

    p = sub.add_parser("pick", help="pick best stories")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--job", help="job slug (uses keywords from job.md)")
    group.add_argument("-k", "--keywords", nargs="+", help="keywords to match")
    p.add_argument("--top", type=int, default=3)
    p.set_defaults(func=cmd_pick)

    from .llm import PROVIDERS
    from .pipeline import OUTPUTS

    p = sub.add_parser("extract", help="model reads the job post, fills keywords in job.md")
    p.add_argument("--job", required=True)
    p.add_argument("--provider", choices=PROVIDERS, help="default: LLM_PROVIDER from .env")
    p.add_argument("--model", help="exact model name, overrides .env")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("research", help="all models search the web, one model merges")
    p.add_argument("--job", required=True)
    p.add_argument("--providers", nargs="+", choices=PROVIDERS, default=PROVIDERS)
    p.add_argument("--merger", choices=PROVIDERS, default="claude", help="model that joins the results")
    p.set_defaults(func=cmd_research)

    p = sub.add_parser("models", help="list the model names my keys can use")
    p.add_argument("--providers", nargs="+", choices=PROVIDERS, default=PROVIDERS)
    p.set_defaults(func=cmd_models)

    p = sub.add_parser("generate", help="model writes resume / cover letter / stories / match")
    p.add_argument("--job", required=True)
    p.add_argument("--only", nargs="+", choices=OUTPUTS, help="make only these files")
    p.add_argument("--top", type=int, default=4, help="how many stories to use")
    p.add_argument("--provider", choices=PROVIDERS, help="default: LLM_PROVIDER from .env")
    p.add_argument("--model", help="exact model name, overrides .env")
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("compare", help="same job, several models, drafts side by side")
    p.add_argument("--job", required=True)
    p.add_argument("--providers", nargs="+", choices=PROVIDERS, default=PROVIDERS)
    p.add_argument("--only", nargs="+", choices=OUTPUTS)
    p.add_argument("--top", type=int, default=4)
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("choose", help="use one model's drafts as the final files")
    p.add_argument("--job", required=True)
    p.add_argument("--from", dest="source", required=True, choices=PROVIDERS)
    p.add_argument("--only", nargs="+", choices=OUTPUTS)
    p.set_defaults(func=cmd_choose)

    p = sub.add_parser("web", help="start the web page")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_web)

    args = parser.parse_args(argv)
    if args.cmd not in ("init", "web"):  # web sets it up itself
        from .applog import setup_logging

        setup_logging(Path(args.root))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
