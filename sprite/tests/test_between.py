"""Notes between the pen pals of one home."""

import pytest

from penpal import between, birth, overview, pal as pals, run, store

from conftest import PLACE


@pytest.fixture
def two(margriet, answers):
    fenna = pals.named(birth.birth(store.new_id(), PLACE)["pal"])
    store.change_settings({"house": {"penpals_write_each_other": True}})
    answers["judge"] = lambda prompt: "fenna" if "To which of OTHERS" in prompt and "fenna:" in prompt else None
    answers["note"] = lambda prompt: "Dear one,\n\nMARK the bees slept in. <note>\n\nWarmly,\n\nA friend"
    return margriet, fenna


def live():
    record = run.run(store.new_id())
    assert set(record["pals"].values()) <= {"ok"}, record
    return record


def test_a_note_is_written_read_and_answered_once(two, answers, data):
    margriet, fenna = two
    diaries = []
    answers["diary"] = lambda prompt: diaries.append(prompt)
    live()  # fenna's day comes first, then margriet writes
    (folder, note), = between.notes(fenna)
    assert (note["from"], note["to"], note["answers"], note["read"]) == ("margriet", "fenna", None, None)
    assert sorted(p.name for p in folder.iterdir()) == ["note.json", "note.md", "page-1.json", "page-1.png"]
    live()
    (_, note), (_, answer) = between.notes(fenna)
    assert note["read"] and (answer["from"], answer["to"], answer["answers"]) == ("fenna", "margriet", note["id"])
    assert "MARK" not in diaries[0] + diaries[1] and "A note you wrote to Fenna" in diaries[3]
    assert "A note you had from Margriet" in diaries[2] and "A note you wrote to Margriet" in diaries[2]
    for _ in range(2):  # neither the answer is answered, nor another begun the same week
        live()
    assert len(between.notes(fenna)) == len(between.notes(margriet)) == 2
    assert all(one["noted"] for pal in two for _, one in between.notes(pal) if one["to"] == pal.slug)

    newest, oldest = overview.show(margriet)["between"]
    assert set(newest) == {"id", "from", "to", "from_name", "to_name", "written", "text", "pages"}
    assert newest["from_name"] == "Fenna" and oldest["pages"] == [f"between/{oldest['id']}/page-1.png"]
    assert (margriet.dir / oldest["pages"][0]).exists() and "MARK" in newest["text"]
    assert [one["to"] for one in overview.activity([margriet, fenna]) if one["kind"] == "note"] == ["margriet", "fenna"]
    assert not [path for path in (data / "public").rglob("*") if path.is_file() and b"MARK" in path.read_bytes()]


def test_a_note_sent_today_is_read_tomorrow(two, answers):
    margriet, fenna = two
    answers["judge"] = lambda prompt: "margriet" if "To which of OTHERS" in prompt and "margriet:" in prompt else None
    live()  # fenna writes before margriet's day begins
    (_, note), = between.notes(margriet)
    assert not note["read"]


def test_nothing_the_owner_wrote_is_in_a_note(two, answers):
    margriet, _ = two
    store.write(margriet.dir / "correspondent.md", "- SECRET cat (letter 0001)\n")
    answers["day"] = lambda prompt: "I thought of the SECRET cat." if "SECRET" in prompt else None
    seen = []
    answers["note"] = lambda prompt: seen.append(prompt)
    live()
    assert len(seen) == 1 and "SECRET" not in seen[0] and "The rain came sideways" in seen[0]
    live()
    assert len(seen) == 2 and seen[1].count("kettle boiled dry again") == 1, "what came is in it once"


def test_an_entry_kept_private_starts_no_note(two, answers):
    asked, usual = [], answers["judge"]
    answers["judge"] = lambda prompt: "yes" if "something sensitive" in prompt else asked.append(prompt) or usual(prompt)
    live()
    assert not [prompt for prompt in asked if "To which of OTHERS" in prompt]


@pytest.mark.parametrize("change", ["off", "paused", "alone", "paused writer"])
def test_nobody_writes(two, change):
    margriet, fenna = two
    if change == "off":
        store.change_settings({"house": {"penpals_write_each_other": None}})
    elif change == "alone":
        pals.archive("fenna")
    else:
        (margriet if change == "paused writer" else fenna).set_paused(True)
    live()
    assert store.masked_settings()["house"]["penpals_write_each_other"] == (change != "off")
    assert not between.notes(margriet)


def test_a_note_that_does_not_read_well_is_thrown_away(two, answers, monkeypatch):
    margriet, fenna = two
    monkeypatch.setattr(between.letters, "_fit", lambda *a, **k: (None, {}, "held", "scrawl"))
    for _ in range(2):
        run.run(store.new_id())
    tried = [step for path in (margriet.dir / "log").glob("*.json") for step in store.read_json(path)["steps"] if "scrawl" in step.get("error", "")]
    assert len(tried) == 1, "and not tried again the same week"
    assert not between.notes(margriet) and not between.notes(fenna)
    assert not list((store.data() / "cache").glob("tmp*"))
    assert margriet.diary(margriet.today())


def test_a_note_from_somebody_gone_is_read_but_not_answered(two):
    margriet, fenna = two
    live()
    pals.archive("margriet")
    live()
    (_, note), = between.notes(fenna)
    assert note["read"] and note["noted"] and overview.show(fenna)["between"][0]["from_name"] == "Margriet"


def test_an_answer_that_will_not_come_is_given_up(two, monkeypatch):
    margriet, fenna = two
    live()
    monkeypatch.setattr(between.letters, "_fit", lambda *a, **k: (None, {}, "held", "scrawl"))
    for _ in range(4):
        run.run(store.new_id())
    (_, note), = between.notes(fenna)
    assert note["tries"] == 3 and note["read"] and note["noted"]
