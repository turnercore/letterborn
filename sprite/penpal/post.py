"""The post, in and out. This is the seam AgentMail, Dropscan and Pingen go behind.

Until then files stand in for them: post dropped in /data/inbox is the post in, and replies land in /data/outbox.
"""

import json
import os
import shutil
from pathlib import Path
from typing import Callable, NamedTuple

from . import store


class SendFailed(Exception):
    """The provider definitely did not take it, so trying again later is safe. Any other error means "unknown"."""


class Item(NamedTuple):
    source: str  # the provider's id for it; never handled twice
    kind: str  # "email" or "paper"
    files: list[Path]  # text, photos or PDFs
    done: Callable[[], None]  # tell the provider we have our own copy


def fetch(slug=None):
    """New post for one pen pal, or with no slug the paper that has not been routed to anyone yet.

    Drop a file in, or a folder of files for a letter of several. A PDF is a paper scan; anything else came by email.
    """
    folder = store.data() / "inbox" / (slug or "")
    items = []
    for entry in sorted(folder.iterdir()) if folder.is_dir() else []:
        if entry.name.startswith(".") or (slug is None and entry.suffix.lower() != ".pdf"):
            continue
        if entry.is_symlink():
            raise ValueError(f"{entry.name} in the inbox is a link, not a letter")
        files = sorted(f for f in entry.iterdir() if f.is_file() and f.name[0] != ".") if entry.is_dir() else [entry]
        if not files:
            continue
        kind = "paper" if any(f.suffix.lower() == ".pdf" for f in files) else "email"
        source = f"inbox:{entry.name}:{entry.stat().st_mtime_ns}"
        items.append(Item(source, kind, files, (lambda e=entry: shutil.rmtree(e) if e.is_dir() else e.unlink())))
    return items


def _out(payload):
    return store.data() / "outbox" / payload["key"]


def send(payload, folder):
    """Send a reply and return the provider's id for it.

    payload: key (idempotency), channel ("email" or "paper"), to, subject, and text, pdf and pages as paths in `folder`.
    """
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
    return f"outbox:{payload['key']}" if _out(payload).exists() else None


def delivery(channel, provider_id):
    """What the provider says became of something sent, or None."""
    return None
