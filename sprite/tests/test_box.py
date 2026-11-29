"""Box with made-up answers: no keys, no network."""

import email
import hashlib
import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pypdfium2
import pytest
from PIL import Image

from penpal import box, letters, models, paper, post, run, shoebox, store

GATEWAY = "https://api.sprites.dev/v1/gateway/box/made-up"
PNG = models.png(Image.new("RGB", (40, 60), "white"))
JPEG = models.jpeg(Image.new("RGB", (40, 60), "white"))


def pdf():
    out = io.BytesIO()
    Image.new("RGB", (40, 60), "white").save(out, "PDF")
    return out.getvalue()


class Box:
    """The owner's account. Opening anything outside Letterborn fails the test."""

    def __init__(self):
        self.items = {"0": [{"id": "9", "type": "folder", "name": "Taxes"}]}
        self.content, self.down, self.asked = {}, set(), []

    def put(self, parent, name, content=None, minutes=60):
        id = str(100 + len(self.content) + len(self.items))
        item = {"id": id, "type": "file" if content is not None else "folder", "name": name}
        if content is not None:
            put = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
            item |= {"size": len(content), "created_at": put}
            self.content[id] = content
        else:
            self.items[id] = []
        self.items[parent].append(item)
        return id

    def open(self, request, timeout):
        assert not request.has_header("Authorization")
        if request.full_url == f"{GATEWAY}/upload/files/content":
            return self.upload(request)
        assert request.full_url.startswith(f"{GATEWAY}/2.0/")
        parts = urlsplit(request.full_url.removeprefix(f"{GATEWAY}/2.0/"))
        self.asked.append((request.get_method(), parts.path))
        if request.get_method() == "POST":
            body = json.loads(request.data)
            if any(item["name"] == body["name"] for item in self.items[body["parent"]["id"]]):
                raise urllib.error.HTTPError(request.full_url, 409, "Conflict", {}, io.BytesIO(b""))
            return io.BytesIO(json.dumps({"id": self.put(body["parent"]["id"], body["name"])}).encode())
        kind, id, _ = parts.path.split("/")
        assert id != "9"
        if id in self.down:
            raise urllib.error.HTTPError(request.full_url, 503, "Down", {}, io.BytesIO(b""))
        if kind == "files":
            return io.BytesIO(self.content[id])
        start = int(parse_qs(parts.query)["offset"][0])
        return io.BytesIO(json.dumps({"entries": self.items[id][start : start + 1000], "total_count": len(self.items[id])}).encode())


    def upload(self, request):
        message = email.message_from_bytes(b"Content-Type: " + request.get_header("Content-type").encode() + b"\r\n\r\n" + request.data)
        assert request.get_method() == "POST"
        assert [p.get_param("name", header="content-disposition") for p in message.get_payload()] == ["attributes", "file"]
        about, file = [part.get_payload(decode=True) for part in message.get_payload()]
        about, parent = json.loads(about), json.loads(about)["parent"]["id"]
        self.asked.append(("POST", "upload"))
        if about["name"] in self.down:
            raise urllib.error.HTTPError(request.full_url, 503, "Down", {}, io.BytesIO(b""))
        for item in self.items[parent]:
            if item["name"] == about["name"]:
                there = {"context_info": {"conflicts": {"sha1": hashlib.sha1(self.content[item["id"]]).hexdigest()}}}
                raise urllib.error.HTTPError(request.full_url, 409, "Conflict", {}, io.BytesIO(json.dumps(there).encode()))
        self.put(parent, about["name"], file)
        return io.BytesIO(b"{}")

    def files(self, *names):
        parent = "0"
        for name in names:
            parent = next(i["id"] for i in self.items[parent] if i["name"] == name)
        return {i["name"]: self.content.get(i["id"]) for i in self.items[parent]}


@pytest.fixture
def account(data, monkeypatch):
    store.change_settings({"box": {"connector": GATEWAY}})
    account = Box()
    monkeypatch.setattr(paper, "_open", account.open)
    return account


@pytest.fixture
def inbox(account):
    return account.put(account.put("0", "Letterborn"), "inbox")  # capitals do not matter


def taken():
    items = []
    for item in post.fetch():
        items.append([file.read_bytes() for file in item.files])
        assert item.kind == "box" and item.source.startswith("box:")
        item.done()
    return items


def test_the_folders_are_made_once_and_nothing_else_is_opened(account):
    assert taken() == taken() == []
    assert [path for method, path in account.asked if method == "POST"] == ["folders"] * 2
    assert [i["name"] for i in account.items["0"]] == ["Taxes", "Letterborn"]


