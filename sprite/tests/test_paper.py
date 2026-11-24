"""Dropscan and Pingen with made-up answers: no keys, no network."""

import http.client
import io
import json
import urllib.error
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from reportlab.pdfgen.canvas import Canvas

from penpal import paper
from penpal.paper import dropscan, pingen

NOW = datetime.now(timezone.utc)
GATEWAY = "https://api.sprites.dev/v1/gateway/custom_api/made-up"


def refuse(code, body=b"{}"):
    return urllib.error.HTTPError("https://example.test", code, "Refused", {}, io.BytesIO(body))


class Service:
    """Stands where the network does. `answer(request)` returns bytes or something JSON, or raises."""

    def __init__(self, monkeypatch):
        self.requests = []
        monkeypatch.setattr(paper, "_open", self.open)

    def open(self, request, timeout):
        self.requests.append(request)
        answer = self.answer(request)
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


class Scanbox(Service):
    def __init__(self, monkeypatch):
        super().__init__(monkeypatch)
        self.mailings, self.pdfs, self.refusal = [], {}, None

    def add(self, pdf=b"%PDF-1.7 made up %%EOF", scanned=NOW, **fields):
        id = str(uuid.uuid4())
        status = "scanned" if scanned else "received"
        mailing = {"uuid": id, "status": status, "scanned_at": scanned and scanned.isoformat(), "scanbox_id": 7}
        self.mailings.insert(0, mailing | fields)
        self.pdfs[id] = pdf
        return id

    def answer(self, request):
        if self.refusal:
            raise refuse(self.refusal)
        assert request.get_method() == "GET"
        url = urllib.parse.urlsplit(request.full_url)
        if url.path.endswith("/mailings"):
            after = urllib.parse.parse_qs(url.query).get("older_than")
            start = [m["uuid"] for m in self.mailings].index(after[0]) + 1 if after else 0
            return self.mailings[start : start + 100]
        pdf = self.pdfs[url.path.split("/")[-2]]
        if isinstance(pdf, int):
            raise refuse(pdf)
        if isinstance(pdf, Exception):
            raise pdf
        return pdf


@pytest.fixture
def box(monkeypatch):
    return Scanbox(monkeypatch)


def test_a_mailing_is_handled_once(box, tmp_path):
    first = box.add()
    [mailing] = dropscan.fetch(GATEWAY, tmp_path, set())
    assert mailing == (first, "ready", tmp_path / f"{first}.pdf", "")
    assert mailing.pdf.read_bytes() == b"%PDF-1.7 made up %%EOF"
    asked = len(box.requests)
    assert dropscan.fetch(GATEWAY, tmp_path, {first}) == []
    assert len(box.requests) == asked + 1  # the list, and no second download
    second = box.add()
    assert [m.id for m in dropscan.fetch(GATEWAY, tmp_path, {first})] == [second]


def test_a_scan_that_is_not_ready_is_looked_at_again(box, tmp_path):
    id = box.add(scanned=None, status="scan_requested")
    [mailing] = dropscan.fetch(GATEWAY, tmp_path, set())
    assert (mailing.status, mailing.pdf) == ("not-scanned", None)
    assert len(box.requests) == 1
    box.mailings[0].update(status="scanned", scanned_at=NOW.isoformat())
    box.pdfs[id] = 404  # scanned a moment ago, PDF still being made
    assert dropscan.fetch(GATEWAY, tmp_path, set())[0].status == "not-scanned"
    box.pdfs[id] = b"%PDF-1.7 %%EOF"
    assert dropscan.fetch(GATEWAY, tmp_path, set())[0].status == "ready"


def test_a_scan_outlives_its_letter(box, tmp_path):
    box.add(status="destroyed")
    box.add(status="forward_requested")
    assert [m.status for m in dropscan.fetch(GATEWAY, tmp_path, set())] == ["ready", "ready"]


def test_no_scan_will_come(box, tmp_path):
    box.add(scanned=None, status="destroyed")
    box.add(scans_destroyed_at=NOW.isoformat())
    box.add(scanned=NOW - timedelta(days=2), pdf=404)  # a package, say
    assert [m.status for m in dropscan.fetch(GATEWAY, tmp_path, set())] == ["no-scan", "no-scan", "failed"]


def test_one_bad_download_does_not_hold_up_the_rest(box, tmp_path):
    for pdf in (500, TimeoutError("timed out"), b"<html>", b"%PDF-1.7 half of"):
        box.add(pdf=pdf)
    box.add()
    assert [m.status for m in dropscan.fetch(GATEWAY, tmp_path, set())] == ["failed"] * 4 + ["ready"]
    assert len(list(tmp_path.iterdir())) == 1


