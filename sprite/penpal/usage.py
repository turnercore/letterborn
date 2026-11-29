"""What the providers say was used, by kind and never as money: a line a call in usage.jsonl."""

import json
import sys
from contextlib import contextmanager
from contextvars import ContextVar

from . import store

KINDS = ("input", "output", "cache_read", "reasoning", "images")
_about = ContextVar("about", default={})


def mark(**about):
    """Whose the calls from here on are, and what for: run, pal, task."""
    return _about.set(_about.get() | about)


@contextmanager
def of(**about):
    before = mark(**about)
    try:
        yield
    finally:
        _about.reset(before)


def note(provider, model, said, images=0):
    """`said` is the provider's own count, in its own words. Here no token is of two kinds."""

    def got(*names):
        for name in names:
            found = said
            for key in name.split("."):
                found = found.get(key) if isinstance(found, dict) else None
            if type(found) is int and found > 0:
                return found
        return 0

    given, made = got("input_tokens", "prompt_tokens", "promptTokenCount"), got("output_tokens", "completion_tokens", "candidatesTokenCount")
    cached = got(
        "cache_read_input_tokens", "cached_input_tokens", "prompt_tokens_details.cached_tokens", "prompt_cache_hit_tokens",
        "cachedContentTokenCount",
    )
    thought = got(
        "output_tokens_details.thinking_tokens", "reasoning_output_tokens", "completion_tokens_details.reasoning_tokens",
        "thoughtsTokenCount",
    )
    # Claude counts what it read from its cache, and what it wrote there, next to the rest, and Gemini its thoughts. The others within.
    given = given + got("cache_creation_input_tokens") if provider == "claude" else max(0, given - cached)
    made = made if provider == "gemini" else max(0, made - thought)
    line = {"ts": store.stamp(), "provider": provider, "model": model or "", "task": "", "pal": "", "run": ""} | _about.get()
    line |= zip(KINDS, (given, made, cached, thought, images))
    try:
        with open(store.data() / "usage.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")
    except OSError as error:  # an answer is not lost for it
        print(f"usage: {error!r}", file=sys.stderr, flush=True)


def summary(run):
    """For `status`: of the run with this id, of this calendar month (UTC), and of all time."""
    empty = {"calls": 0} | dict.fromkeys(KINDS, 0)
    last, month, total = dict(empty), dict(empty), dict(empty)
    # shortcut: the whole file is read each time, keep monthly sums once that is slow
    for text in store.read(store.data() / "usage.jsonl").splitlines():
        try:
            line = json.loads(text)
            counted = {"calls": 1} | {kind: int(line[kind]) for kind in KINDS}
            buckets = [total]
            if line["ts"][:7] == f"{store.now():%Y-%m}":
                buckets.append(month)
            if run and line["run"] == run:
                buckets.append(last)
        except (ValueError, LookupError, TypeError):  # half a line, from a full disk
            continue
        for bucket in buckets:
            for kind, count in counted.items():
                bucket[kind] += count
    return {"last_run": last if run else None, "month": month, "total": total}
