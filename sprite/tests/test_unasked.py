"""Letters nobody asked for, and paper that waits for the owner's go-ahead."""

import json
from datetime import date

import pytest

from penpal import __main__ as cli, day, letters, memory, overview, post, run, shoebox, store

ADDRESS = {"postal_address": ["Sam", "Markt 1"]}


@pytest.fixture
def moved(margriet, answers, data):
    """Something happens to Margriet; her first letter was not today."""
    store.change_settings({"owner": {"email": "sam@example.org"}})
    store.write_json(data / "config/confirmed.json", {"address": "sam@example.org", "code": "1", "confirmed": True})
    entry = margriet.ledger()["letters"]["0000"]
    entry["reply"] |= dict.fromkeys(("written_at", "sent_at"), "2020-01-01T00:00:00+00:00")
    margriet.save_letter("0000", entry)
    asked = []
    answers["judge"] = lambda prompt: asked.append(prompt) or "yes" if "an ordinary day?" in prompt else None
    answers["unprompted"] = lambda prompt: asked.append(prompt) or "Dear Sam,\n\nThe ground shook.\n\nWarmly,\n\nMargriet"
    return asked


def live(only=None):
    record = run.run(store.new_id(), only)
    assert set(record["pals"].values()) <= {"ok"}, record


def written(pal):
    return [entry for entry in pal.ledger()["letters"].values() if "next_proactive_after" in entry]


def again(pal, **change):
    """As if it was written long ago."""
    for number, entry in pal.ledger()["letters"].items():
        if entry.get("reply"):
            entry["reply"] |= dict.fromkeys(("written_at", "sent_at"), "2020-01-01T00:00:00+00:00")
            pal.save_letter(number, entry | (change if "next_proactive_after" in entry else {}))


def test_a_day_that_calls_for_it_makes_them_write(moved, margriet, answers, data):
    diary, notes = [], []
    answers["diary"] = lambda prompt: diary.append(prompt)
    live()
    question, prompt = moved
    assert margriet.diary(margriet.today())[-1] in question and margriet.read("SOUL.md").strip()[:40] in question
    (entry,) = written(margriet)
    assert entry["state"] == "sent" and entry["reply"]["payload"]["channel"] == "email" and not entry["reply"]["payload"]["in_reply_to"]
    wait = (date.fromisoformat(entry["next_proactive_after"]) - date.fromisoformat(margriet.today())).days
    assert 7 <= wait <= 12
    shown = overview.show(margriet)["letters"][1]
    assert shown["letter"] == "0001" and shown["in"] is None and shown["out"]["proactive"] is True
    totals = overview.totals(margriet, margriet.ledger()["letters"])
    assert (totals["received"], totals["replied"], totals["waiting"]) == (0, 0, 0)
    kinds = [(one["kind"], one["letter"]) for one in overview.activity([margriet])]
    assert ("sent", "0001") in kinds and ("arrived", "0001") not in kinds
    assert {one["letter"]: one["proactive"] for one in overview.activity([margriet]) if one["kind"] == "sent"} == {"0000": False, "0001": True}
    assert "0 letters received" in (data / "public/margriet/index.html").read_text()

    answers["notes"] = json.dumps({"notes": "- x", "facts": [{"fact": "Pickle died", "letter": "0001"}]})
    live()  # today's diary has been written, so it is in the next
    assert "of your own accord" in diary[-1] and "The ground shook" in diary[-1] and len(written(margriet)) == 1
    assert "Pickle died" not in margriet.read("correspondent.md"), "their own letter says nothing about the owner"
    live()
    assert "of your own accord" not in diary[-1]
    again(margriet)
    live()
    assert len(moved) == 2, "not again for a while"
    again(margriet, next_proactive_after=margriet.today())
    live()
    assert len(written(margriet)) == 2


def test_no_answer_makes_no_letter(moved, margriet, answers):
    answers["judge"] = lambda prompt: "??" if "an ordinary day?" in prompt else None
    assert run.run(store.new_id())["pals"] == {"margriet": "1 errors"}
    assert written(margriet) == []


def test_an_ordinary_day_makes_no_letter(moved, margriet, answers):
    answers["judge"] = None
    live()
    assert not written(margriet) and not moved


