"""The look a letter gets before it is sent, and what happens when it does not pass."""

import numpy as np
import pytest
from PIL import Image

from penpal import letters, look, run, store

from test_cli import penpal
from test_life import drop, letter, outbox

pytestmark = pytest.mark.usefixtures("data")


def page(path, *rows, left=22, right=190):
    """An A4 page with a line of writing at each of these heights, in mm."""
    image = np.full((3508, 2480), 255, "uint8")
    for row in rows:
        image[round(row * look.MM):round((row + 4) * look.MM), round(left * look.MM):round(right * look.MM)] = 0
    Image.fromarray(image).save(path)
    return path


FULL = range(20, 275, 10)


@pytest.mark.parametrize("pages, paper, wrong", [
    ([FULL], False, None), ([[20, 30]], False, None), ([FULL, range(20, 150, 10)], False, None),
    ([[]], False, "page 1 is blank"), ([range(60, 270, 10)], False, "the top of page 1 is empty"),
    ([[*range(20, 100, 10), *range(130, 270, 10)]], False, "there is a hole in the middle of page 1"),
    ([range(20, 200, 10), FULL], False, "the bottom of page 1 is empty"),
    ([FULL, range(20, 80, 10)], False, "page 2 is mostly blank"),
    ([[*FULL, 289]], False, "the writing on page 1 runs into the edge"),
    ([FULL], True, None),
])
def test_measuring(tmp_path, pages, paper, wrong):
    drawn = [page(tmp_path / f"{i}.png", *rows) for i, rows in enumerate(pages)]
    assert look.measure(drawn, paper) == wrong


def test_the_corner_is_kept_free(tmp_path):
    for left in (10, 22):
        wrong = look.measure([page(tmp_path / "p.png", 20, 279, left=left)], True)
        assert (left == 10) == ("post office" in (wrong or ""))


def test_a_letter_that_is_not_right_is_held_until_the_owner_decides(data, margriet, monkeypatch):
    monkeypatch.setattr(look, "measure", lambda pages, paper: "page 1 is blank")
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    reply = letter(margriet)["reply"]
    assert reply["status"] == "held" and reply["reason"] == "page 1 is blank" and len(outbox(data)) == 1
    (item,) = penpal("status")[1]["unsent_email"]
    assert item["status"] == "held" and item["reason"] == reply["reason"]
    assert item["pages"] == [str(margriet.dir / "letters/0001-out/page-1.png")]
    run.run(store.new_id())  # nothing happens by itself
    assert letter(margriet)["reply"] == reply

    for choice in ("release", "redraw"):
        assert penpal("pal", "show", "margriet")[1]["letters"][1]["out"]["choices"] == ["release", "redraw"]
        assert penpal("letter", choice, "margriet", "0001") == (0, {"pal": "margriet", "letter": "0001", "status": choice})
        assert penpal("status")[1]["unsent_email"][0]["status"] == choice
    run.run(store.new_id())
    again = letter(margriet)["reply"]
    assert again["status"] == "held" and again["drawn"]["seed"] != reply["drawn"]["seed"]
    penpal("letter", "release", "margriet", "0001")
    run.run(store.new_id())
    assert letter(margriet)["state"] == "sent" and len(outbox(data)) == 2
    assert letter(margriet)["reply"]["drawn"] == again["drawn"]
    assert penpal("pal", "show", "margriet")[1]["letters"][1]["out"]["choices"] == []
    for wrong in (("margriet", "0001"), ("margriet", "0009"), ("nobody", "0001")):
        assert penpal("letter", "release", *wrong)[0] == 1


def test_claims_that_stay_hold_the_letter(data, margriet, answers):
    diary = []
    answers["judge"] = lambda prompt: "yes" if "not in SOURCES" in prompt else None
    answers["diary"] = lambda prompt: diary.append(prompt)
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    reply = letter(margriet)["reply"]
    assert reply["status"] == "held" and "no source" in reply["reason"]
    assert diary and "Your answer" not in "".join(diary), "held, and in the public diary all the same"
    assert penpal("pal", "show", "margriet")[1]["letters"][1]["out"]["choices"] == ["release"]
    assert penpal("letter", "redraw", "margriet", "0001")[0] == 1
    run.run(store.new_id())
    assert letter(margriet)["reply"] == reply and len(outbox(data)) == 1
    penpal("letter", "release", "margriet", "0001")
    run.run(store.new_id())
    assert letter(margriet)["state"] == "sent" and "Your answer" in diary[-1]


