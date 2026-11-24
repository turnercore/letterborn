"""Long-term memory, in Pinecone through its connector. Without it, the pen pal rereads its own files."""

import hashlib
import json
import re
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
        return _reread(_written(pal), query, limit)
    try:
        body = {"query": {"inputs": {"text": query[:500]}, "top_k": limit}, "fields": ["text", "name"]}
        hits = json.loads(_call(pal, "search", json.dumps(body).encode()))["result"]["hits"]
        found = [f"{hit['fields']['name']}: {hit['fields']['text']}" for hit in hits if isinstance(hit["fields"]["text"], str)]
    except (OSError, ValueError, KeyError, TypeError):
        return _reread(_written(pal), query, limit)
    return found + _reread(_missing(pal)[1] if found else _written(pal), query, limit)


def _written(pal):
    """Letters and diary entries: {name: text}. Not the owner's attachments, nor a reply they may yet stop."""
    ledger = pal.ledger()["letters"]
    letters = {}
    for path in pal.dir.glob("letters/*.md"):
        found = re.fullmatch(r"(\d+)-(in|out)", path.stem)
        entry = ledger.get(found[1], {}) if found else {}
        unfit = entry.get("state") != "sent" and entry.get("reply", {}).get("unfit")
        stopped = found and found[2] == "out" and (unfit or entry.get("state") == "discarded")
        if found and not stopped:
            letters[path.stem] = path.read_text("utf-8")
    return letters | {path.stem: path.read_text("utf-8") for path in pal.dir.glob("diary/????-??-??.md")}


def _missing(pal):
    """What Pinecone has, as marks, and what it lacks, as text."""
    where = disk.setting("pinecone.connector")  # another connector may be another, empty account
    known = disk.read_json(pal.dir / "memory.json", {})
    texts = _written(pal) | {f"gossip {_sha(url + text)[:16]}": text for text, _, url in pal.gossip()}
    return known, {key: text for key, text in texts.items() if known.get(key) != _sha(where + text)}


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _reread(texts, query, limit):
    wanted = set(re.findall(r"\w{4,}", query.casefold()))
    found = []
    for name, text in texts.items():
        for passage in re.split(r"\n\s*\n", text):
            score = len(wanted & set(re.findall(r"\w{4,}", passage.casefold())))
            if score:
                found.append((score, f"{name}: {passage.strip()[:600]}"))
    return [text for _, text in sorted(found, reverse=True)[:limit]]


def store(pal, kind, name, text):
    """Keep a letter, diary entry or gossip item. Their files have it, and whatever Pinecone lacks of those goes, so a day
    it was down, or the time before it was set up, is made good."""
    where = disk.setting("pinecone.connector")
    if not where:
        return
    known, missing = _missing(pal)
    for key, content in missing.items():
        _keep(pal, key, f"heard in town on {pal.today()}" if key.startswith("gossip ") else key, content)
        known[key] = _sha(where + content)
        disk.write_json(pal.dir / "memory.json", known)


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
