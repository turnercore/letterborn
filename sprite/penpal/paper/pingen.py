"""Paper out: send a PDF as a letter through Pingen, and ask what became of it. The address is read off the PDF.

https://api.pingen.com/documentation
"""

import http.client
import json
import re
import urllib.error
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

import pypdfium2

from . import call

API = "https://api.pingen.com"
TOKENS = "https://identity.pingen.com/auth/access-tokens"
MAX_PAGES = 6  # a cover sheet (two pages), and the most `letters.max_pages` allows (four)

# The documentation does not list the statuses. These are the ones in Pingen's own app and in
# https://github.com/JensVosch/PingenApiNet; one missing here is reported as "unknown", by name.
# Pingen's "sent" and "delivered" both mean handed to the postal company, which never confirms more than that:
# https://help.pingen.com/en/submit-and-send-letters/letter-tracking
STATES = {
    "submitted": "validating valid fixing processing submitted accepted transferring inspection printing cancelling "
    "awaiting_credits",
    "delivered": "sent delivered",
    "rejected": "action_required invalid rejected unprintable undeliverable cancelled expired",
}


class NotSent(Exception):
    """Pingen certainly took no letter from this call. Any other error means unknown: ask `find`, never resend."""


class Status(NamedTuple):
    state: str  # submitted | delivered (given to the postal company) | rejected | unknown
    reason: str  # why it was rejected or is waiting, in Pingen's words; "" when there is nothing to say
    detail: str  # Pingen's own status
    price: str  # such as "1.33 EUR"; "" until Pingen has set one


class _Account:
    """One run's token and organisation."""

    def __init__(self, client_id, client_secret):
        form = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}
        token = json.loads(call(TOKENS, "POST", urlencode(form).encode()))["access_token"]
        self.auth = {"Authorization": f"Bearer {token}"}
        organisations = self.get(f"{API}/organisations")
        if len(organisations) != 1:
            raise ValueError(f"these Pingen credentials reach {len(organisations)} organisations, and need exactly one")
        self.letters = f"{API}/organisations/{organisations[0]['id']}/deliveries/letters"

    def get(self, url):
        return json.loads(call(url, headers=self.auth))["data"]

    def find(self, key):
        # The index behind the filter is a second or two late, which is why `send` also gives Pingen the key.
        name = _name(key)
        found = self.get(f"{self.letters}?{urlencode({'filter': json.dumps({'file_original_name': name})})}")
        if not isinstance(found, list):  # anything but a real "none" must not read as "not sent"
            raise ValueError("Pingen did not answer with a list of letters")
        return next((_id(x) for x in found if x["attributes"]["file_original_name"] == name), None)


def _name(key):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", key):  # Pingen takes an Idempotency-Key of up to 64 characters
        raise ValueError("a letter's key is 1 to 60 letters, digits, dashes and underscores")
    return f"{key}.pdf"


def _id(letter):
    if not isinstance(letter["id"], str) or not letter["id"]:
        raise ValueError("Pingen answered with a letter that has no id")
    return letter["id"]


def send(client_id, client_secret, pdf, key, auto_send=True, colour=False):
    """Print and post a PDF, and return the letter's id. This costs money, unless `auto_send` is off.

    `key` belongs to this letter forever. The same key never makes a second letter: Pingen replays the first answer for
    24 hours, and after that the letter is found by name (https://api.pingen.com/documentation, Idempotency).
    So the first try also settles the colour.
    """
    name = _name(key)
    try:
        account = _Account(client_id, client_secret)
    except (OSError, ValueError, LookupError) as e:
        raise NotSent(_why(e)) from e
    if sent := account.find(key):  # before the PDF is looked at, so that a letter already taken is never "not sent"
        return sent
    try:
        content = Path(pdf).read_bytes()
        with pypdfium2.PdfDocument(content) as document:
            pages = len(document)
        if not 1 <= pages <= MAX_PAGES:
            raise ValueError(f"the letter has {pages} pages, and must have 1 to {MAX_PAGES}")
        upload = account.get(f"{API}/file-upload")["attributes"]
        call(upload["url"], "PUT", content, {"Content-Type": "application/pdf"})
        attributes = {
            "file_original_name": name,
            "file_url": upload["url"],
            "file_url_signature": upload["url_signature"],
            "address_position": "left",
            "auto_send": auto_send,
            "delivery_product": "cheap",
            "print_mode": "duplex",
            "print_spectrum": "color" if colour else "grayscale",
        }
    except (OSError, ValueError, LookupError, pypdfium2.PdfiumError) as e:
        raise NotSent(_why(e)) from e
    body = json.dumps({"data": {"type": "letters", "attributes": attributes}}).encode()
    headers = {**account.auth, "Content-Type": "application/vnd.api+json", "Idempotency-Key": key}
    try:
        answer = call(account.letters, "POST", body, headers)
    except urllib.error.HTTPError as e:
        if 400 <= e.code < 500 and e.code not in (408, 409):  # a timeout, or the same key still in progress
            raise NotSent(_why(e)) from e
        raise
    return _id(json.loads(answer)["data"])


def find(client_id, client_secret, key):
    """The id of the letter sent with `key`, or None if there certainly is none. Raises when Pingen cannot say.

    Ask a few seconds or more after `send` failed. A letter the owner deleted at Pingen is gone here too, and once Pingen
    has forgotten the key, a day after the first try, sending again makes a new one.
    """
    return _Account(client_id, client_secret).find(key)


def check(client_id, client_secret):
    """Raises unless these credentials can read the account's letters."""
    account = _Account(client_id, client_secret)
    account.get(f"{account.letters}?page[limit]=1")


def status(client_id, client_secret, letter_id):
    """What became of a letter."""
    account = _Account(client_id, client_secret)
    try:
        letter = account.get(f"{account.letters}/{letter_id}")["attributes"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return Status("unknown", "Pingen has no letter with this id. It may have been deleted there.", "", "")
    now = letter["status"]
    state = next((s for s, names in STATES.items() if now in names.split()), "unknown")
    reason = ""
    if state in ("rejected", "unknown") or now in ("awaiting_credits", "cancelling"):
        try:
            [last] = account.get(f"{account.letters}/{letter_id}/events?sort=-emitted_at&page[limit]=1")
            event = last["attributes"]
            codes = [d for d in event["data"] or [] if re.fullmatch(r"[a-z_]+", d)]  # not the address, say
            reason = f"{event['name']}: {', '.join(codes)}".removesuffix(": ")
        except (OSError, ValueError, LookupError, TypeError):
            reason = now
    price = letter.get("price_value")
    return Status(state, reason, now, f"{price} {letter['price_currency']}" if price else "")


def _why(error):
    """What Pingen said, for the owner. Never the request, which holds the secret."""
    if not isinstance(error, urllib.error.HTTPError):
        return f"Pingen's answer had no {error}" if isinstance(error, LookupError) else str(error)
    try:
        said = "; ".join(e.get("code") or e["title"] for e in json.loads(error.read())["errors"])
    except (OSError, ValueError, LookupError, TypeError, AttributeError, http.client.HTTPException):
        said = error.reason
    return f"Pingen answered {error.code}: {said}"
