"""Long-term memory: in Pinecone through its connector, or without it in a full-text index in SQLite on the Sprite.

Their files have everything but the gossip that is over. Both are made from them, and what either lacks is made good."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from urllib.parse import quote

from . import paper, store as disk

INDEX = "letterborn"  # made with Pinecone's own embedding of "text"; the connector cannot make an index
PASSAGE = 500  # characters; the embedding stops at 507 tokens, and Chinese can take almost one a character


def _call(pal, path, body, kind="application/json"):
    """Each pen pal has a namespace of their own: https://docs.pinecone.io/reference/api/latest/data-plane/upsert_records"""
    base = disk.setting("pinecone.connector").rstrip("/")
    return paper.call(
        f"{base}/indexes/{INDEX}/records/namespaces/{quote(pal.setup['id'], safe='')}/{path}", "POST", body,
        {"Content-Type": kind, "X-Pinecone-API-Version": "2025-10"}, timeout=60,
    )


def search(pal, query, limit=4):
    """Passages from old letters and diary entries about the query, best first."""
    if not disk.setting("pinecone.connector"):
        return _local(pal, query, limit)
    try:
        body = {"query": {"inputs": {"text": query[:500]}, "top_k": limit}, "fields": ["text", "name"]}
        hits = json.loads(_call(pal, "search", json.dumps(body).encode()))["result"]["hits"]
        found = [f"{hit['fields']['name']}: {hit['fields']['text']}" for hit in hits if isinstance(hit["fields"]["text"], str)]
    except (OSError, ValueError, KeyError, TypeError):
        return _local(pal, query, limit)
    return found + _local(pal, query, limit, _missing(pal)[1] if found else None)


def _written(pal):
    """Letters and diary entries: {name: text}. Not the owner's attachments, nor a reply that is not sent: they may yet stop it."""
    ledger = pal.ledger()["letters"]
    letters = {}
    for path in pal.dir.glob("letters/*.md"):
        found = re.fullmatch(r"(\d+)-(in|out)", path.stem)
        entry = ledger.get(found[1], {}) if found else {}
        if found and (found[2] == "in" or entry.get("state", "sent") == "sent"):
            letters[path.stem] = path.read_text("utf-8")
    return letters | {path.stem: path.read_text("utf-8") for path in pal.dir.glob("diary/????-??-??.md")}


def _everything(pal):
    return _written(pal) | {f"gossip {_sha(url + text)[:16]}": text for text, _, url in pal.gossip()}


def _missing(pal):
    """What Pinecone has, as marks, and what it lacks, as text."""
    where = disk.setting("pinecone.connector")  # another connector may be another, empty account
    known = disk.read_json(pal.dir / "memory.json", {})
    return known, {key: text for key, text in _everything(pal).items() if known.get(key) != _sha(where + text)}


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _sqlite(pal, words=""):
    """What is found, best first, as (key, name, text), once what is there is up to date. It is everyone's. Nearly all of it can
    be made again from the files, so a broken one is thrown away."""
    path = disk.data() / "memory.db"
    for last in (False, True):
        try:
            with closing(sqlite3.connect(path, timeout=30)) as db:
                _index(db, pal)
                return words and db.execute(
                    "SELECT key, name, text FROM passages WHERE passages MATCH ? AND pal = ? ORDER BY rank", (words, pal.setup["id"]),
                ).fetchall()
        except sqlite3.DatabaseError as error:
            if last or type(error) is not sqlite3.DatabaseError:  # busy, or a disk that is full
                raise
            for end in ("", "-journal"):  # an old journal would be played back into the new one
                path.with_name(path.name + end).unlink(missing_ok=True)


def _index(db, pal):
    """Put in what is new or changed, and take out a letter that may not be remembered any more. Gossip stays, as talk does."""
    who, texts = pal.setup["id"], _everything(pal)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS known (pal, key, mark, PRIMARY KEY (pal, key))")
        db.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5 "
            "(pal UNINDEXED, key UNINDEXED, name UNINDEXED, text, tokenize = 'porter unicode61')"
        )
        known = dict(db.execute("SELECT key, mark FROM known WHERE pal = ?", (who,)))
        gone = {key for key in known if key not in texts and not key.startswith("gossip ")}
        changed = {key: text for key, text in texts.items() if known.get(key) != _sha(text)}
        for key in gone | set(changed):
            for table in ("passages", "known"):
                db.execute(f"DELETE FROM {table} WHERE pal = ? AND key = ?", (who, key))
        for key, text in changed.items():
            db.executemany("INSERT INTO passages VALUES (?, ?, ?, ?)", [(who, key, _name(pal, key), part) for part in _passages(text)])
            db.execute("INSERT INTO known VALUES (?, ?, ?)", (who, key, _sha(text)))


def _local(pal, query, limit, only=None):
    """The same from SQLite, of the keys in `only` if it is given. A letter is better written with a poor memory than not at all."""
    # shortcut: words of four letters and up, so nothing is found in a language written without spaces. Pinecone does find it.
    words = " OR ".join(f'"{word}"' for word in sorted(set(re.findall(r"\w{4,}", query.casefold()))))
    if not words or only is not None and not only:
        return []
    try:
        found = _sqlite(pal, words)
    except sqlite3.Error:
        return []
    return [f"{name}: {text}" for key, name, text in found if only is None or key in only][:limit]


def store(pal, kind, name, text):
    """Keep a letter, diary entry or gossip item. Their files have it, and whatever Pinecone lacks of those goes, so a day
    it was down, or the time before it was set up, is made good."""
    where = disk.setting("pinecone.connector")
    if not where:
        _sqlite(pal)
        return
    known, missing = _missing(pal)
    for key, content in missing.items():
        _keep(pal, key, _name(pal, key), content)
        known[key] = _sha(where + content)
        disk.write_json(pal.dir / "memory.json", known)


def _name(pal, key):
    return f"heard in town on {pal.today()}" if key.startswith("gossip ") else key


def _keep(pal, key, name, text):
    # shortcut: a text that gets shorter leaves its last passages behind. Diaries only grow; delete first if letters ever change.
    records = [{"_id": f"{key}#{i}", "name": name, "text": part} for i, part in enumerate(_passages(text))]
    for i in range(0, len(records), 96):  # the most it takes at once
        _call(pal, "upsert", "\n".join(map(json.dumps, records[i : i + 96])).encode(), "application/x-ndjson")


def _passages(text):
    """Paragraphs, put together up to PASSAGE characters."""
    parts = []
    for paragraph in re.split(r"\n\s*\n", re.sub(r"<!--.*?-->", "", text)):
        paragraph = paragraph.strip()
        for start in range(0, len(paragraph), PASSAGE):
            piece = paragraph[start : start + PASSAGE]
            if parts and len(parts[-1]) + len(piece) + 2 <= PASSAGE:
                parts[-1] += f"\n\n{piece}"
            else:
                parts.append(piece)
    return parts
