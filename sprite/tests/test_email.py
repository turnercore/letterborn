"""AgentMail with made-up answers: no keys, no network."""

import base64
import io
import json
import urllib.error
import urllib.parse

import pytest
from PIL import Image

from penpal import agentmail, hand, letters, owner, paper, pal as pals, post, store

GATEWAY = "https://api.sprites.dev/v1/gateway/agentmail/made-up"
INBOX = "letters@example.test"
OWNER = "Someone@home.test"
GOOD = {"spf": "pass", "dkim": "pass", "dmarc": "pass", "dmarc_domain": "home.test"}


def photo(size=(40, 40)):
    out = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(out, "JPEG")
    return out.getvalue()


class Inbox:
    """Stands where the network does."""

    def __init__(self, monkeypatch):
        self.messages, self.sent, self.keys, self.refusal = [], [], {}, None
        monkeypatch.setattr(paper, "_open", self.open)

    def add(self, text="Hello there", sender=f"Some One <{OWNER.lower()}>", checks=GOOD, files=(), labels=("received", "unread"), **more):
        id = f"<{len(self.messages)}/a+b@home.test>"
        attachments = []
        for n, (name, kind, content) in enumerate(files):
            attachments.append({
                "attachment_id": f"{id}-{n}", "filename": name, "content_type": kind, "size": len(content),
                "content_disposition": "attachment",
            })
        self.messages.append({
            "message_id": id, "labels": list(labels), "from": sender, "subject": "Hello", "timestamp": "2026-11-24T08:00:00Z", "text": f"{text}\n> quoted",
            "extracted_text": text, "attachments": attachments, "authentication_results": checks, **more,
        })
        return id

    def open(self, request, timeout):
        url = urllib.parse.urlsplit(request.full_url)
        assert request.full_url.startswith(f"{GATEWAY}/v0/inboxes/letters%40example.test/messages"), request.full_url
        assert not request.has_header("Authorization")
        if self.refusal:
            code, self.refusal = self.refusal, None
            raise urllib.error.HTTPError(request.full_url, code, "Refused", {}, io.BytesIO(b"{}"))
        path = [urllib.parse.unquote(part) for part in url.path.split("/messages", 1)[1].split("/")[1:]]
        answer = self.answer(request, path, dict(urllib.parse.parse_qsl(url.query)))
        if answer is None:
            raise urllib.error.HTTPError(request.full_url, 404, "Not found", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps(answer).encode())

    def answer(self, request, path, query):
        if not path:
            start = int(query.get("page_token", 0))
            found = [
                m for m in self.messages
                if query["labels"] in m["labels"] and query.get("from", "") in m["from"].lower()
            ]
            return {
                "messages": [{k: v for k, v in m.items() if k not in ("text", "extracted_text")} for m in found[start : start + 2]],
                "next_page_token": str(start + 2) if start + 2 < len(found) else None,
            }
        if request.get_method() == "POST":
            key, body = request.get_header("Idempotency-key"), json.loads(request.data)
            if path != ["send"] and not any(m["message_id"] == path[0] for m in self.messages):
                return None
            if key not in self.keys:
                self.keys[key] = f"<out-{len(self.sent)}@email.test>"
                self.sent.append((path, body))
                self.messages.append({"message_id": self.keys[key], "labels": ["sent", *body.get("labels", [])], "from": INBOX})
            return {"message_id": self.keys[key], "thread_id": "t"}
        message = next((m for m in self.messages if m["message_id"] == path[0]), None)
        if message and request.get_method() == "PATCH":
            change = json.loads(request.data)
            message["labels"] = [l for l in message["labels"] if l not in change["remove_labels"]] + change["add_labels"]
        return message


@pytest.fixture
def inbox(data, monkeypatch):
    store.change_settings({
        "owner": {"email": OWNER}, "agentmail": {"connector": GATEWAY, "inbox": INBOX},
    })
    owner.confirm(owner.code(OWNER))
    return Inbox(monkeypatch)


def pile():
    return [store.read_json(folder / "item.json") for folder in letters.unsorted()]


def test_a_letter_comes_in_once(inbox, data):
    id = inbox.add("Dear Margriet,\n\nHello.", in_reply_to="<b@x>", references=["<a@x>", "<b@x>"])
    letters.fetch()
    [item] = pile()
    assert item["source"] == f"agentmail:{id}" and item["kind"] == "email" and item["subject"] == "Hello"
    assert item["answers"] == ["agentmail:<b@x>", "agentmail:<a@x>"]
    [folder] = letters.unsorted()
    assert (folder / "1.txt").read_text() == "Dear Margriet,\n\nHello.\n"
    assert "letterborn" in inbox.messages[0]["labels"] and "unread" not in inbox.messages[0]["labels"]
    assert not list((data / "cache").glob("mail-*"))
    letters.fetch()
    inbox.messages[0]["labels"] = ["received", "unread"]  # the label did not stick
    letters.fetch()
    assert len(pile()) == 1