def test_a_full_scanbox_is_read_to_the_end(box, tmp_path):
    oldest = box.add(scanned=None)
    for _ in range(200):
        box.add(scanned=None)
    found = dropscan.fetch(GATEWAY, tmp_path, set(), scanbox="7")
    assert len(found) == 201 and found[0].id == oldest
    assert len(box.requests) == 3 and "scanbox_id=7" in box.requests[2].full_url


def test_a_connector_that_drops_the_query_is_noticed(box, monkeypatch):
    for _ in range(100):
        box.add()
    monkeypatch.setattr(box, "answer", lambda request: box.mailings)
    with pytest.raises(ValueError, match="twice"):
        dropscan.list_mailings(GATEWAY)


def test_mail_from_another_scanbox_is_not_downloaded(box, tmp_path):
    box.add()
    with pytest.raises(ValueError, match="another scanbox"):
        dropscan.fetch(GATEWAY, tmp_path, set(), scanbox="8")
    assert len(box.requests) == 1


def test_a_sealed_enclosure_is_mentioned_and_the_letter_still_comes(box, tmp_path):
    box.add(fully_scanned=False)
    [mailing] = dropscan.fetch(GATEWAY, tmp_path, set())
    assert mailing.status == "ready" and "not scanned yet" in mailing.detail


def test_an_id_that_would_escape_the_folder_is_refused(box, tmp_path):
    box.add()
    box.mailings[0]["uuid"] = "../../etc/passwd"
    with pytest.raises(ValueError):
        dropscan.fetch(GATEWAY, tmp_path, set())


def test_the_connector_carries_the_token_and_so_do_we_without_one(box, tmp_path):
    box.add()
    dropscan.fetch(GATEWAY, tmp_path, set())
    assert all(r.full_url.startswith(f"{GATEWAY}/mailings") and not r.has_header("Authorization") for r in box.requests)
    box.requests.clear()
    dropscan.fetch(dropscan.API, tmp_path, set(), token="made-up")
    assert all(r.full_url.startswith("https://api.dropscan.de/v1/mailings") for r in box.requests)
    assert all(r.get_header("Authorization") == "Bearer made-up" for r in box.requests)


def test_a_connector_that_refuses_is_an_error_and_not_an_empty_scanbox(box, tmp_path):
    box.add()
    box.refusal = 403
    with pytest.raises(urllib.error.HTTPError):
        dropscan.fetch(GATEWAY, tmp_path, set())


class Pingen(Service):
    """Holds letters by idempotency key, and charges for each one it makes."""

    def __init__(self, monkeypatch):
        super().__init__(monkeypatch)
        self.letters, self.events, self.fail, self.organisations = {}, [], {}, [{"id": "org"}]
        self.nonsense = {}  # what the letters endpoint says instead

    def answer(self, request):
        path, method = urllib.parse.urlsplit(request.full_url).path, request.get_method()
        before, after = self.fail.get((method, path.split("/")[-1]), (None, None))
        if before:
            raise before
        result = self.act(request, path, method)
        if after:
            raise after
        return self.nonsense.get(method, result) if path.endswith("/letters") else result

    def act(self, request, path, method):
        if path == "/auth/access-tokens":
            return {"access_token": "made-up"}
        if method == "PUT":
            assert not request.has_header("Authorization")  # it is a pre-signed storage address
            return b""
        assert request.get_header("Authorization") == "Bearer made-up"
        if path == "/organisations":
            return {"data": self.organisations}
        if path == "/file-upload":
            return {"data": {"attributes": {"url": "https://files.example.test/up", "url_signature": "signed"}}}
        if method == "POST":
            self.body = json.loads(request.data)
            attributes = {"status": "validating", "price_value": None, "price_currency": None}
            attributes["file_original_name"] = self.body["data"]["attributes"]["file_original_name"]
            letter = {"id": f"letter-{len(self.letters)}", "attributes": attributes}
            return {"data": self.letters.setdefault(request.get_header("Idempotency-key"), letter)}
        if path.endswith("/letters"):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
            if "filter" not in query:
                return {"data": list(self.letters.values())[:1]}
            wanted = json.loads(query["filter"][0])
            start = wanted["file_original_name"][:6]  # a looser match than Pingen's
            names = [(x["attributes"]["file_original_name"], x) for x in self.letters.values()]
            return {"data": [x for name, x in names if name.startswith(start)]}
        if path.endswith("/events"):
            assert "sort=-emitted_at&page[limit]=1" in request.full_url
            return {"data": [{"attributes": e} for e in self.events[:1]]}
        for letter in self.letters.values():
            if path.endswith(f"/letters/{letter['id']}"):
                return {"data": letter}
        raise refuse(404)

    def creates(self):
        return [r for r in self.requests if r.get_method() == "POST" and r.full_url.endswith("/letters")]


