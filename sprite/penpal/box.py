"""Box, through its connector. Photos of handwritten letters come in: the owner drops them in Letterborn/Inbox, or in Letterborn/To <name>.

Box covers the owner's whole account, so nothing outside the Letterborn folder is opened, and nothing of the rest is kept.
https://developer.box.com/reference
"""

import hashlib
import json
import shutil
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pypdfium2
from PIL import Image

from . import pal as pals, paper, post, store

PICTURES = (".jpg", ".jpeg", ".png")
SETTLED = timedelta(minutes=30)  # a letter with a newer file may not be all there yet
LIMIT = 50_000_000  # bytes a letter may have
PAGES = 20  # what letters.page_images takes


class Unreadable(Exception):
    """The owner put something there we cannot take in. Says so in words for them."""


def ready():
    return bool(store.setting("box.connector"))


def _send(path, method, data, kind):
    return paper.call(f"{store.setting('box.connector').rstrip('/')}/{path}", method, data, {"Content-Type": kind})


def _call(path, method="GET", body=None):
    data = None if body is None else json.dumps(body).encode()
    return _send(f"2.0/{path}", method, data, "application/json")


def _items(folder):
    start, total = 0, 1
    while start < total:
        page = json.loads(_call(f"folders/{folder}/items?fields=id,type,name,size,created_at&limit=1000&offset={start}"))
        yield from page["entries"]
        start, total = start + 1000, page["total_count"]  # a page may be short and not the last


def folder(name, parent):
    """Its id. Made if it is not there: Box takes no two names that differ only in capitals."""
    for item in _items(parent):
        if item["type"] == "folder" and item["name"].casefold() == name.casefold():
            return item["id"]
    return json.loads(_call("folders", "POST", {"name": name, "parent": {"id": parent}}))["id"]


def upload(parent, name, content):
    """A new file. Never in the place of another: Box answers 409 if the name is taken."""
    about = json.dumps({"name": name, "parent": {"id": parent}})
    line = uuid.uuid4().hex
    body = f'--{line}\r\nContent-Disposition: form-data; name="attributes"\r\n\r\n{about}\r\n'.encode()
    body += f'--{line}\r\nContent-Disposition: form-data; name="file"; filename="file"\r\n\r\n'.encode()
    _send("upload/files/content", "POST", body + content + f"\r\n--{line}--\r\n".encode(), f"multipart/form-data; boundary={line}")


def _put(file):
    return datetime.fromisoformat(file["created_at"])


def _path():
    return store.data() / "config" / "box.json"


def fetch(now=False):
    """Letters not taken before. One that cannot be read is left there, named, and does not hold up the rest."""
    known = store.read_json(_path(), {})  # {source: {"files": [ids], "to": slug or None, "done": bool}}
    taken = set()
    for source, letter in known.items():
        pages = sorted(_cache(source).glob("[0-9]*"), key=lambda page: int(page.stem))
        whole = len(pages) == len(letter["files"])
        if letter["done"] or whole:
            taken.update(letter["files"])
        if whole and not letter["done"]:  # a run died: the same letter, whatever Box has now
            yield _item(source, pages, known)

    letters, wrong = [], []
    root = folder("Letterborn", "0")
    for place, to in [("Inbox", None), *((f"To {pal.setup['name']}", pal.slug) for pal in pals.pals())]:
        try:
            letters += [(f"{name} in your Box folder {place!r}", files, to) for name, files in _letters(folder(place, root))]
        except OSError as error:
            wrong.append(f"your Box folder {place!r}: {error}")

    for name, files, to in letters:
        try:
            new = [f for f in files() if f["id"] not in taken]
            if new and (now or store.now() - max(_put(f) for f in new) >= SETTLED):
                item = _letter(new, known, to)
                taken.update(f["id"] for f in new)  # they may be moved to a folder not read yet
                yield item
        except (Unreadable, OSError) as error:
            wrong.append(f"{name}: {error}")
    if wrong:
        raise Unreadable("; ".join(wrong))


def _letters(id):
    """What is in a folder, a letter at a time: what to call it, and a way to get its files."""
    inside = list(_items(id))
    loose = [item for item in inside if item["type"] == "file"]
    yield "the loose files", lambda: [f for f in loose if not f["name"].lower().endswith(".pdf")]
    for item in loose:
        if item["name"].lower().endswith(".pdf"):
            yield repr(item["name"]), lambda item=item: [item]
    for item in inside:
        if item["type"] == "folder":
            yield f"the folder {item['name']!r}", lambda id=item["id"]: [f for f in _items(id) if f["type"] == "file"]


def _letter(files, known, to):
    files.sort(key=lambda f: (_put(f), f["name"]))
    waits = "The letter waits until you swap it or take it out"
    if sum(f["size"] for f in files) > LIMIT:
        raise Unreadable(f"it is bigger than {LIMIT // 1_000_000} MB and is left there")
    for file in files:
        if not file["name"].lower().endswith((*PICTURES, ".pdf")):
            raise Unreadable(f"{file['name']!r} is not a JPEG, PNG or PDF. {waits}")
    ids = [f["id"] for f in files]
    source = f"box:{hashlib.sha256(' '.join(sorted(ids)).encode()).hexdigest()[:24]}"
    pages, count = [], 0
    try:
        for i, file in enumerate(files, 1):
            pages.append(_cache(source) / f"{i}{Path(file['name']).suffix.lower()}")
            try:
                store.write(pages[-1], _call(f"files/{file['id']}/content"))
            except OSError as error:
                raise Unreadable(f"{file['name']!r} could not be fetched: {error}") from error
            try:
                count += _open(pages[-1])
            except Exception:
                raise Unreadable(f"{file['name']!r} cannot be opened. {waits}") from None
        if count > PAGES:
            raise Unreadable(f"it has more than {PAGES} pages and is left there")
    except Exception:
        shutil.rmtree(_cache(source), ignore_errors=True)
        raise
    known[source] = {"files": ids, "to": to, "done": False}  # before anything is done with it, so it never comes in as two letters
    store.write_json(_path(), known)
    return _item(source, pages, known)


def _cache(source):
    return store.data() / "cache" / source.replace(":", "-")


def _item(source, pages, known):
    def done():
        known[source]["done"] = True
        store.write_json(_path(), known)
        shutil.rmtree(_cache(source), ignore_errors=True)

    return post.Item(source, "box", pages, done, to=known[source].get("to"))


def _open(page):
    """How many pages it has. Raises if it is not what its name says."""
    if page.suffix == ".pdf":
        document = pypdfium2.PdfDocument(page)
        try:
            return len([document[i].close() for i in range(len(document))])
        finally:
            document.close()
    with Image.open(page, formats=("JPEG", "PNG")) as image:
        image.load()
    return 1
