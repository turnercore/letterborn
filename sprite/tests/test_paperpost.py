"""Paper through the post, with made-up accounts."""

import json
import subprocess
import sys

import pytest

from penpal import agentmail, letters, paperpost, post, run, store
from test_paper import GATEWAY, NOW, Pingen, Scanbox, Service, make_pdf, refuse

SETTINGS = {
    "dropscan": {"connector": GATEWAY, "scanbox": "00007"},
    "pingen": {"client_id": "made-up-id", "client_secret": "made-up-secret"},
    "paper": {"enabled": True, "colour": True, "auto_send": True},
    "owner": {"postal_address": ["Sam", "Markt 1", "1234 AB Town"]},
}


class Accounts(Service):
    """Dropscan and Pingen at once."""

    def __init__(self, monkeypatch):
        self.box, self.pingen = Scanbox(monkeypatch), Pingen(monkeypatch)
        super().__init__(monkeypatch)

    def answer(self, request):
        service = self.box if request.full_url.startswith(GATEWAY) else self.pingen
        if request.full_url.endswith("/00000000-0000-0000-0000-000000000000/pdf"):
            raise refuse(403 if self.box.pdfs.get("narrow") else 404)
        return service.answer(request)


@pytest.fixture
def accounts(data, monkeypatch):
    store.change_settings(SETTINGS)
    return Accounts(monkeypatch)


@pytest.fixture
def begun(accounts):
    paperpost.begin()
    return accounts


def scan(folder):
    return make_pdf(folder / "scan.pdf", 1).read_bytes()


def unsorted():
    return [store.read_json(folder / "item.json")["source"] for folder in letters.unsorted()]


def test_old_post_is_never_fetched_and_new_post_is_once(accounts, data):
    old, unscanned = accounts.box.add(), accounts.box.add(scanned=None)
    with pytest.raises(ValueError, match="post begin"):
        letters.fetch()
    assert paperpost.begin()["seen"] == 2
    accounts.box.mailings[0]["scanned_at"] = NOW.isoformat()
    new = accounts.box.add()
    letters.fetch()
    assert unsorted() == [f"dropscan:{new}"]
    assert not list((data / "cache/dropscan").iterdir())
    downloads = [r for r in accounts.requests if r.full_url.endswith("/pdf")]
    letters.fetch()
    assert unsorted() == [f"dropscan:{new}"] and [r for r in accounts.requests if r.full_url.endswith("/pdf")] == downloads


def test_beginning_again_swallows_nothing(begun):
    first = paperpost.begin()
    new = begun.box.add()
    assert paperpost.begin() == first and first["seen"] == 0
    letters.fetch()
    assert unsorted() == [f"dropscan:{new}"]


def test_beginning_that_fails_has_not_begun(accounts):
    accounts.box.refusal = 500
    with pytest.raises(OSError):
        paperpost.begin()
    accounts.box.refusal = None
    accounts.box.add()
    assert paperpost.begin()["seen"] == 1


def test_a_letter_without_a_scan_is_mentioned_once_and_one_not_scanned_yet_is_not(begun):
    begun.box.add(scanned=None)
    begun.box.add(scanned=None, status="destroyed")
    good = begun.box.add()
    with pytest.raises(paperpost.Unscanned, match="destroyed without being scanned"):
        letters.fetch()
    assert unsorted() == [f"dropscan:{good}"]
    letters.fetch()


def test_email_that_fails_does_not_hold_up_paper(begun, monkeypatch):
    monkeypatch.setattr(agentmail, "ready", lambda: 1 / 0)
    new = begun.box.add()
    with pytest.raises(ZeroDivisionError):
        letters.fetch()
    assert unsorted() == [f"dropscan:{new}"]


def payload(folder, **more):
    make_pdf(folder / "letter.pdf", 3)
    return {"key": "margriet-0001-abcdefgh", "channel": "paper", "pdf": "letter.pdf", "colour": True} | more


def test_a_reply_is_posted_once(accounts, tmp_path):
    letter = payload(tmp_path)
    assert post.find(letter) is None
    assert post.send(letter, tmp_path) == post.find(letter) == post.send(letter, tmp_path) == "pingen:letter-0"
    attributes = accounts.pingen.body["data"]["attributes"]
    assert attributes["auto_send"] is True and attributes["print_spectrum"] == "color" and len(accounts.pingen.letters) == 1


def test_only_what_pingen_certainly_did_not_take_has_failed(accounts, tmp_path):
    accounts.pingen.fail["POST", "letters"] = (refuse(422), None)
    with pytest.raises(post.SendFailed):
        post.send(payload(tmp_path), tmp_path)
    accounts.pingen.fail["POST", "letters"] = (None, TimeoutError())
    with pytest.raises(TimeoutError):
        post.send(payload(tmp_path), tmp_path)
    assert post.find(payload(tmp_path)) == "pingen:letter-0"


