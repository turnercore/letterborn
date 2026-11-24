"""Photos of handwritten letters, through the Box connector: the owner drops them in Letterborn/Inbox.

Box covers the owner's whole account, so nothing outside the Letterborn folder is opened, and nothing of the rest is kept.
https://developer.box.com/reference
"""

import hashlib
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pypdfium2
from PIL import Image

from . import paper, post, store

PICTURES = (".jpg", ".jpeg", ".png")
SETTLED = timedelta(minutes=30)  # a letter with a newer file may not be all there yet
LIMIT = 50_000_000  # bytes a letter may have


class Unreadable(Exception):
    """The owner put something there we cannot take in. Says so in words for them."""


def ready():
    return bool(store.setting("box.connector"))


def _call(path, method="GET", body=None):
    data = None if body is None else json.dumps(body).encode()
    return paper.call(f"{store.setting('box.connector').rstrip('/')}/2.0/{path}", method, data, {"Content-Type": "application/json"})


def _items(folder):
    start = 0
    while True:
        page = json.loads(_call(f"folders/{folder}/items?fields=id,type,name,size,created_at&limit=1000&offset={start}"))["entries"]
        yield from page
        start += 1000
        if len(page) < 1000:
            return


def _folder(name, parent):
    """Its id. Made if it is not there: Box takes no two names that differ only in capitals."""
    for item in _items(parent):
        if item["type"] == "folder" and item["name"].casefold() == name.casefold():
            return item["id"]
    return json.loads(_call("folders", "POST", {"name": name, "parent": {"id": parent}}))["id"]


def _put(file):
    return datetime.fromisoformat(file["created_at"])


def _path():
    return store.data() / "config" / "box.json"


def fetch():
    """Letters not taken before. One that cannot be read is left there, named, and does not hold up the rest."""
    known = store.read_json(_path(), {})  # {source: {"files": [ids], "done": bool}}
    taken = {id for letter in known.values() for id in letter["files"]}
    inside = list(_items(_folder("Inbox", _folder("Letterborn", "0"))))
    letters = [(f"the folder {i['name']!r}", [f for f in _items(i["id"]) if f["type"] == "file"]) for i in inside if i["type"] == "folder"]
    loose = [item for item in inside if item["type"] == "file"]
    letters += [(repr(item["name"]), [item]) for item in loose if item["name"].lower().endswith(".pdf")]
    letters.append(("the loose files", [item for item in loose if not item["name"].lower().endswith(".pdf")]))

    wrong = []
    for name, files in letters:
        # A letter half taken when a run died is the same letter, whatever was added since.
        started = [s for s, letter in known.items() if not letter["done"] and set(letter["files"]) & {f["id"] for f in files}]
        for source in [*started, None]:
            part = [f for f in files if (f["id"] in known[source]["files"] if source else f["id"] not in taken)]
            if not part:
                continue
            if not source and store.now() - max(_put(f) for f in part) < SETTLED:
                continue
            try:
                yield _letter(part, known, source)
            except (Unreadable, OSError) as error:
                wrong.append(f"{name} in your Box Inbox: {error}")
    if wrong:
        raise Unreadable("; ".join(wrong))


def _letter(files, known, source):
    files.sort(key=lambda f: (_put(f), f["name"]))
    waits = "The letter waits until you swap it or take it out"
    if sum(f["size"] for f in files) > LIMIT:
        raise Unreadable(f"it is bigger than {LIMIT // 1_000_000} MB and is left there")
    for file in files:
        if not file["name"].lower().endswith((*PICTURES, ".pdf")):
            raise Unreadable(f"{file['name']!r} is not a JPEG, PNG or PDF. {waits}")
    ids = [f["id"] for f in files]
    source = source or f"box:{hashlib.sha256(' '.join(sorted(ids)).encode()).hexdigest()[:24]}"
    folder = store.data() / "cache" / source.replace(":", "-")
    pages = []
    try:
        for i, file in enumerate(files, 1):
            pages.append(folder / f"{i}{Path(file['name']).suffix.lower()}")
            store.write(pages[-1], _call(f"files/{file['id']}/content"))
            try:
                _open(pages[-1])
            except Exception:
                raise Unreadable(f"{file['name']!r} cannot be opened. {waits}") from None
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    def record(done):
        known[source] = {"files": ids, "done": done}
        store.write_json(_path(), known)

    def finish():
        record(True)
        shutil.rmtree(folder, ignore_errors=True)

    record(False)  # before anything is done with it, so it can never come in as two letters
    return post.Item(source, "box", pages, finish)


def _open(page):
    """Raises if a page is not what its name says."""
    if page.suffix == ".pdf":
        pypdfium2.PdfDocument(page).close()
    else:
        with Image.open(page, formats=("JPEG", "PNG")) as image:
            image.load()
