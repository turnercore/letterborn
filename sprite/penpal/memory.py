"""Long-term memory. This is the seam Pinecone goes behind. Until then, the pen pal rereads its own files."""

import re


def search(pal, query, limit=4):
    """Passages from old letters and diary entries that share words with the query, best first."""
    wanted = set(re.findall(r"\w{4,}", query.casefold()))
    found = []
    for path in [*pal.dir.glob("letters/*.md"), *pal.dir.glob("diary/*.md")]:
        for passage in re.split(r"\n\s*\n", path.read_text("utf-8")):
            score = len(wanted & set(re.findall(r"\w{4,}", passage.casefold())))
            if score:
                found.append((score, f"{path.stem}: {passage.strip()[:600]}"))
    return [text for _, text in sorted(found, reverse=True)[:limit]]


def store(pal, kind, name, text):
    """Keep a letter, diary entry or gossip item. The files already have it."""