def test_the_folder_is_found_past_the_first_page(account):
    account.items["0"] = [{"id": "9", "type": "folder", "name": f"Taxes {i}"} for i in range(1000)]
    account.put("0", "Letterborn")
    taken()
    assert len(account.items["0"]) == 1001


def test_loose_pictures_are_one_letter_a_pdf_its_own_a_folder_one(account, inbox):
    second = account.put(inbox, "b.JPG", JPEG, minutes=50)
    account.put(inbox, "a.png", PNG, minutes=60)
    account.put(inbox, "long.pdf", pdf())
    sub = account.put(inbox, "for Guanglu")
    account.put(sub, "1.png", PNG)
    account.put(sub, "2.pdf", pdf())
    account.put(account.put("0", "x"), "ignored.png", PNG)
    assert sorted(len(files) for files in taken()) == [1, 2, 2]
    assert taken() == []  # each file is read once
    account.put(inbox, "another.png", PNG)
    assert [len(files) for files in taken()] == [1]
    assert second


def test_pages_are_in_upload_order(account, inbox):
    account.put(inbox, "a.jpg", JPEG, minutes=40)
    account.put(inbox, "z.png", PNG, minutes=50)
    assert taken() == [[PNG, JPEG]]


def test_a_folder_to_a_pen_pal_skips_the_judge(account, margriet, answers):
    answers["transcribe"] = "Dear whoever"
    answers["judge"] = "none"
    root = account.put("0", "Letterborn")
    account.put(account.put(root, "To margriet"), "1.jpg", JPEG)
    account.put(account.put(root, "To Nobody"), "2.jpg", JPEG)
    [first] = post.fetch()  # and the run dies before done
    letters.fetch()
    for folder in letters.unsorted():
        letters.route(folder, [margriet])
    assert [e["source"] for e in margriet.ledger()["letters"].values() if e["kind"] == "box"] == [first.source]
    assert first.to == margriet.slug and letters.unsorted() == []


def test_a_page_moved_during_the_run_is_read_once(account, inbox, margriet):
    account.put(inbox, "1.jpg", JPEG)
    sub = account.put(account.put(account.items["0"][1]["id"], "To Margriet"), "Tuesday")
    account.put(sub, "2.png", PNG)
    post_in = post.fetch()
    assert [f.name for f in next(post_in).files] == ["1.jpg"]
    account.items[sub].append(account.items[inbox].pop())
    assert [[f.name for f in item.files] for item in post_in] == [["1.png"]]


def test_a_folder_that_cannot_be_made_does_not_hold_up_the_rest(account, inbox, margriet):
    account.put(inbox, "1.jpg", JPEG)
    account.put(account.items["0"][1]["id"], "To Margriet", b"a file")
    post_in = post.fetch()
    assert next(post_in).to is None
    with pytest.raises(box.Unreadable, match="To Margriet"):
        next(post_in)


def test_the_folders_of_the_living_are_made(account, margriet):
    taken()
    assert [i["name"] for i in account.items["0"]] == ["Taxes", "Letterborn"]
    assert set(account.files("Letterborn")) >= {"Inbox", "To Margriet"}


def test_files_in_letterborn_itself_are_not_post(account):
    account.put(account.put("0", "Letterborn"), "test.png", PNG)
    assert taken() == []


def test_a_letter_still_being_put_there_waits(account, inbox):
    account.put(inbox, "1.png", PNG, minutes=60)
    account.put(inbox, "2.png", PNG, minutes=5)
    assert taken() == []


@pytest.mark.parametrize("name, content", [("page.heic", b"x"), ("page.jpg", b"not a picture"), ("page.pdf", b"not a pdf"), ("page", PNG)])
def test_one_that_cannot_be_read_stays_and_is_named(account, inbox, name, content):
    sub = account.put(inbox, "Tuesday")
    account.put(sub, "1.png", PNG)
    account.put(sub, name, content)
    account.put(inbox, "fine.png", PNG)
    came = []
    with pytest.raises(box.Unreadable, match=f"Tuesday.*{name}"):
        for item in post.fetch():
            came.append(item)
            item.done()
    assert len(came) == 1
    assert [path.name for path in (store.data() / "cache").glob("box-*")] == []


def test_a_letter_that_is_too_big_stays(account, inbox, monkeypatch):
    monkeypatch.setattr(box, "LIMIT", 10)
    account.put(inbox, "big.png", PNG)
    with pytest.raises(box.Unreadable, match="bigger"):
        taken()


def test_a_run_that_died_takes_the_same_letter_whatever_box_has_now(account, inbox):
    sub = account.put(inbox, "Tuesday")
    account.put(sub, "1.png", PNG)
    account.put(sub, "2.jpg", JPEG)
    [first] = post.fetch()  # and the run dies before done
    account.items[inbox].append(account.items[sub].pop())
    account.put(inbox, "3.png", PNG)
    again = []
    for item in post.fetch():
        again.append((item.source == first.source, [f.read_bytes() for f in item.files]))
        item.done()
    assert again == [(True, [PNG, JPEG]), (False, [PNG])]
    assert taken() == []


