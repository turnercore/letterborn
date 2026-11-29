"""Web search, through the Exa connector. Without it there is none."""

import json
from datetime import timedelta

from . import paper, privacy, store


def _search(query, results, **more):
    """[{"title", "url", "text"}]. The gateway adds the key: https://docs.exa.ai/reference/search"""
    base = store.setting("exa.connector")
    if not base:
        return []
    body = {"query": query[:300], "numResults": results, "contents": {"text": {"maxCharacters": 1500}}, **more}
    answer = json.loads(paper.call(
        f"{base.rstrip('/')}/search", "POST", json.dumps(body).encode(), {"Content-Type": "application/json"}, timeout=60,
    ))
    pages = [{key: found.get(key) for key in ("title", "url", "text")} for found in answer["results"]]
    return [
        page | {"title": " ".join(page["title"].split())} for page in pages
        if all(isinstance(value, str) and value for value in page.values()) and page["url"].startswith(("http://", "https://"))
    ]


def news(place):
    """Local news from the last 3 days: [{"title", "url", "text"}]. One English question finds the local language too."""
    since = (store.now() - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return _search(f"local news from {place['name']}, {place['country']}", 10, category="news", startPublishedDate=since)


def lookup(query, **more):
    """Pages about something: [{"title", "url", "text"}]. None when the search is down: the letter is answered all the same.
    Nor for a question that would take an address or a number out of a letter."""
    if privacy.plainly_sensitive(query):
        return []
    try:
        return _search(query, 3, **more)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
