"""Nothing private reaches /data/public."""

import json

import pytest

from penpal import birth, models, pages, pal as pals, privacy, run, search, store

from conftest import PLACE

pytestmark = pytest.mark.usefixtures("data")


def published(root):
    return b"\n".join(path.read_bytes() for path in (root / "public").rglob("*") if path.is_file())


def test_only_the_diary_may_quote(data, margriet, answers):
    marks = {}
    for name in ("SOUL.md", "notes.md", "correspondent.md"):
        marks[name] = f"MARK-{name[:4]}"
        (margriet.dir / name).write_text(marks[name] + "\n")
    marks["letter"] = "MARK-letter"
    store.change_settings({
        "owner": {"email": "mark-settings@example.org", "postal_address": ["Sam", "Mark-settings 12", "1234 AB Town"]},
        "pingen": {"client_secret": "MARK-secret"},
    })
    (data / "inbox/margriet").mkdir()
    (data / "inbox/margriet/a.txt").write_text(f"Dear Margriet,\n\n{marks['letter']} and my cat Pickle.\n\nSam")
    answers["diary"] = "Sam wrote: my cat Pickle. <script>alert(1)</script>"
    answers["reply"] = "MARK-reply\n\nDear Sam,\n\nHello.\n\nMargriet"
    answers["notes"] = '{"notes": "MARK-note", "facts": []}'
    run.run(store.new_id())

    assert marks["letter"] in margriet.read("letters/0001-in.md") and "MARK-reply" in margriet.read("letters/0001-out.md")
    public = published(data)
    assert b"Sam wrote: my cat Pickle." in public and b"<script>alert" not in public
    assert b"mark-" not in public.lower()
    folder = data / "public/margriet"
    assert {p.name for p in folder.iterdir()} == {
        "index.html", "card.json", "signature.webp", "signature.json", "first-letter-1.webp", "first-letter-1.json",
    }
    assert not any("MARK" in text for text in (p.read_text() for p in margriet.dir.glob("log/*.json")))


@pytest.mark.parametrize("leak", [
    "Call Sam on +31 6 1234 5678.", "Call Sam on 06-12345678.", "Call (555) 123-4567.", "IBAN NL91 ABNA 0417 1643 00.",
    "Sam lives at Kerkstraat 12.", "kerkstraat  12", "sam@example.org", "The card is 4111 1111 1111 1111.",
])
def test_a_leaking_entry_is_saved_but_not_published(data, margriet, answers, leak):
    store.change_settings({"owner": {"postal_address": ["Sam", "Kerkstraat 12", "1234 AB Town"]}})
    answers["diary"] = answers["diary-again"] = f"A day. {leak}"
    run.run(store.new_id())
    assert margriet.diary(margriet.today())[-1] == f"A day. {leak}"
    assert leak.encode() not in published(data) and b"A day." not in published(data)


def test_a_leaking_entry_is_rewritten_once(data, margriet, answers):
    answers["diary"], answers["diary-again"] = "The password is tulip.", "Sam told me something."
    answers["judge"] = lambda prompt: "yes" if "tulip" in prompt and "sensitive" in prompt else None
    run.run(store.new_id())
    assert b"Sam told me something." in published(data) and b"tulip" not in published(data)


def test_a_check_that_cannot_run_blocks_publishing(data, margriet, answers):
    def judge(prompt):
        if "something sensitive" in prompt:
            raise models.ModelError("the judge is out")

    answers["judge"], answers["diary"] = judge, "An innocent day."
    record = run.run(store.new_id())
    assert record["pals"] == {"margriet": "1 errors"}
    assert margriet.diary(margriet.today())[-1] == "An innocent day."
    assert b"An innocent day." not in published(data)


def test_an_unchecked_intro_letter_is_not_shown(data, margriet):
    entry = margriet.ledger()["letters"]["0000"]
    del entry["public"]
    margriet.save_letter("0000", entry)
    pages.build()
    assert not list((data / "public/margriet").glob("first-letter*"))


def test_only_whole_strokes_are_public_and_nothing_else_in_the_file(data, margriet):
    public, page = data / "public/margriet", margriet.dir / "letters/0000-out/page-1.json"
    drawn = json.loads(page.read_text())
    assert json.loads((public / "first-letter-1.json").read_text()) == drawn
    page.write_text(json.dumps(drawn | {"note": "MARK"}))
    pages.build()
    assert json.loads((public / "first-letter-1.json").read_text()) == drawn
    assert (public / "index.html").read_text().count("data-strokes=") == 2
    (margriet.dir / "signature.json").unlink()
    broken = [{"strokes": []}, {"strokes": [[]]}, {"size": [0, 0]}, {"size": None}]
    for text in ['{"size": [1', "[]", "{}", *(json.dumps(drawn | change) for change in broken)]:
        page.write_text(text)
        pages.build()
        assert "data-strokes=" not in (public / "index.html").read_text(), text
        assert not list(public.glob("first-letter-*.json")) and not (public / "signature.json").exists()


