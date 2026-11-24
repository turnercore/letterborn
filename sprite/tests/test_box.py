"""Box with made-up answers: no keys, no network."""

import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from penpal import box, letters, models, paper, post, store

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
        assert request.full_url.startswith(f"{GATEWAY}/2.0/") and not request.has_header("Authorization")
        parts = urlsplit(request.full_url.removeprefix(f"{GATEWAY}/2.0/"))
        self.asked.append((request.get_method(), parts.path))
        if request.get_method() == "POST":
            body = json.loads(request.data)
            return io.BytesIO(json.dumps({"id": self.put(body["parent"]["id"], body["name"])}).encode())
        kind, id, _ = parts.path.split("/")
        assert id != "9"
        if id in self.down:
            raise urllib.error.HTTPError(request.full_url, 503, "Down", {}, io.BytesIO(b""))
        if kind == "files":
            return io.BytesIO(self.content[id])
        start = int(parse_qs(parts.query)["offset"][0])
        return io.BytesIO(json.dumps({"entries": self.items[id][start : start + 1000], "total_count": len(self.items[id])}).encode())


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
