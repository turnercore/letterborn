"""Paper in: the mailings in a Dropscan scanbox. Reads only; it never forwards, destroys or asks for a scan.

https://api.dropscan.de/v1/docs
"""

import json
import urllib.error
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

from . import call

API = "https://api.dropscan.de/v1"


class Mailing(NamedTuple):
    id: str
    status: str  # ready | not-scanned (look again next run) | failed (look again next run) | no-scan (none will come)
    pdf: Path | None  # the scan, when ready
    detail: str = ""  # for the owner, when there is something to say


def _get(base, path, token):
    # With no token, `base` is a Sprites connector's gateway address and the gateway adds it:
    # https://docs.fly.io/sprites/concepts/connectors
    return call(base.rstrip("/") + path, headers={"Authorization": f"Bearer {token}"} if token else {})


def list_mailings(base, scanbox=None, token=None):
    """Every mailing as Dropscan describes it, newest first."""
    found = []
    while True:
        query = {"scanbox_id": scanbox, "older_than": found[-1]["uuid"] if found else None}
        page = json.loads(_get(base, "/mailings?" + urlencode({k: v for k, v in query.items() if v}), token))
        for mailing in page:
            if str(uuid.UUID(mailing["uuid"])) != mailing["uuid"]:  # it becomes a file name and a URL
                raise ValueError("Dropscan sent a mailing id that is not a uuid")
            if scanbox and str(mailing["scanbox_id"]) != str(scanbox):
                raise ValueError("Dropscan sent mail from another scanbox")
        if page and page[-1]["uuid"] in {m["uuid"] for m in found}:
            raise ValueError("Dropscan sent the same page twice")
        found += page
        if len(page) < 100:  # 100 is a full page
            return found


def fetch(base, folder, seen, scanbox=None, token=None):
    """The mailings whose ids are not in `seen`, oldest first, with each finished scan saved in `folder` as <id>.pdf.

    Add an id to `seen` once the letter is safely kept, or once the owner knows no scan will come.
    """
    new = [m for m in reversed(list_mailings(base, scanbox, token)) if m["uuid"] not in seen]
    return [_fetch(base, Path(folder), m, token) for m in new]


def check(base, scanbox):
    """The mailings, if they and their scans can be read. Raises if not."""
    found = list_mailings(base, scanbox)
    try:
        _get(base, f"/mailings/{uuid.UUID(int=0)}/pdf", None)  # no such letter, so none is opened
    except urllib.error.HTTPError as e:
        if e.code != 404:  # a connector that allows the list alone answers 403
            raise
    return found


def _fetch(base, folder, mailing, token):
    id, status, scanned = mailing["uuid"], mailing["status"], mailing.get("scanned_at")
    # Not `status` alone: a scanned letter goes on to be destroyed or forwarded, and its scan stays.
    if mailing.get("scans_destroyed_at"):
        return Mailing(id, "no-scan", None, "Its scan was deleted at Dropscan.")
    if not scanned:
        if status in ("destroyed", "forwarded"):
            return Mailing(id, "no-scan", None, f"It was {status} without being scanned.")
        return Mailing(id, "not-scanned", None, "It has arrived, and its scan is not ready yet.")
    try:
        pdf = _get(base, f"/mailings/{id}/pdf", token)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return Mailing(id, "failed", None, f"Dropscan answered {e.code} for its scan.")
        # A 404 means the scan is not there yet, or that it has no PDF and never will. After a day the owner is told.
        if datetime.now(timezone.utc) - datetime.fromisoformat(scanned) < timedelta(days=1):
            return Mailing(id, "not-scanned", None, "It was scanned, and the PDF is not ready yet.")
        return Mailing(id, "failed", None, "Dropscan has no PDF of it. It may not be a letter; look in Dropscan.")
    except OSError as e:
        return Mailing(id, "failed", None, f"Its scan could not be downloaded: {e}")
    if not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-1024:]:
        return Mailing(id, "failed", None, "Dropscan sent something that is not a whole PDF.")
    folder.mkdir(parents=True, exist_ok=True)
    part, path = folder / f".{id}.part", folder / f"{id}.pdf"
    part.write_bytes(pdf)
    part.replace(path)
    # Dropscan leaves a sealed enclosure unopened until it is asked, and half of its own sample letters say so.
    whole = mailing.get("fully_scanned", True)
    return Mailing(id, "ready", path, "" if whole else "Part of it is not scanned yet; Dropscan scans that on request.")