def test_one_we_fail_to_set_down_is_tried_once_a_run(account, inbox):
    account.put(inbox, "1.png", PNG)
    assert [len(list(post.fetch())) for _ in range(3)] == [1, 1, 1]


def test_a_letter_with_too_many_pages_stays(account, inbox):
    assert letters.MAX_PAGES_IN == box.PAGES
    out = io.BytesIO()
    page = Image.new("RGB", (40, 60), "white")
    page.save(out, "PDF", save_all=True, append_images=[page] * 20)
    account.put(inbox, "long.pdf", out.getvalue())
    with pytest.raises(box.Unreadable, match="long.pdf.*20 pages"):
        taken()


def test_a_folder_that_cannot_be_listed_does_not_hold_up_the_rest(account, inbox):
    account.down.add(account.put(inbox, "Tuesday"))
    account.put(inbox, "fine.pdf", pdf())
    came = []
    with pytest.raises(box.Unreadable, match="Tuesday"):
        for item in post.fetch():
            came.append(item)
    assert len(came) == 1


def test_one_file_that_fails_does_not_hold_up_the_rest(account, inbox):
    account.down.add(account.put(inbox, "a.pdf", pdf()))
    account.put(inbox, "b.pdf", pdf())
    came = []
    with pytest.raises(box.Unreadable, match="a.pdf"):
        for item in post.fetch():
            came.append(item)
            item.done()
    assert len(came) == 1
    account.down.clear()
    assert len(taken()) == 1


def test_mail_that_is_down_does_not_hold_up_box(account, inbox, monkeypatch):
    def down():
        raise OSError("mail is down")
        yield

    monkeypatch.setattr(post.agentmail, "ready", lambda: True)
    monkeypatch.setattr(post.agentmail, "fetch", down)
    account.put(inbox, "1.png", PNG)
    came = []
    with pytest.raises(OSError, match="mail is down"):
        for item in post.fetch():
            came.append(item)
    assert len(came) == 1


def test_without_the_connector_box_is_not_asked(account):
    store.change_settings({"box": {"connector": None}})
    assert taken() == account.asked == []


def test_a_photo_goes_to_whoever_it_names(account, inbox, margriet, answers):
    answers["transcribe"] = "Dear Margriet, I saw a heron."
    answers["judge"] = margriet.slug
    account.put(inbox, "1.jpg", JPEG)
    letters.fetch()
    [folder] = letters.unsorted()
    letters.route(folder, [margriet])
    [entry] = [e for e in margriet.ledger()["letters"].values() if e["kind"] == "box"]
    assert entry["source"].startswith("box:")


def test_one_nobody_is_sure_of_is_left_unsorted(account, inbox, margriet, answers):
    answers["transcribe"] = "Hello, how are you?"
    answers["judge"] = "none"
    account.put(inbox, "1.jpg", JPEG)
    letters.fetch()
    [folder] = letters.unsorted()
    letters.route(folder, [margriet])
    assert store.read_json(folder / "item.json")["state"] == "unsorted"


@pytest.fixture
def written(margriet, account):
    """A letter with a photo, a typed one, and the answers to both: the second is not sent yet."""
    for name, content in {"0001-in-1.jpg": JPEG, "0001/letter.pdf": b"%PDF one", "0002-in-1.txt": b"Hi", "0002/letter.pdf": b"%PDF two"}.items():
        store.write(margriet.dir / "letters" / name, content)
    for number, kept, state in (("0001", "0001-in-1.jpg", "sent"), ("0002", "0002-in-1.txt", "answered")):
        margriet.save_letter(number, {
            "kind": "box" if state == "sent" else "email", "files": [f"letters/{kept}"], "state": state, "reply": {"payload": {"channel": "email", "pdf": f"letters/{number}/letter.pdf"}},
        })
    return margriet


def test_scans_and_sent_letters_are_filed_once_as_pdfs(account, written):
    shoebox.keep(written)
    filed = account.files("Letterborn", "Margriet")
    assert set(filed) == {"0000-out.pdf", "0001-in-1.pdf", "0001-out.pdf"} and filed["0001-out.pdf"] == b"%PDF one"
    width, height = pypdfium2.PdfDocument(filed["0001-in-1.pdf"])[0].get_size()
    assert abs(width - 595) < 2 and abs(height / width - 1.5) < 0.01
    asked = len(account.asked)
    shoebox.keep(written)
    assert len(account.asked) == asked
    written.save_letter("0002", written.ledger()["letters"]["0002"] | {"state": "sent"})
    shoebox.keep(written)
    assert set(account.files("Letterborn", "Margriet")) == {*filed, "0002-out.pdf"}


