"""Long-term memory, in Pinecone through its connector. Without it, the pen pal rereads its own files."""

import hashlib
import json
import re
from urllib.parse import quote

from . import paper, store as disk

INDEX = "letterborn"  # made with Pinecone's own embedding of "text"; the connector cannot make an index
PASSAGE = 1000  # characters; about 250 tokens, where the embedding stops at 507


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
        return _reread(pal, query, limit)
    try:
        body = {"query": {"inputs": {"text": query[:500]}, "top_k": limit}, "fields": ["text", "name"]}
        hits = json.loads(_call(pal, "search", json.dumps(body).encode()))["result"]["hits"]
        return [f"{hit['fields']['name']}: {hit['fields']['text']}" for hit in hits] or _reread(pal, query, limit)
    except (OSError, ValueError, KeyError, TypeError):
        return _reread(pal, query, limit)


def _files(pal):
    return [*pal.dir.glob("letters/*.md"), *pal.dir.glob("diary/*.md")]


def _reread(pal, query, limit):
    wanted = set(re.findall(r"\w{4,}", query.casefold()))
    found = []
    for path in _files(pal):
        for passage in re.split(r"\n\s*\n", path.read_text("utf-8")):
            score = len(wanted & set(re.findall(r"\w{4,}", passage.casefold())))
            if score:
                found.append((score, f"{path.stem}: {passage.strip()[:600]}"))
    return [text for _, text in sorted(found, reverse=True)[:limit]]


def store(pal, kind, name, text):
    """Keep a letter, diary entry or gossip item. Their files have it, and whatever Pinecone lacks of those goes, so a day
    it was down, or the time before it was set up, is made good."""
    where = disk.setting("pinecone.connector")  # another connector may be another, empty account
    if not where:
        return
    sha = lambda text: hashlib.sha256(text.encode()).hexdigest()
    written = {path.stem: path.read_text("utf-8") for path in _files(pal)}
    heard = {f"gossip {sha(url + text)[:16]}": text for text, _, url in pal.gossip()}
    known = disk.read_json(pal.dir / "memory.json", {})
    for key, content in (written | heard).items():
        mark = sha(where + content)
        if known.get(key) != mark:
            _keep(pal, key, f"heard in town on {pal.today()}" if key in heard else key, content)
            known[key] = mark
            disk.write_json(pal.dir / "memory.json", known)


def _keep(pal, key, name, text):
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
