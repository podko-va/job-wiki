"""App log: model requests and pipeline steps.

Goes to the terminal (next to the uvicorn lines) and to wiki/app.log.

    2026-11-25 18:10:14  INFO   model -> gemini:gemini-2.5-flash research (prompt 3,120 chars)
    2026-11-25 18:10:52  INFO   model <- gemini:gemini-2.5-flash research ok 38.1s, 5,400 chars, tokens in=1,020 out=1,650
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

log = logging.getLogger("jobwiki")

# Where token usage of each model call goes: the event that is running now (or nothing).
# It is a ContextVar, so each request / thread has its own. See events.record().
usage_sink: ContextVar = ContextVar("jobwiki_usage_sink", default=None)
_FORMAT = "%(asctime)s  %(levelname)-5s  %(message)s"


def setup_logging(root: Path | None = None, level: int = logging.INFO) -> None:
    """Safe to call many times: handlers are added only once."""
    log.setLevel(level)
    log.propagate = False
    if not any(type(h) is logging.StreamHandler for h in log.handlers):
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter(_FORMAT, "%Y-%m-%d %H:%M:%S"))
        log.addHandler(h)
    if root is not None and Path(root).exists():
        path = (Path(root) / "app.log").resolve()
        for h in [h for h in log.handlers if isinstance(h, logging.FileHandler)]:
            if Path(h.baseFilename) == path:
                return
            log.removeHandler(h)  # another wiki folder: write to the new one
            h.close()
        f = logging.FileHandler(path, encoding="utf-8")
        f.setFormatter(logging.Formatter(_FORMAT, "%Y-%m-%d %H:%M:%S"))
        log.addHandler(f)


def _n(x) -> int:
    return int(x or 0)


@contextmanager
def model_call(model: str, what: str, prompt: str, system: str | None = None):
    """Log one model request: start, then time, size, tokens, or the error.
    The token numbers also go to the running event (usage_sink).

    with model_call(self.name, "generate", prompt) as info:
        resp = ...
        info.update(text=text, input_tokens=10, output_tokens=20, searches=0)
    """
    size = len(prompt) + len(system or "")
    log.info(f"model -> {model} {what} (prompt {size:,} chars)")
    log.debug(f"model    prompt start: {prompt[:200]!r}")
    info: dict = {}
    start = time.monotonic()
    error = None
    try:
        yield info
    except Exception as e:
        error = f"{type(e).__name__}: {str(e)[:300]}"
        log.error(f"model <- {model} {what} FAILED after {time.monotonic() - start:.1f}s: {error}")
        raise
    finally:
        call = {
            "model": model,
            "what": what,
            "seconds": round(time.monotonic() - start, 1),
            "input_tokens": _n(info.get("input_tokens")),
            "output_tokens": _n(info.get("output_tokens")),
            "searches": _n(info.get("searches")),
            "ok": error is None,
            "error": error,
        }
        if error is None:
            parts = [f"ok {call['seconds']}s", f"{len(info.get('text') or ''):,} chars",
                     f"tokens in={call['input_tokens']:,} out={call['output_tokens']:,}"]
            if call["searches"]:
                parts.append(f"web searches={call['searches']}")
            if info.get("extra"):
                parts.append(info["extra"])
            log.info(f"model <- {model} {what} " + ", ".join(parts))
        sink = usage_sink.get()
        if sink is not None:
            sink.add_call(call)