@pytest.fixture
def post(monkeypatch):
    return Pingen(monkeypatch)


def make_pdf(path, pages):
    canvas = Canvas(str(path))
    for _ in range(pages):
        canvas.showPage()
    canvas.save()
    return path


@pytest.fixture
def pdf(tmp_path):
    return make_pdf(tmp_path / "letter.pdf", 6)


ME = ("id", "secret")


def test_send(post, pdf):
    assert pingen.send(*ME, pdf, "letter-key-1") == "letter-0"
    attributes = post.body["data"]["attributes"]
    assert attributes["auto_send"] is True and attributes["delivery_product"] == "cheap"
    assert attributes["address_position"] == "left" and attributes["print_spectrum"] == "grayscale"
    assert attributes["print_mode"] == "duplex"
    pingen.send(*ME, pdf, "letter-key-colour", colour=True)
    assert post.body["data"]["attributes"]["print_spectrum"] == "color"
    assert pingen.send(*ME, pdf, "letter-key-colour") == "letter-1" and len(post.creates()) == 2
    assert post.creates()[0].get_header("Idempotency-key") == "letter-key-1"
    assert pingen.find(*ME, "letter-key-1") == "letter-0"
    pingen.send(*ME, pdf, "letter-key-2", auto_send=False)
    assert post.body["data"]["attributes"]["auto_send"] is False


@pytest.mark.parametrize("broke", [TimeoutError("timed out"), refuse(500), refuse(409), refuse(408)])
def test_an_unknown_send_is_settled_by_asking_and_not_by_sending_again(post, pdf, broke):
    post.fail["POST", "letters"] = None, broke  # it was taken, and the answer was lost
    with pytest.raises(OSError) as e:
        pingen.send(*ME, pdf, "letter-key")
    assert not isinstance(e.value, pingen.NotSent)
    post.fail.clear()
    assert pingen.find(*ME, "letter-key") == "letter-0"
    assert pingen.send(*ME, pdf, "letter-key") == "letter-0"  # even a caller that forgets to ask
    assert len(post.creates()) == 1 and len(post.letters) == 1


def test_an_unknown_send_that_never_arrived(post, pdf):
    post.fail["POST", "letters"] = TimeoutError("timed out"), None
    with pytest.raises(TimeoutError):
        pingen.send(*ME, pdf, "letter-key")
    assert pingen.find(*ME, "letter-key") is None


def test_asking_can_fail_too(post, pdf):
    post.fail["GET", "letters"] = refuse(503), None
    with pytest.raises(urllib.error.HTTPError):
        pingen.find(*ME, "letter-key")
    with pytest.raises(urllib.error.HTTPError):
        pingen.send(*ME, pdf, "letter-key")
    assert not post.creates()


def test_another_letter_with_a_longer_name_is_not_this_one(post, pdf):
    pingen.send(*ME, pdf, "letter-key-10")
    assert pingen.find(*ME, "letter-key-1") is None


@pytest.mark.parametrize(
    "where, what",
    [
        (("POST", "access-tokens"), refuse(401)),
        (("POST", "access-tokens"), TimeoutError("timed out")),
        (("GET", "file-upload"), refuse(500)),
        (("PUT", "up"), refuse(403)),
        (("POST", "letters"), refuse(422, b'{"errors": [{"title": "Invalid", "detail": "signature check failed"}]}')),
        (("POST", "letters"), refuse(429)),
    ],
)
def test_certainly_not_sent(post, pdf, where, what):
    post.fail[where] = what, None
    with pytest.raises(pingen.NotSent) as e:
        pingen.send(*ME, pdf, "letter-key")
    assert "secret" not in str(e.value) and str(e.value)
    assert not post.letters


