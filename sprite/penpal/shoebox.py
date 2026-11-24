"""The archive of scans and sent letters, as PDFs in Box: Letterborn/<pen pal>. Without Box there is none.

Nothing is read back from it, and nothing in it is changed or deleted. That is for the owner to do.
"""

import hashlib
import io
import json
import time
import urllib.error
from pathlib import Path

from PIL import Image, ImageOps

from . import box, letters, store


def keep(pal):
    """File what is not there yet: each scan the owner sent, and the PDF of each letter sent to them. One on paper, or that answers
    a photo from Box, is filed as soon as it is fit to be seen, for they may be waiting for it there."""
    if not box.ready():
        return
    where = store.setting("box.connector")  # another connector may be another account
    filed = store.read_json(pal.dir / "shoebox.json", {})
    missing = {name: path for name, path in _papers(pal) if filed.get(name) != where}
    if not missing:
        return
    folder = box.folder(pal.setup["name"], box.folder("Letterborn", "0"))
    problem = None
    for name, path in missing.items():
        try:
            _file(folder, name, pal.dir / path)
        except Exception as error:  # one that fails does not hold up the rest, and is tried again tomorrow
            problem = error
            continue
        filed[name] = where
        store.write_json(pal.dir / "shoebox.json", filed)
    if problem:
        raise problem


def _papers(pal):
    for number, entry in sorted(pal.ledger()["letters"].items()):
        for path in entry.get("files", []):
            if not path.endswith(letters.TEXT):
                yield Path(path).stem, path
        reply = entry.get("reply", {})
        early = entry["state"] == "answered" and not reply.get("unfit") and (entry["kind"] == "box" or reply["payload"]["channel"] == "paper")
        if entry["state"] == "sent" or early:
            yield f"{number}-out", reply["payload"]["pdf"]


def _file(folder, name, path):
    content = path.read_bytes() if path.suffix == ".pdf" else _pdf(path)
    sha = hashlib.sha1(content).hexdigest()  # Box's own mark of a file
    for title in (name, f"{name} {sha[:8]}"):  # an earlier install's letter may have the first
        try:
            return box.upload(folder, f"{title}.pdf", content)
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise
            if json.loads(error.read())["context_info"]["conflicts"]["sha1"] == sha:  # a run died before it noted this
                return
    raise FileExistsError(f"Box has other files called {name}.pdf and {title}.pdf")


def _pdf(path):
    out = io.BytesIO()
    with Image.open(path) as image:
        page = ImageOps.exif_transpose(image).convert("RGB")
    never = time.gmtime(0)  # the same picture always gives the same file
    page.save(out, "PDF", resolution=page.width / 8.27, quality=90, creationDate=never, modDate=never)
    return out.getvalue()