@pytest.mark.parametrize("why", [
    {"sender": "stranger@elsewhere.test"},
    {"sender": f"{OWNER} <stranger@elsewhere.test>"},
    {"sender": f"{OWNER}, stranger@elsewhere.test"},
    {"sender": f"x{OWNER}"},
    {"checks": None},
    {"checks": {}},
    {"checks": GOOD | {"dmarc": "fail"}},
    {"checks": {"spf": "pass", "dkim": "pass"}},
    {"checks": GOOD | {"dmarc_domain": "elsewhere.test"}},
    {"labels": ("received", "unauthenticated")},
    {"labels": ("received", "sent")},
    {"headers": {"Auto-Submitted": "auto-replied"}},
])
def test_nobody_else_is_let_in(inbox, why):
    inbox.add(**why)
    before = list(inbox.messages[0]["labels"])
    letters.fetch()
    assert pile() == [] and inbox.messages[0]["labels"] == before


def test_nobody_is_let_in_before_the_address_is_confirmed(inbox):
    inbox.add()
    store.change_settings({"owner": {"email": "new@home.test"}})
    inbox.add(sender="new@home.test")
    letters.fetch()
    assert owner.confirmed() is None and pile() == []
    code = owner.code("new@home.test")
    with pytest.raises(ValueError):
        owner.confirm(f"{(int(code) + 1) % 10**6:06}")
    assert owner.confirmed() is None
    owner.confirm(f" {code[:3]} {code[3:]}")
    assert owner.confirmed() == "new@home.test" and owner.code("new@home.test") is None
    letters.fetch()
    assert [item["source"] for item in pile()] == ["agentmail:<1/a+b@home.test>"]


@pytest.mark.parametrize("name, kind", [
    ("photo.jpg", "image/jpeg"), ("photo.heic", "image/heic"), ("scan.pdf", "application/octet-stream"),
])
def test_a_photo_is_left_unread_and_the_run_says_why(inbox, name, kind):
    inbox.add("Here it is.", files=[(name, kind, photo())])
    inbox.add("")
    for _ in range(3):
        inbox.add()
    with pytest.raises(agentmail.Unreadable, match="your email of 2026-11-24"):
        letters.fetch()
    assert len(pile()) == 3
    assert "unread" in inbox.messages[0]["labels"] and "unread" in inbox.messages[1]["labels"]


def test_what_came_along_does_not_count_as_a_photo(inbox):
    inbox.add(files=[
        ("letterborn-page-1.jpg", "image/jpeg", photo()), ("logo.png", "image/png", b"small"), ("invite.ics", "text/calendar", b"x"),
    ])
    inbox.messages[0]["attachments"][1]["content_disposition"] = "inline"
    letters.fetch()
    assert len(pile()) == 1


def letter(data, pages=1, **more):
    folder = data / "a-letter"
    folder.mkdir(exist_ok=True)
    for i in range(pages):
        (folder / f"{i}.png").write_bytes(photo())
    (folder / "a.pdf").write_bytes(b"%PDF-1.7 made up")
    (folder / "a.txt").write_text("24 November\n\nDear friend,\n")
    return {
        "key": "margriet-0001-abcdef01", "channel": "email", "to": OWNER, "subject": "Margriet: a letter from Leeuwarden",
        "in_reply_to": None, "text": "a.txt", "pdf": "a.pdf", "pages": [f"{i}.png" for i in range(pages)], **more,
    }, folder


def test_a_letter_goes_out_once(inbox, data):
    payload, folder = letter(data, pages=2)
    assert post.find(payload) is None
    id = post.send(payload, folder)
    assert post.send(payload, folder) == id == post.find(payload) == "agentmail:<out-0@email.test>"
    [(path, body)] = inbox.sent
    assert path == ["send"] and body["to"] == [OWNER] and body["subject"] == payload["subject"]
    assert body["text"] == "24 November\n\nDear friend,\n"
    assert [(a["content_disposition"], a.get("content_id"), a["filename"]) for a in body["attachments"]] == [
        ("inline", "letterborn-1", "letterborn-page-1.jpg"), ("inline", "letterborn-2", "letterborn-page-2.jpg"),
        ("attachment", None, "letterborn-letter.pdf"),
    ]
    assert body["html"].count("cid:letterborn-") == 2 and "code" not in body["html"]
    assert base64.b64decode(body["attachments"][2]["content"]) == (folder / "a.pdf").read_bytes()
    assert not list((data / "outbox").iterdir())