def test_a_run_that_died_does_not_file_it_twice(account, written):
    shoebox.keep(written)
    (written.dir / "shoebox.json").unlink()
    shoebox.keep(written)
    assert len(account.files("Letterborn", "Margriet")) == 3


def test_another_installs_letter_of_that_name_is_left_alone(account, written):
    folder = account.put(account.put("0", "Letterborn"), "Margriet")
    account.put(folder, "0001-out.pdf", b"%PDF old")
    for _ in range(2):
        shoebox.keep(written)
        (written.dir / "shoebox.json").unlink()
    filed = account.files("Letterborn", "Margriet")
    assert len(filed) == 4 and filed["0001-out.pdf"] == b"%PDF old"


def test_with_both_names_taken_it_is_not_called_filed(account, written):
    folder = account.put(account.put("0", "Letterborn"), "Margriet")
    for name in ("0001-out.pdf", f"0001-out {hashlib.sha1(b'%PDF one').hexdigest()[:8]}.pdf"):
        account.put(folder, name, b"%PDF old")
    with pytest.raises(FileExistsError):
        shoebox.keep(written)
    assert "0001-out" not in store.read_json(written.dir / "shoebox.json")


def test_one_that_is_not_taken_is_filed_the_next_day(account, written):
    account.down.add("0001-in-1.pdf")
    (written.dir / written.ledger()["letters"]["0000"]["reply"]["payload"]["pdf"]).unlink()
    with pytest.raises(OSError):
        shoebox.keep(written)
    assert set(account.files("Letterborn", "Margriet")) == {"0001-out.pdf"}
    account.down.clear()
    with pytest.raises(FileNotFoundError):  # the first letter's PDF is still lost
        shoebox.keep(written)
    assert set(account.files("Letterborn", "Margriet")) == {"0001-in-1.pdf", "0001-out.pdf"}


def test_without_the_connector_nothing_is_filed(account, written):
    store.change_settings({"box": {"connector": None}})
    shoebox.keep(written)
    assert account.asked == []


def test_a_run_files_the_first_letter(account, margriet):
    run.run(store.new_id())
    assert set(account.files("Letterborn", "Margriet")) == {"0000-out.pdf"}


@pytest.mark.parametrize("paper_on, state", [(False, "sent"), (True, "answered")])
def test_a_photo_just_dropped_in_box_is_read_answered_by_hand_and_back_in_box(account, inbox, margriet, answers, data, paper_on, state):
    if paper_on:  # no letter may be posted this month: the answer waits, and is in Box all the same
        store.change_settings({"owner": {"postal_address": ["Sam", "Markt 1"]}, "paper": {"enabled": True, "monthly_cap": 0, "auto_send": True}})
    answers["judge"] = lambda prompt: "margriet" if "Which of PEOPLE" in prompt else None
    account.put(inbox, "IMG_1.jpg", JPEG, minutes=0)
    before = margriet.diary(margriet.today())
    record = run.run(store.new_id(), "post")
    assert record["only"] == "post" and list(margriet.ledger()["letters"]) == ["0000"], "it may not be all there"

    record = run.run(store.new_id(), "post", force=True)
    assert record["pals"] == {"margriet": "ok"} and not record["errors"]
    entry = margriet.ledger()["letters"]["0001"]
    assert entry["kind"] == "box" and entry["state"] == state and "Pickle" in margriet.read("letters/0001-in.md")
    filed = account.files("Letterborn", "Margriet")
    assert set(filed) == {"0000-out.pdf", "0001-in-1.pdf", "0001-out.pdf"}
    assert filed["0001-out.pdf"] == (margriet.dir / entry["reply"]["payload"]["pdf"]).read_bytes()
    with pypdfium2.PdfDocument(filed["0001-out.pdf"]) as document:
        assert len(document) == 1 + 2 * paper_on
    assert margriet.diary(margriet.today()) == before, "the diary is for another run"
    assert "1 letter received" in (data / "public/margriet/index.html").read_text()


def test_an_answer_that_is_not_fit_to_be_seen_is_not_in_box(account, inbox, margriet, answers, monkeypatch):
    answers["judge"] = lambda prompt: "margriet" if "Which of PEOPLE" in prompt else "yes" if "that is not in SOURCES" in prompt else None
    account.put(inbox, "IMG_1.jpg", JPEG)
    run.run(store.new_id(), "post")
    assert margriet.ledger()["letters"]["0001"]["reply"]["status"] == "held"
    assert set(account.files("Letterborn", "Margriet")) == {"0000-out.pdf", "0001-in-1.pdf"}
