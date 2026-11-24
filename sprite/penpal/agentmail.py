"""Email, through the AgentMail connector: one inbox shared by all the pen pals. Polling only.

https://docs.agentmail.to/api-reference. The gateway adds the key, so nothing here holds one.
"""

import base64
import hashlib
import html
import json
import re
import shutil
import urllib.error
from email.utils import getaddresses
from pathlib import Path
from urllib.parse import quote, urlencode

from PIL import Image

from . import models, owner, paper, post, store

FETCHED = "letterborn"  # the label on mail we have our own copy of
OURS = "letterborn-"  # how our own attachments' names start, so a quoted one is not taken for a new letter
LOGO = 20_000  # bytes; a picture in the body smaller than this came with a signature
LIMIT = 6_000_000  # bytes a request may have


class Unreadable(Exception):
    """The owner wrote something we cannot take in. Says so in words for them."""


def ready():
    return bool(store.setting("agentmail.connector") and store.setting("agentmail.inbox"))


def _call(path, method="GET", body=None, headers={}):
    base = f"{store.setting('agentmail.connector').rstrip('/')}/v0/inboxes/{quote(store.setting('agentmail.inbox'), safe='')}"
    data = None if body is None else json.dumps(body).encode()
    answer = paper.call(base + path, method, data, {"Content-Type": "application/json"} | headers)
    return json.loads(answer) if answer else None


def _messages(**query):
    token = None
    while True:
        page = _call("/messages?" + urlencode({"limit": 100, **query, **({"page_token": token} if token else {})}))
        yield from page["messages"]
        token = page.get("next_page_token")
        if not token:
            return


# In


def _theirs(message, address):
    """Is this from the owner's confirmed address, and did AgentMail's checks say it is not forged?"""
    labels = set(message.get("labels") or [])
    senders = getaddresses([message.get("from") or ""])
    checks = message.get("authentication_results") or {}
    # DMARC passes when SPF or DKIM did, for the domain in From.
    # shortcut: an owner whose domain has no DMARC policy cannot write in. Upgrade: take aligned DKIM alone.
    domain = (checks.get("dmarc_domain") or "").lower()
    return (
        "sent" not in labels and not labels & {"spam", "unauthenticated", "blocked", "trash"}
        and len(senders) == 1 and senders[0][1].lower() == address
        and checks.get("dmarc") == "pass" and domain == address.rpartition("@")[2]
    )


def _automatic(message):
    """An answering machine, which would have them write to it for ever."""
    headers = {name.lower(): value.lower() for name, value in (message.get("headers") or {}).items()}
    return headers.get("auto-submitted", "no") != "no" or headers.get("precedence") in ("bulk", "auto_reply", "junk")


def fetch():
    """Mail the owner sent since the last time, oldest first. Everybody else's is left as it is.

    One that cannot be read does not hold up the rest.
    """
    address = owner.confirmed()
    if not address:
        return
    problem = None
    for message in _messages(**{"labels": "received", "from": address, "ascending": "true"}):
        if FETCHED in message["labels"] or not _theirs(message, address):
            continue
        try:
            item = _item(message["message_id"], address)
        except Exception as error:
            problem = error
            continue
        if item:
            yield item
    if problem:
        raise problem


def _path(message_id):
    return f"/messages/{quote(message_id, safe='')}"


def _item(message_id, address):
    path = _path(message_id)
    message = _call(path)
    if not _theirs(message, address) or _automatic(message):
        return None
    if any(_part_of_it(attachment) for attachment in message.get("attachments") or []):
        raise Unreadable(
            f"your email of {message['timestamp'][:10]} has a photo or a file in it, which cannot be fetched. It is "
            "left unread: put the photo in your pen pal's Box folder"
        )
    text = _words(message)
    if not text:
        raise Unreadable(f"your email of {message['timestamp'][:10]} has no words in it. It is left unread")
    folder = store.data() / "cache" / f"mail-{hashlib.sha256(message_id.encode()).hexdigest()[:16]}"
    file = folder / "letter.txt"
    store.write(file, text + "\n")

    def done():
        _call(path, "PATCH", {"add_labels": [FETCHED], "remove_labels": ["unread"]})
        shutil.rmtree(folder, ignore_errors=True)

    answers = dict.fromkeys(filter(None, [message.get("in_reply_to"), *reversed(message.get("references") or [])]))
    return post.Item(
        f"agentmail:{message_id}", "email", [file], done, message.get("subject"), tuple(f"agentmail:{id}" for id in answers),
    )


