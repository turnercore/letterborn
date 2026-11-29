"""The post, in and out. Email goes through AgentMail, photos come in through Box, paper comes through Dropscan and goes through
Pingen.

Files stand in for whatever is not set up: post dropped in /data/inbox is the post in, and replies land in /data/outbox.
"""

import json
import os
import shutil
from pathlib import Path
from typing import Callable, NamedTuple

from . import agentmail, box, paperpost, store


class SendFailed(Exception):
    """The provider definitely did not take it, so trying again later is safe. Any other error means "unknown"."""


class Item(NamedTuple):
    source: str  # the provider's id for it; never handled twice
    kind: str  # "email", "paper" or "box" (a photo of a letter, answered as a paper one is)
    files: list[Path]  # text, photos or PDFs
    done: Callable[[], None]  # tell the provider we have our own copy
    subject: str | None = None
    answers: tuple[str, ...] = ()  # ids that send() returned for earlier letters in the same email thread
    to: str | None = None  # the slug of the pen pal it is for, if the way it came says so


def fetch(now=False):
    """New post from the owner, for whichever pen pal. `now`: they say it is all there, so Box does not wait for more of it.

    Drop a file in, or a folder of files for a letter of several. A PDF is a paper scan; anything else came by email,
    and one in a folder named after a pen pal is in their thread.
    """
    yield from _dropped()
    problems = []
    for where in (agentmail, box, paperpost):  # one that is down does not hold up the others
        try:
            if where.ready():
                yield from box.fetch(now) if where is box else where.fetch()
        except Exception as error:
            problems.append(error)
    if len(problems) > 1:
        raise RuntimeError("; ".join(f"{type(error).__name__}: {error}" for error in problems))
    if problems:
        raise problems[0]


def _dropped():
    folder = store.data() / "inbox"
    items = []
    for entry in sorted(folder.iterdir()):
        if entry.is_dir() and not entry.is_symlink() and (store.data() / "penpals" / entry.name).is_dir():
            thread = tuple(f"outbox:{p.name}" for p in (store.data() / "outbox").glob(f"{entry.name}-????-*"))
            items += [item for one in sorted(entry.iterdir()) for item in _item(one, thread)]
        else:
            items += _item(entry)
    return items


def _item(entry, thread=()):
    if entry.name.startswith(".") or entry.is_symlink():
        return []
    files = sorted(f for f in entry.iterdir() if f.is_file() and not f.is_symlink() and f.name[0] != ".") if entry.is_dir() else [entry]
    if not files:
        return []
    kind = "paper" if any(f.suffix.lower() == ".pdf" for f in files) else "email"
    source = f"inbox:{entry.name}:{entry.stat().st_mtime_ns}"
    done = lambda: shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    return [Item(source, kind, files, done, answers=thread)]


def _out(payload):
    return store.data() / "outbox" / payload["key"]


def send(payload, folder):
    """Send a reply and return the provider's id for it.

    payload: key (idempotency), channel ("email" or "paper"), to, subject, in_reply_to (the source of the letter it
    answers, or None), and text, pdf and pages as paths in `folder`; `colour`, for paper, says how to print it.
    """
    if payload["channel"] == "email" and agentmail.ready():
        return agentmail.send(payload, folder)
    if payload["channel"] == "paper" and paperpost.can_send():
        return paperpost.send(payload, folder)
    partial = _out(payload).with_name(f".{payload['key']}.partial")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    for name in (payload["text"], payload["pdf"], *payload["pages"]):
        shutil.copy(folder / name, partial)
    (partial / "payload.json").write_text(json.dumps(payload, indent=1))
    os.rename(partial, _out(payload))
    return f"outbox:{payload['key']}"


def find(payload):
    """Did this payload get sent? The provider's id, or None if it certainly did not. Raises if that is unknown."""
    if payload["channel"] == "email" and agentmail.ready():
        return agentmail.find(payload)
    if payload["channel"] == "paper" and paperpost.can_send():
        return paperpost.find(payload)
    return f"outbox:{payload['key']}" if _out(payload).exists() else None


def delivery(channel, provider_id):
    """What the provider says became of something sent: "delivered" (it is with the post), None (on its way), or what is wrong."""
    if provider_id.startswith("pingen:") and paperpost.can_send():
        return paperpost.delivery(provider_id)
    return None
