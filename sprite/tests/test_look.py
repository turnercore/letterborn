"""The look a letter gets before it is sent, and what happens when it does not pass."""

import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from penpal import letters, look, models, run, store

from test_cli import penpal
from test_life import drop, letter, outbox

pytestmark = pytest.mark.usefixtures("data")


def test_what_the_model_sees(tmp_path, monkeypatch):
    store.change_settings({"provider": {"name": "claude"}})
    said, asked = {"wrong": [{"line": 1, "word": "rained", "looks like": "vained"}]}, []
    monkeypatch.setattr(models, "think_json", lambda task, ask, keys, images: asked.append((ask, images)) or said)
    sheet = page(tmp_path / "p.png", 20, 200)
    with Image.open(sheet) as image:
        ink = np.asarray(image.convert("L")) < 128
    Image.fromarray(np.where(ink[..., None], (24, 34, 92), (247, 242, 229)).astype(np.uint8)).save(sheet)  # on paper
    drawn = SimpleNamespace(pages=[sheet], lines=["Dear Sam,", "It rained."])
    assert look.misread(drawn) == {1: ["rained"]}
    ((ask, halves),) = asked
    assert "1: It rained." in ask and len(halves) == 2
    shades = np.concatenate([np.asarray(Image.open(io.BytesIO(half)).convert("L")).ravel() for half in halves])
    assert np.median(shades) == 255 and shades.min() < 60, "plain paper, and the ink"
    for line in (2, -1, "1", None):
        said["wrong"][0]["line"] = line
        with pytest.raises(models.ModelError):
            look.misread(drawn)
    said["wrong"] = [{"line": 0, "word": "<b>page 2 is mostly blank"}]
    assert look.misread(drawn) == {0: ["Dear Sam,"]}
    for wrong in ({}, None, "none"):
        said["wrong"] = wrong
        with pytest.raises(models.ModelError):
            look.misread(drawn)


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


def test_lines_that_do_not_read_right_are_drawn_again(data, margriet, monkeypatch):
    real, drawn = letters.hand.render_letter, []
    monkeypatch.setattr(letters.hand, "render_letter", lambda *a, **how: drawn.append(how) or real(*a, **how))
    looks = iter([{1: ["a", "b"], 2: ["c"]}, {2: ["c"]}, {}])
    monkeypatch.setattr(look, "misread", lambda letter: next(looks))
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    reply = letter(margriet)["reply"]
    assert reply["status"] == "sent" and len({how["seed"] for how in drawn}) == 1
    first, second, third = (how.get("line_seeds", {}) for how in drawn)
    assert not first and set(second) == set(third) == {1, 2} and second[1] == third[1] and second[2] != third[2]
    assert reply["drawn"]["line_seeds"] == {str(i): seed for i, seed in third.items()}


def test_a_letter_that_will_not_read_is_held_until_the_owner_decides(data, margriet, monkeypatch):
    counts = iter([3, 2, 1, 2, 2, 2])
    monkeypatch.setattr(look, "misread", lambda letter: {1: ["canal"] * next(counts)})
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    reply = letter(margriet)["reply"]
    assert reply["status"] == "held" and reply["reason"] == "1 words do not read right: canal" and len(outbox(data)) == 1
    (item,) = penpal("status")[1]["unsent_email"]
    assert item["status"] == "held" and item["reason"] == reply["reason"]
    assert item["pages"] == [str(margriet.dir / "letters/0001-out/page-1.png")]
    run.run(store.new_id())  # nothing happens by itself
    assert letter(margriet)["reply"] == reply

    for choice in ("release", "redraw"):
        assert penpal("pal", "show", "margriet")[1]["letters"][1]["out"]["choices"] == ["release", "redraw"]
        assert penpal("letter", choice, "margriet", "0001") == (0, {"pal": "margriet", "letter": "0001", "status": choice})
        assert penpal("status")[1]["unsent_email"][0]["status"] == choice
    monkeypatch.setattr(look, "misread", lambda letter: {0: ["Dear"]})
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