def _words(message):
    """What they wrote, without the letter they are answering."""
    text = message.get("extracted_text")
    if text is None:
        text = message.get("text")
    if not text and message.get("html"):
        bare = re.sub(r"(?is)<(style|script|head)\b.*?</\1>|<[^>]+>", " ", message.get("extracted_html") or message["html"])
        text = re.sub(r"[ \t]+", " ", html.unescape(bare))
    return (text or "").strip()


def _part_of_it(attachment):
    """Is this a photo or file they meant to send? The connector forwards what it is, never what is in it."""
    kind = (attachment.get("content_type") or "").partition(";")[0].strip().lower()
    names = (attachment.get("filename") or "", (attachment.get("content_id") or "").strip("<>"))
    if any(name.startswith(OURS) for name in names):
        return False
    if attachment.get("content_disposition") == "inline" and attachment["size"] < LOGO:
        return False
    return kind not in ("text/calendar", "application/pgp-signature", "application/pkcs7-signature")


# Out


def _attachment(name, kind, content, **more):
    return {
        "filename": OURS + name, "content_type": kind, "content_disposition": "attachment",
        "content": base64.b64encode(content).decode(), **more,
    }


def _note(address):
    code = owner.code(address)
    return f"Your code is {code}. Enter it where you set this up, so your pen pal knows this address is yours." if code else ""


def send_code():
    """The code by itself, for an address that changed after the first letter."""
    address = store.setting("owner.email")
    note = _note(address)
    if not address or not note:
        raise ValueError("there is no email address to confirm")
    _post("/messages/send", f"code-{store.new_id()}", {"to": [address], "subject": "Letterborn: your code", "text": note})
    return address


def _body(payload, folder, quality):
    words = (folder / payload["text"]).read_text("utf-8")
    note = _note(payload["to"])  # outside the letter, which is public
    pictures = []
    for i, name in enumerate(payload["pages"], 1):
        with Image.open(folder / name) as page:
            pictures.append(_attachment(
                f"page-{i}.jpg", "image/jpeg", models.jpeg(page, quality), content_disposition="inline", content_id=f"{OURS}{i}",
            ))
    shown = "".join(
        f'<p><img src="cid:{OURS}{i}" alt="Page {i} of the letter, handwritten. The same words are in the plain-text part." '
        'style="max-width:100%"></p>' for i in range(1, len(pictures) + 1)
    )
    letter = _attachment("letter.pdf", "application/pdf", (folder / payload["pdf"]).read_bytes())
    return {
        "to": [payload["to"]], "subject": payload["subject"], "labels": [payload["key"]],
        "text": f"{words}\n{note}\n" if note else words,
        "html": shown + (f"<p>{note}</p>" if note else ""), "attachments": [*pictures, letter],
    }


def send(payload, folder):
    if not payload["to"]:
        raise post.SendFailed("there is no email address to write to")
    if payload["in_reply_to"] and owner.confirmed() != payload["to"].lower():
        raise post.SendFailed("your email address is not confirmed: enter the code that was sent to it")
    for quality in (85, 60, 30):
        body = _body(payload, Path(folder), quality)
        if len(json.dumps(body)) <= LIMIT:
            break
    else:
        raise post.SendFailed("the letter is too big for an email")
    answered = (payload["in_reply_to"] or "").partition("agentmail:")[2]
    try:
        if answered:
            try:
                return _post(f"{_path(answered)}/reply", payload["key"], body)
            except urllib.error.HTTPError as error:
                if error.code != 404:  # the mail it answers is gone: then it starts a thread of its own
                    raise
        return _post("/messages/send", payload["key"], body)
    except urllib.error.HTTPError as error:
        # 409: this key was used with another body, so something was sent. 408 and 5xx say nothing either way.
        if 400 <= error.code < 500 and error.code not in (408, 409):
            raise post.SendFailed(f"AgentMail answered {error.code}") from error
        raise


def _post(path, key, body):
    sent = _call(path, "POST", body, {"Idempotency-Key": key})
    if not sent or not sent.get("message_id"):  # it may have gone
        raise OSError("AgentMail gave no message id")
    return f"agentmail:{sent['message_id']}"


def find(payload):
    """AgentMail forgets an idempotency key after a day; the label stays."""
    for message in _messages(labels=payload["key"], include_trash="true"):
        if "sent" in message["labels"]:
            return f"agentmail:{message['message_id']}"
    return None