def test_a_full_letter_fits(inbox, data):
    payload, folder = letter(data)
    drawn = hand.render_letter("\n\n".join(["Particular, warm, and a little uneven. " * 12] * 6), folder, seed=1, style=1, bias=0.75, max_pages=4)
    pages = [path.name for path in drawn.pages]
    assert len(pages) >= 3
    post.send(payload | {"pages": pages, "pdf": drawn.pdf.name}, folder)
    sent = inbox.sent[0][1]
    assert len(json.dumps(sent)) < agentmail.LIMIT


def test_a_heavy_letter_is_squeezed_to_fit(inbox, data):
    payload, folder = letter(data, pages=4)
    for i in range(4):  # nothing a JPEG can do much with
        Image.effect_noise((2480, 3508), 90).convert("RGB").save(folder / f"{i}.png", compress_level=1)
    post.send(payload, folder)
    assert len(json.dumps(inbox.sent[0][1])) < agentmail.LIMIT
    (folder / "a.pdf").write_bytes(b"x" * 5_000_000)
    with pytest.raises(post.SendFailed):
        post.send(payload | {"key": "other"}, folder)


def test_a_reply_goes_in_the_thread(inbox, data):
    id = inbox.add()
    payload, folder = letter(data, in_reply_to=f"agentmail:{id}")
    post.send(payload, folder)
    [(path, body)] = inbox.sent
    assert path == [id, "reply"] and body["subject"] == payload["subject"]
    payload, folder = letter(data, in_reply_to="agentmail:<gone@x>", key="other")
    post.send(payload, folder)
    assert inbox.sent[1][0] == ["send"]
    payload, folder = letter(data, in_reply_to="inbox:note.txt:1", key="third")
    post.send(payload, folder)
    assert inbox.sent[2][0] == ["send"]


def test_the_code_is_in_the_mail_and_not_the_letter(inbox, data):
    store.change_settings({"owner": {"email": "new@home.test"}})
    payload, folder = letter(data, to="new@home.test")
    post.send(payload, folder)
    body = inbox.sent[0][1]
    code = owner.code("new@home.test")
    assert code in body["text"] and code in body["html"] and code not in (folder / "a.txt").read_text()
    payload, folder = letter(data, to=OWNER, key="other")  # the address changed while this one was going out
    post.send(payload, folder)
    assert "Your code" not in inbox.sent[1][1]["text"]


def test_a_reply_waits_for_a_confirmed_address(inbox, data):
    store.change_settings({"owner": {"email": "typo@home.test"}})
    payload, folder = letter(data, to="typo@home.test", in_reply_to="dropscan:1")
    with pytest.raises(post.SendFailed, match="not confirmed"):
        post.send(payload, folder)
    assert inbox.sent == []
    assert agentmail.send_code() == "typo@home.test"
    [(path, body)] = inbox.sent
    owner.confirm(body["text"].partition("code is ")[2][:6])
    post.send(payload, folder)
    with pytest.raises(ValueError):
        agentmail.send_code()


def test_a_reply_without_an_id_is_not_a_no(inbox, data):
    payload, folder = letter(data)
    inbox.keys[payload["key"]] = None
    with pytest.raises(OSError):
        post.send(payload, folder)


@pytest.mark.parametrize("code, failed", [(400, True), (403, True), (413, True), (429, True), (408, False), (409, False), (500, False), (502, False)])
def test_only_a_clear_no_counts_as_not_sent(inbox, data, code, failed):
    payload, folder = letter(data)
    inbox.refusal = code
    with pytest.raises(Exception) as caught:
        post.send(payload, folder)
    assert isinstance(caught.value, post.SendFailed) == failed


def test_nobody_to_write_to(inbox, data):
    payload, folder = letter(data, to=None)
    with pytest.raises(post.SendFailed):
        post.send(payload, folder)


def test_without_the_connector_files_stand_in(inbox, data):
    store.change_settings({"agentmail": {"connector": None}})
    payload, folder = letter(data)
    assert post.send(payload, folder) == "outbox:margriet-0001-abcdef01" and inbox.sent == []
    inbox.add()
    letters.fetch()
    assert pile() == []


def test_a_reply_by_email_finds_its_pen_pal(inbox, margriet):
    entry = margriet.ledger()["letters"]["0000"]
    letters.send(margriet, "0000", entry)
    sent = margriet.ledger()["letters"]["0000"]["reply"]["provider_id"]
    inbox.add("Dear friend, hello", in_reply_to=sent.removeprefix("agentmail:"))
    letters.fetch()
    [folder] = letters.unsorted()
    letters.route(folder, pals.pals())
    assert letters.unsorted() == [] and "0001" in margriet.ledger()["letters"]