def test_what_is_refused_before_anything_is_created(post, pdf, tmp_path):
    with pytest.raises(pingen.NotSent):
        pingen.send(*ME, tmp_path / "missing.pdf", "letter-key")
    with pytest.raises(pingen.NotSent, match="7 pages"):
        pingen.send(*ME, make_pdf(tmp_path / "long.pdf", 7), "letter-key")
    (tmp_path / "broken.pdf").write_bytes(b"%PDF- half of")
    with pytest.raises(pingen.NotSent):
        pingen.send(*ME, tmp_path / "broken.pdf", "letter-key")
    with pytest.raises(ValueError):
        pingen.send(*ME, pdf, "a/b")
    assert not post.creates()
    post.organisations = [{"id": "a"}, {"id": "b"}]  # the letter would be looked for in the wrong one
    with pytest.raises(pingen.NotSent, match="2 organisations"):
        pingen.send(*ME, pdf, "letter-key")
    assert not post.creates()


def test_a_refusal_whose_reason_breaks_off_is_still_a_refusal(post, pdf, monkeypatch):
    error = refuse(422)
    monkeypatch.setattr(error, "read", lambda: (_ for _ in ()).throw(http.client.IncompleteRead(b"")))
    post.fail["POST", "letters"] = error, None
    with pytest.raises(pingen.NotSent, match="422"):
        pingen.send(*ME, pdf, "letter-key")


def test_a_letter_already_taken_is_found_whatever_became_of_its_pdf(post, pdf, tmp_path):
    id = pingen.send(*ME, pdf, "letter-key")
    assert pingen.send(*ME, make_pdf(tmp_path / "long.pdf", 7), "letter-key") == id
    assert pingen.send(*ME, tmp_path / "missing.pdf", "letter-key") == id


def test_a_rejected_letter_is_reported_and_nothing_else_happens(post, pdf):
    id = pingen.send(*ME, pdf, "letter-key")
    post.letters["letter-key"]["attributes"]["status"] = "action_required"
    post.events = [{"name": "Content failed inspection", "data": ["address_zip_missing", "1 Made Up Street"]}]
    post.requests.clear()
    found = pingen.status(*ME, id)
    assert found == ("rejected", "Content failed inspection: address_zip_missing", "action_required", "")
    assert [r.get_method() for r in post.requests] == ["POST", "GET", "GET", "GET"]  # the POST is the token
    assert pingen.send(*ME, pdf, "letter-key") == id and not post.creates()


def test_a_rejection_is_reported_even_when_the_reason_cannot_be_read(post, pdf):
    id = pingen.send(*ME, pdf, "letter-key")
    post.letters["letter-key"]["attributes"]["status"] = "unprintable"
    post.fail["GET", "events"] = refuse(503), None
    assert pingen.status(*ME, id)[:2] == ("rejected", "unprintable")


@pytest.mark.parametrize("answer", [{}, {"data": {}}, {"data": None}, {"data": [{"id": None, "attributes": {}}]}])
def test_an_answer_that_makes_no_sense_is_never_a_no(post, answer):
    post.nonsense["GET"] = answer
    with pytest.raises((ValueError, LookupError)):
        pingen.find(*ME, "letter-key")


@pytest.mark.parametrize("answer", [{}, {"data": {}}, {"data": {"id": None}}])
def test_a_create_that_answers_nonsense_is_unknown(post, pdf, answer):
    post.nonsense["POST"] = answer
    with pytest.raises((ValueError, LookupError)):
        pingen.send(*ME, pdf, "letter-key")
    post.nonsense.clear()
    assert pingen.find(*ME, "letter-key") == "letter-0"


@pytest.mark.parametrize(
    "theirs, ours",
    [
        ("valid", "submitted"),
        ("printing", "submitted"),
        ("sent", "delivered"),
        ("undeliverable", "rejected"),
        ("new", "unknown"),
    ],
)
def test_states(post, pdf, theirs, ours):
    id = pingen.send(*ME, pdf, "letter-key")
    post.letters["letter-key"]["attributes"].update(status=theirs, price_value=1.33, price_currency="EUR")
    found = pingen.status(*ME, id)
    assert (found.state, found.detail, found.price) == (ours, theirs, "1.33 EUR")


def test_a_letter_waiting_for_credit_says_so(post, pdf):
    id = pingen.send(*ME, pdf, "letter-key")
    post.letters["letter-key"]["attributes"]["status"] = "awaiting_credits"
    assert pingen.status(*ME, id)[:2] == ("submitted", "awaiting_credits")


def test_a_letter_pingen_does_not_have_is_unknown(post):
    assert pingen.status(*ME, "letter-9").state == "unknown"


def test_a_token_is_not_carried_along_a_redirect():
    handler = paper._NoRedirects()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://elsewhere.test") is None
