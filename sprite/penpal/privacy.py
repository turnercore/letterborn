"""What may be published. Anything not positively cleared stays private."""

import re

from . import judge, store

PATTERNS = (
    r"\+\d[\d ()/.-]{6,}\d",  # phone numbers, international, national, and grouped
    r"\b0\d[\d ()/.-]{5,}\d\b",
    r"\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b",
    r"\b\d{7,}\b",  # account numbers
    r"\b(?:\d{4}[ -]){3}\d{1,4}\b",
    r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,}",  # IBAN
    r"[^\s@]+@[^\s@]+\.[a-z]{2,}",
)
QUESTION = (
    "Does this text contain something sensitive: a secret someone asked to keep, a password, an account number, "
    "a street or postal address, an email address or a phone number? "
    "Names of people, towns, shops and streets without a house number, and feelings, are not sensitive."
)
ACCUSED = (
    "Does this text name a private person or a firm as accused or suspected of anything, or hint at it: a crime, a fraud, "
    "a swindle, an arrest, a charge, a lawsuit, or being blamed for harm? Nobody named, politicians and public bodies in "
    "their office, and the everyday faults of the writer's own friends and neighbours do not count."
)


def plainly_sensitive(text):
    """Checks that need no judgement."""
    if any(re.search(pattern, text) for pattern in PATTERNS):
        return True
    found = store.settings()
    lines = [line for line in found.get("owner", {}).get("postal_address", []) if re.search(r"\d", line)]
    squash = lambda s: re.sub(r"\W+", "", s).casefold()
    private = filter(None, map(squash, [*lines, *found.get("pingen", {}).values()]))
    return any(len(value) > 4 and value in squash(text) for value in private)


def publishable(text):
    """True only if the text was checked and is clean. A judge that fails raises, and that must block publishing."""
    return not plainly_sensitive(text) and all(judge.decide(asked, text) == "no" for asked in (QUESTION, ACCUSED))