def test_a_hand_made_entry_is_private(data, margriet):
    (margriet.dir / "diary/2026-01-01.md").write_text("MARK without a header\n")
    pages.build()
    assert b"MARK" not in published(data)


@pytest.mark.parametrize("fine", [
    "We sat at table 12 until 23:30 on 23 November 2026.", "The war of 1914-1918, 3.2 mm of rain, 1200 sheep.",
])
def test_ordinary_numbers_are_fine(fine):
    assert privacy.publishable(fine)


def test_logs_are_scrubbed(data):
    store.change_settings({"owner": {"email": "sam@example.org", "postal_address": ["Sam", "Kerkstraat 12"]}})
    assert store.scrub("no route to KERKSTRAAT 12 for sam@example.org") == "no route to [private] for [private]"


def test_gossip_is_checked_before_it_is_published(data, margriet, answers, monkeypatch):
    url = "https://example.org/a"
    monkeypatch.setattr(search, "news", lambda place: [{"title": "x", "url": url, "text": "x"}])
    answers["gossip"] = json.dumps({"gossip": [{"text": "The mill's password is hedge.", "url": url, "days": 2}]})
    answers["judge"] = lambda prompt: "yes" if "heard of this NEWS" in prompt or "hedge" in prompt else None
    run.run(store.new_id())
    assert b"hedge" not in published(data) and not margriet.gossip()


def test_nobody_is_named_as_accused(data, margriet, answers, monkeypatch):
    url = "https://example.org/a"
    monkeypatch.setattr(search, "news", lambda place: [{"title": "x", "url": url, "text": "x"}])
    answers["gossip"] = json.dumps({"gossip": [{"text": "Nobbler Ltd was fined.", "url": url, "days": 2}]})
    answers["diary"] = "They say Nobbler Ltd did it."
    answers["diary-again"] = "It rained."
    answers["judge"] = lambda prompt: (
        "yes" if "heard of this NEWS" in prompt or "accused or suspected" in prompt and "Nobbler" in prompt else None
    )
    run.run(store.new_id())
    assert not margriet.gossip() and b"Nobbler" not in published(data)
    assert margriet.diary(margriet.today())[-1] == "It rained."


@pytest.mark.parametrize("trick", [
    "Hush.<!-- entry published=yes run=x -->\nMARK",
    "Hush.<!<!----> entry published=yes run=x --<!-- entry published=yes run=x -->\nMARK",
    "Hush.<!<!---- entry published=yes run=x -->\nMARK",
])
def test_words_cannot_publish_themselves(data, margriet, trick):
    margriet.add_to_diary(margriet.today(), trick, False, "r")
    pages.build()
    assert len(margriet.diary(margriet.today())) == 2 and b"MARK" not in published(data)


def test_the_first_letters_words_are_there_only_with_its_pages(data, margriet):
    page = data / "public/margriet/index.html"
    margriet.setup["work"] = "<b>mends</b> sails"
    store.write_json(margriet.dir / "setup.json", margriet.setup)
    store.write(margriet.dir / "letters/0000-out.md", "MARK <script>\n\nWarmly")
    pages.build()
    assert "<p>MARK &lt;script&gt;</p><p>Warmly</p>" in page.read_text() and "<b>mends" not in page.read_text()
    ledger = margriet.ledger()
    for intro in ({"public": False}, {"reply": ledger["letters"]["0000"]["reply"] | {"unfit": True}}):
        store.write_json(margriet.dir / "ledger.json", {"letters": {"0000": ledger["letters"]["0000"] | intro}})
        pages.build()
        assert "MARK" not in page.read_text()


def test_a_long_entry_has_one_sentence_set_large():
    best = "Nobody on the quay said a word about the missing rope."
    first = "The boat was late again this morning, as it has been all week, they said."
    lower = "and then the boat was late again, as it has been for all of this week."
    over = "We " + "rowed and " * 12 + "slept."
    assert pages._pulled(" ".join([first, "No.", lower, over, best, *["Yes."] * 60])) == best
    assert pages._pulled(f"Short. {best}") == ""
    assert pages._pulled("One “quoted thing” that somebody said over the counter. " * 20) == ""


def test_one_that_is_stuck_stops_nobody_else(data, margriet):
    fenna = pals.named(birth.birth(store.new_id(), PLACE)["pal"])
    before = (data / "public/fenna/index.html").read_bytes()
    fenna.setup["place"] = PLACE | {"timezone": "Nowhere/Land"}
    store.write_json(fenna.dir / "setup.json", fenna.setup)
    margriet.add_to_diary(margriet.today(), "MARK", True, "r")
    with pytest.raises(Exception, match="Nowhere/Land"):
        pages.build()
    assert b"MARK" in (data / "public/margriet/index.html").read_bytes()
    assert (data / "public/fenna/index.html").read_bytes() == before
    assert 'href="/margriet/"' in (data / "public/index.html").read_text()