@pytest.mark.parametrize("why", ["off", "unconfirmed", "answered today", "one is not sent yet", "paused", "diary only"])
def test_when_they_are_not_even_asked(moved, margriet, data, why):
    if why == "off":
        store.change_settings({"proactive": {"enabled": False}})
    elif why == "unconfirmed":
        store.change_settings({"owner": {"email": "new@example.org"}})
    elif why == "answered today":
        (data / "inbox/margriet").mkdir()
        (data / "inbox/margriet/a.txt").write_text("Dear Margriet,\n\nHello.\n\nSam")
    elif why == "one is not sent yet":
        live()
        again(margriet, next_proactive_after="2020-01-01")
        margriet.save_letter("0001", entry := margriet.ledger()["letters"]["0001"] | {"state": "answered"})
        entry["reply"] |= {"status": "held", "unfit": True}
        margriet.save_letter("0001", entry)
        moved.clear()
    elif why == "paused":
        store.write_json(margriet.dir / "setup.json", margriet.setup | {"paused": True})
    live("diary" if why == "diary only" else None)
    assert not moved


@pytest.mark.parametrize("allowed, cap, channel", [(False, 8, "email"), (True, 8, "paper"), (True, 0, "email")])
def test_one_of_their_own_goes_on_paper_only_if_allowed(moved, margriet, allowed, cap, channel):
    store.change_settings({"owner": ADDRESS, "paper": {"enabled": True, "monthly_cap": cap}, "proactive": {"allow_paper": allowed}})
    live()
    (entry,) = written(margriet)
    assert entry["reply"]["payload"]["channel"] == channel
    assert entry["reply"]["status"] == ("waiting" if channel == "paper" else "sent")


def test_life_takes_a_turn_now_and_then(margriet, answers, monkeypatch):
    prompts = []
    answers["day"] = lambda prompt: prompts.append(prompt)
    monkeypatch.setattr(day.random, "randrange", lambda n: 0)
    day.live(margriet, "", "calm")
    margriet.setup["born"] = "2020-01-01"
    day.live(margriet, "", "calm")
    monkeypatch.setattr(day.random, "randrange", lambda n: 1)
    day.live(margriet, "", "calm")
    assert ["melodrama" in prompt for prompt in prompts] == [False, True, False]


@pytest.fixture
def waiting(margriet, data, monkeypatch):
    """A letter on paper has been answered. What is started in the background is started here."""
    store.change_settings({"owner": ADDRESS, "paper": {"enabled": True}})
    entry = {"kind": "paper", "source": "x", "files": [], "received": store.stamp(), "state": "transcribed", "read_at": store.stamp()}
    store.write(margriet.dir / "letters/0001-in.md", "Dear Margriet, my cat is called Pickle. Sam\n")
    margriet.save_letter("0001", entry)
    sent = []
    monkeypatch.setattr(post, "send", lambda payload, folder: sent.append(payload["key"]) or "id")
    live("post")
    started = []
    monkeypatch.setattr(cli, "detach", lambda *arguments, pass_fds: started.append(arguments))
    return sent, started


def choose(choice, number="0001"):
    return cli.letter_choose(type("Args", (), {"slug": "margriet", "number": number, "choice": choice}))["status"]


def reply(pal):
    return pal.ledger()["letters"]["0001"]["reply"]


def test_what_is_not_posted_is_not_remembered(waiting, margriet):
    assert "0001-in" in memory._written(margriet) and "0001-out" not in memory._written(margriet)
    choose("release")
    live()
    assert "0001-out" in memory._written(margriet)


def test_paper_waits_and_is_in_no_other_list(waiting, margriet):
    live()
    assert reply(margriet)["status"] == "waiting" and reply(margriet)["reason"] == letters.WAITING and waiting == ([], [])
    status = cli.status(None)
    assert status["held_paper"] == status["unsent_email"] == []
    (one,) = status["waiting"]
    assert set(one) == {"pal", "letter", "channel", "proactive", "pages"} and (one["letter"], one["proactive"]) == ("0001", False)
    assert overview.show(margriet)["letters"][1]["out"]["choices"] == ["release", "discard"]
    assert letters.paper_this_month() == 0
    assert ("0001-out", reply(margriet)["payload"]["pdf"]) in shoebox._papers(margriet)


@pytest.mark.parametrize("status", ["failed", "held"])
def test_paper_that_could_not_be_posted_can_be_stopped(waiting, margriet, status):
    sent, _ = waiting
    entry = margriet.ledger()["letters"]["0001"]
    entry["reply"] |= {"status": status, "go": True, "reason": "x"}
    entry["reply"].pop("unfit", None)  # from before there was one
    margriet.save_letter("0001", entry)
    assert letters.choices({"reply": entry["reply"] | {"payload": {"channel": "email"}}}) == []
    assert choose("discard") == "discarded"
    live()
    assert sent == []