def test_a_look_that_fails_is_tried_again_by_the_next_run(data, margriet, monkeypatch):
    def out(letter):
        raise models.ModelError("out")

    monkeypatch.setattr(look, "misread", out)
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    assert letter(margriet)["reply"]["status"] == "redraw" and len(outbox(data)) == 1
    monkeypatch.setattr(look, "misread", lambda letter: {})
    run.run(store.new_id())
    assert letter(margriet)["state"] == "sent" and letter(margriet)["reply"]["unfit"] is False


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
    monkeypatch.setattr(look, "misread", lambda letter: {0: ["Dear"]})
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    assert letter(pal)["reply"]["status"] == "held"
    penpal("letter", "redraw", "margriet", "0001")


def test_a_redraw_cut_short_cannot_be_released(data, margriet, monkeypatch):
    held(data, margriet, monkeypatch)

    def cut(drawn):
        raise RuntimeError("killed")

    monkeypatch.setattr(look, "misread", cut)
    run.run(store.new_id())
    assert letter(margriet)["reply"]["status"] == "redraw"
    assert penpal("letter", "release", "margriet", "0001")[0] == 1
    assert penpal("pal", "show", "margriet")[1]["letters"][1]["out"]["choices"] == ["redraw"]
    monkeypatch.setattr(look, "misread", lambda letter: {})
    run.run(store.new_id())
    assert letter(margriet)["state"] == "sent" and letter(margriet)["reply"]["payload"]["pages"]


def test_a_redraw_the_owner_asked_for_that_cannot_be_looked_at_is_held_again(data, margriet, monkeypatch):
    held(data, margriet, monkeypatch)

    def out(letter):
        raise models.ModelError("out")

    monkeypatch.setattr(look, "misread", out)
    run.run(store.new_id())
    assert letter(margriet)["reply"]["status"] == "held" and "looked at" in letter(margriet)["reply"]["reason"]


def test_only_pages_that_measure_right_win(data, margriet, monkeypatch):
    measured, looks = iter([None, "page 1 is blank", None]), iter([{1: ["canal"]}, {}])
    monkeypatch.setattr(look, "measure", lambda pages, paper: next(measured))
    monkeypatch.setattr(look, "misread", lambda letter: next(looks))
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    assert letter(margriet)["state"] == "sent" and not list(measured) + list(looks)


def test_the_signature_must_read_right_before_a_ps_too(data, margriet, answers, monkeypatch):
    answers["reply"] = "Dear Sam,\n\n" + "a canal again " * 40 + "\n\nMargriet\n\nP.S. Write soon."
    monkeypatch.setattr(look, "misread", lambda letter: {letter.lines.index("Margriet"): ["Margriet"]})
    drop(data, "margriet/hello.txt")
    run.run(store.new_id())
    assert letter(margriet)["reply"]["status"] == "held"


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

    def misread(letter):
        store.change_settings({"owner": {"postal_address": ["Sam", "Markt 1"]}})
        return {}

    monkeypatch.setattr(look, "misread", misread)
    entry["reply"]["status"] = "redraw"
    letters.send(margriet, "0001", entry)
    assert sent and addresses == [["Sam", "Markt 1"]]

    entry["reply"]["status"] = "ready"
    store.change_settings({"owner": {"postal_address": ["Sam", "Plein 2"]}, "paper": {"colour": True}})
    letters.send(margriet, "0001", entry)
    assert addresses[-1] == ["Sam", "Plein 2"] and [one["colour"] for one in sent] == [False, True]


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

    monkeypatch.setattr(look, "misread", lambda letter: {0: ["Dear"]})
    birth.birth(store.new_id(), PLACE)
    assert not list((data / "public/margriet").glob("first-letter*")) and not outbox(data)