def test_a_paper_letter_from_the_scanbox_is_answered_on_paper(begun, margriet, monkeypatch, tmp_path):
    begun.box.add(scan(tmp_path))
    monkeypatch.setattr(letters, "_whose", lambda *_: margriet)
    assert run.run(store.new_id())["pals"] == {"margriet": "ok"}
    entry = margriet.ledger()["letters"]["0001"]
    assert entry["kind"] == "paper" and entry["reply"]["provider_id"] == "pingen:letter-0"
    accounts_letter = next(iter(begun.pingen.letters.values()))["attributes"]
    assert not entry["reply"].get("delivery")

    def checked(status):
        accounts_letter["status"] = status
        letters.check_deliveries(margriet)
        return margriet.ledger()["letters"]["0001"]

    assert "no credit" in checked("awaiting_credits")["error"]
    assert "error" not in checked("processing")
    assert "did not post" in checked("unprintable")["error"]
    with monkeypatch.context() as patch:
        entry = margriet.ledger()["letters"]["0001"]
        margriet.save_letter("0002", entry | {"reply": entry["reply"] | {"provider_id": "pingen:other"}})
        real = post.delivery
        patch.setattr(post, "delivery", lambda channel, id: real(channel, id) if id == "pingen:other" else 1 / 0)
        with pytest.raises(ZeroDivisionError):
            letters.check_deliveries(margriet)
        assert "does not say" in margriet.ledger()["letters"]["0002"]["error"]
        margriet.save_letter("0002", entry | {"state": "answered"})
    margriet.save_letter("0001", entry | {"error": "the diary failed"})
    assert checked("processing")["error"] == "the diary failed"
    margriet.save_letter("0001", entry | {"error": entry["reply"]["delivery"]})
    handed = checked("sent")
    assert "error" not in handed and handed["reply"]["handed_at"]
    asked = len(begun.requests)
    checked("sent")
    assert len(begun.requests) == asked


def test_replies_in_files_have_no_delivery(accounts):
    assert post.delivery("paper", "outbox:margriet-0001") is None and not accounts.requests


def test_the_test_says_what_works(accounts):
    accounts.box.add()
    begun = paperpost.begin()["begun"]
    accounts.box.add(scanned=None)
    assert paperpost.test() == {
        "ok": True, "pingen": {"ok": True, "message": "Pingen works."}, "dropscan": {
            "ok": True, "message": "Dropscan works. There are 2 letters in the scanbox, 1 of them not scanned.", "begun": begun,
        },
    }
    assert {r.get_method() for r in accounts.requests if "identity" not in r.full_url} == {"GET"}
    assert not any(r.full_url.endswith(f"/{m['uuid']}/pdf") for m in accounts.box.mailings for r in accounts.requests)


@pytest.mark.parametrize("what, service, words", [
    ("list", "dropscan", "connector and its Dropscan token"), ("number", "dropscan", "no scanbox"),
    ("scans", "dropscan", "connector and its Dropscan token"), ("login", "pingen", "client secret"),
    ("down", "pingen", "Try again later"), ("away", "pingen", "did not work"),
])
def test_the_test_says_what_does_not(accounts, what, service, words):
    if what in ("list", "number"):
        accounts.box.refusal = {"list": 401, "number": 404}[what]
    elif what == "scans":
        accounts.box.pdfs["narrow"] = True
    else:
        error = {"login": refuse(400), "down": refuse(503), "away": OSError("made-up-secret")}[what]
        accounts.pingen.fail["POST", "access-tokens"] = (error, None)
    found = paperpost.test()
    other = "pingen" if service == "dropscan" else "dropscan"
    assert not found["ok"] and not found[service]["ok"] and found[other]["ok"]
    assert words in found[service]["message"] and "made-up-secret" not in json.dumps(found)


def test_the_test_before_anything_is_set_up(data):
    done = subprocess.run([sys.executable, "-m", "penpal", "paper", "test"], capture_output=True, text=True)
    found = json.loads(done.stdout)
    assert done.returncode == 0 and not found["ok"] and found["dropscan"]["begun"] is None
    assert "not set up" in found["pingen"]["message"] and "not set up" in found["dropscan"]["message"]
    done = subprocess.run([sys.executable, "-m", "penpal", "post", "begin"], capture_output=True, text=True)
    assert done.returncode == 1 and "not set up" in json.loads(done.stdout)["error"]