def test_released_paper_goes_at_once(waiting, margriet):
    sent, started = waiting
    assert choose("release") == "sending" and started[0][:3] == ("_send", "margriet", "0001") and sent == []
    letters.send_now("margriet", "0001")
    letters.send_now("margriet", "0001")
    assert len(sent) == 1 and reply(margriet)["status"] == "sent" and letters.paper_this_month() == 1
    for choice in ("release", "discard"):
        with pytest.raises(ValueError):
            choose(choice)


@pytest.mark.parametrize("why", ["a run", "paused"])
def test_released_paper_is_for_the_next_run_if_it_cannot_go_now(waiting, margriet, why):
    sent, started = waiting
    if why == "paused":
        store.write_json(margriet.dir / "setup.json", margriet.setup | {"paused": True})
        assert choose("release") == "release"
        letters.send_now("margriet", "0001")
        live("post")
        assert sent == []
        store.write_json(margriet.dir / "setup.json", margriet.setup)
    else:
        with store.locked(run.lock_path()):
            assert choose("release") == "release"
    assert not started
    live("post")
    assert len(sent) == 1


def test_release_is_refused_when_no_paper_can_go(waiting, margriet):
    store.change_settings({"paper": {"monthly_cap": 0}})
    with pytest.raises(ValueError, match="used up"):
        choose("release")
    store.change_settings({"paper": {"monthly_cap": 8, "enabled": False}})
    with pytest.raises(ValueError, match="switched off"):
        choose("release")
    assert reply(margriet)["status"] == "waiting"


def test_a_released_letter_that_cannot_go_can_still_be_discarded(waiting, margriet):
    sent, _ = waiting
    choose("release")
    store.change_settings({"paper": {"monthly_cap": 0}})
    letters.send_now("margriet", "0001")
    assert reply(margriet)["status"] == "release" and "used up" in reply(margriet)["reason"]
    choose("discard")
    store.change_settings({"paper": {"monthly_cap": 8, "auto_send": True}})
    live()
    assert sent == []


def test_a_discarded_letter_stays_and_never_goes(waiting, margriet, answers):
    sent, _ = waiting
    diary = []
    answers["diary"] = lambda prompt: diary.append(prompt)
    assert choose("discard") == "discarded"
    store.change_settings({"paper": {"auto_send": True}})
    live()
    live()
    entry = margriet.ledger()["letters"]["0001"]
    assert sent == [] and entry["state"] == entry["reply"]["status"] == "discarded"
    shown = overview.show(margriet)["letters"][1]
    assert shown["out"]["text"] and shown["out"]["choices"] == [] and shown["in"]["text"]
    totals = overview.totals(margriet, margriet.ledger()["letters"])
    assert (totals["received"], totals["replied"], totals["waiting"]) == (1, 0, 0)
    assert "It was never posted" in diary[0] and "It was never posted" not in diary[1]
    assert "0001-in" in memory._written(margriet) and "0001-out" not in memory._written(margriet)
    assert cli.status(None)["waiting"] == [] and not letters.choices(entry)


def test_paper_goes_by_itself_if_the_owner_says_so(waiting, margriet):
    store.change_settings({"paper": {"auto_send": True}})
    live()
    assert len(waiting[0]) == 1


def test_auto_send_switched_off_while_it_is_drawn(waiting, margriet, monkeypatch):
    store.change_settings({"paper": {"auto_send": True}})
    draw = letters._draw_again

    def off(*args, **how):
        store.change_settings({"paper": {"auto_send": False}})
        return draw(*args, **how)

    monkeypatch.setattr(letters, "_draw_again", off)
    live()
    assert waiting[0] == [] and reply(margriet)["status"] == "waiting"


def test_one_drawn_again_waits_and_one_released_as_it_is_does_not(waiting, margriet):
    sent, _ = waiting
    for choice in ("redraw", "release"):
        entry = margriet.ledger()["letters"]["0001"]
        entry["reply"] |= {"status": "held", "unfit": True}
        margriet.save_letter("0001", entry)
        assert choose(choice) == choice
        live("post")
        assert (reply(margriet)["status"], len(sent)) == (("waiting", 0) if choice == "redraw" else ("sent", 1))


def test_the_new_settings_are_always_shown(data):
    shown = store.masked_settings()
    assert shown["proactive"] == {"enabled": True, "min_days": 7, "allow_paper": False} and shown["paper"]["auto_send"] is False
    for wrong in ({"min_days": 2}, {"min_days": 31}, {"min_days": True}, {"enabled": 1}, {"allow_paper": "x"}):
        with pytest.raises(ValueError):
            store.change_settings({"proactive": wrong})