def held(data, pal, monkeypatch):
    monkeypatch.setattr(look, "measure", lambda pages, paper: "page 1 is blank")
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    assert letter(pal)["reply"]["status"] == "held"
    penpal("letter", "redraw", "margriet", "0001")


def test_a_redraw_cut_short_cannot_be_released(data, margriet, monkeypatch):
    held(data, margriet, monkeypatch)

    def cut(pages, paper):
        raise RuntimeError("killed")

    monkeypatch.setattr(look, "measure", cut)
    run.run(store.new_id())
    assert letter(margriet)["reply"]["status"] == "redraw"
    assert penpal("letter", "release", "margriet", "0001")[0] == 1
    assert penpal("pal", "show", "margriet")[1]["letters"][1]["out"]["choices"] == ["redraw"]
    monkeypatch.setattr(look, "measure", lambda pages, paper: None)
    run.run(store.new_id())
    assert letter(margriet)["state"] == "sent" and letter(margriet)["reply"]["payload"]["pages"]


def test_paper_goes_by_the_settings_when_it_is_sent(data, margriet, monkeypatch):
    store.change_settings({"owner": {"postal_address": ["Sam", "Kerkstraat 12"]}, "paper": {"enabled": True, "auto_send": True}})
    sent = []
    monkeypatch.setattr(letters.post, "send", lambda payload, folder: sent.append(payload) or "id")
    drawn, addresses = letters._draw_again, []
    monkeypatch.setattr(
        letters, "_draw_again", lambda *a, **how: addresses.append(how["recipient"]) or drawn(*a, **how)
    )

    monkeypatch.setattr(look, "measure", lambda pages, paper: None)
    entry = {"kind": "paper", "received": store.stamp(), "state": "transcribed"}
    letters.write(
        margriet, "0001", entry, "reply", "Write.", date="", sources="", owner_words="", feeling="calm", bias=0.8,
    )

    def measure(pages, paper):
        store.change_settings({"owner": {"postal_address": ["Sam", "Markt 1"]}})

    monkeypatch.setattr(look, "measure", measure)
    entry["reply"]["status"] = "redraw"
    entry["reply"]["drawn"]["line_seeds"] = {"1": 5}  # as letters had when lines were drawn again
    letters.send(margriet, "0001", entry)
    assert sent and addresses == [["Sam", "Markt 1"]] and entry["reply"]["drawn"]["line_seeds"] == {}

    entry["reply"]["status"] = "ready"
    entry["reply"]["drawn"]["line_seeds"] = {"1": 5}  # the same pages again, for those that have it
    seeds, real = [], letters.hand.render_letter
    monkeypatch.setattr(letters.hand, "render_letter", lambda *a, **how: seeds.append(how["line_seeds"]) or real(*a, **how))
    store.change_settings({"owner": {"postal_address": ["Sam", "Plein 2"]}, "paper": {"colour": True}})
    letters.send(margriet, "0001", entry)
    assert addresses[-1] == ["Sam", "Plein 2"] and seeds == [{1: 5}] and [one["colour"] for one in sent] == [False, True]


def test_a_mostly_blank_page_is_written_again(data, margriet, answers, monkeypatch):
    found = iter(["page 2 is mostly blank", None])
    monkeypatch.setattr(look, "measure", lambda pages, paper: next(found))
    answers["reply-length"] = "Dear Sam,\n\nMore.\n\nMargriet"
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    assert "More." in margriet.read("letters/0001-out.md") and letter(margriet)["state"] == "sent"


def test_an_unfit_first_letter_is_not_published(data, monkeypatch):
    from penpal import birth

    from conftest import PLACE

    monkeypatch.setattr(look, "measure", lambda pages, paper: "page 1 is blank")
    birth.birth(store.new_id(), PLACE)
    assert not list((data / "public/margriet").glob("first-letter*")) and not outbox(data)
