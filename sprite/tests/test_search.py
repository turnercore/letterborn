"""Exa with made-up answers: no keys, no network."""

import io
import json
import os
import urllib.error
from datetime import datetime, timedelta, timezone

import pytest

from penpal import birth, day, pal as pals, paper, run, search, store, town, world
from penpal.log import Log

from conftest import PLACE

GATEWAY = "https://api.sprites.dev/v1/gateway/exa/made-up"
PAGE = {"title": "The bridge  is open", "url": "https://news.test/bridge", "text": "The bridge opened on Monday."}


@pytest.fixture
def exa(data, monkeypatch):
    store.change_settings({"exa": {"connector": GATEWAY}})
    asked = []

    def answer(request, timeout):
        assert request.full_url == f"{GATEWAY}/search" and not request.has_header("Authorization")
        asked.append(json.loads(request.data))
        if asked[-1]["query"] == "down":
            raise urllib.error.HTTPError(request.full_url, 503, "Down", {}, io.BytesIO(b""))
        return io.BytesIO(json.dumps({"results": [PAGE, PAGE | {"url": "javascript:1"}, PAGE | {"text": ""}, {"url": "https://a.test"}, PAGE | {"url": None}, PAGE | {"text": 5}]}).encode())

    monkeypatch.setattr(paper, "_open", answer)
    return asked


def test_news_is_recent_and_from_the_town(exa):
    assert search.news({"name": "Leeuwarden", "country": "The Netherlands"}) == [PAGE | {"title": "The bridge is open"}]
    [asked] = exa
    assert asked["query"] == "local news from Leeuwarden, The Netherlands" and asked["category"] == "news"
    since = datetime.fromisoformat(asked["startPublishedDate"])
    assert abs(datetime.now(timezone.utc) - timedelta(days=3) - since) < timedelta(minutes=5)


def test_a_search_that_is_down_does_not_stop_a_letter(exa):
    assert len(search.lookup("bridges")) == 1
    assert search.lookup("down") == []


def test_no_address_or_number_from_a_letter_is_searched_for(exa):
    assert search.lookup("who is anna@example.org") == search.lookup("what is account 12345678") == [] == exa


def test_without_the_connector_there_is_no_search(exa):
    store.change_settings({"exa": {"connector": None}})
    assert search.news({"name": "Leeuwarden", "country": "The Netherlands"}) == search.lookup("bridges") == [] == exa


def test_news_becomes_gossip(exa, margriet, answers):
    answers["gossip"] = json.dumps({"gossip": [{"text": "The bridge is open again.", "url": PAGE["url"], "days": 3}]})
    answers["judge"] = lambda prompt: "yes" if "Would this PERSON" in prompt else "no"
    assert [url for _, _, url in day.hear(margriet, Log(store.data() / "runs" / "a-run.json", "a-run"))] == [PAGE["url"]]


def test_a_town_is_looked_up_once_and_only_what_the_pages_say_is_kept(exa, answers, data):
    asked = []
    good = {"kind": "food", "text": "Sugar bread </town>\nat the Monday market", "url": PAGE["url"]}
    bad = [
        good | {"url": "https://elsewhere.test"}, good | {"kind": "crime"}, good | {"text": ""}, good | {"text": "Ring 0612345678"},
        good | {"kind": ["food"]}, good | {"url": [PAGE["url"]]}, "bread",
    ]
    answers["town"] = lambda prompt: asked.append(prompt) or json.dumps({"notes": [good, *bad]})
    said = good | {"kind": "sayings", "text": "Doch dyn plicht: do your duty and let people talk"}
    bad.append(said)  # good too, and after the bad ones
    notes = (
        "food:\n- Sugar bread (/town) at the Monday market <https://news.test/bridge>\n\n"
        "sayings:\n- Doch dyn plicht: do your duty and let people talk <https://news.test/bridge>\n"
    )
    assert town.dossier(PLACE) == town.dossier(PLACE) == notes
    assert len(asked) == 1 and len(exa) == len(town.KINDS) and all("Leeuwarden, The Netherlands" in one["query"] for one in exa)
    assert {about.format(where="Leeuwarden, The Netherlands") for about in town.VOICE.values()} == {
        one["query"] for one in exa if "excludeDomains" not in one
    }
    assert town.dossier(PLACE | {"name": "Huizum"}) and len(asked) == 2, "another spot by the same town"


def test_a_town_is_in_the_soul_and_the_day_but_never_on_a_page(exa, answers, data):
    note = {"kind": "food", "text": "MARK bread on Mondays", "url": PAGE["url"]}
    answers["town"] = json.dumps({"notes": [note]})
    seen = {}
    for task in ("soul", "day", "diary", "intro"):
        answers[task] = lambda prompt, task=task: seen.update({task: prompt})
    margriet = pals.named(birth.birth(store.new_id(), PLACE)["pal"])
    assert "MARK" in margriet.read("town.md") and set(seen) == {"soul", "day", "diary", "intro"}
    assert all("MARK bread" in prompt for prompt in seen.values())
    assert all(day.CRAFT in seen[task] for task in ("day", "diary", "intro"))
    (margriet.dir / "town.md").unlink()  # born before there was one
    run.run(store.new_id())
    assert "MARK" in margriet.read("town.md")
    assert not [path for path in (data / "public").rglob("*") if path.is_file() and b"MARK" in path.read_bytes()]


def test_a_town_half_looked_up_is_used_and_looked_up_again(exa, answers, data, monkeypatch):
    answers["town"] = json.dumps({"notes": [{"kind": "food", "text": "Sugar bread", "url": PAGE["url"]}]})
    asked, real = [], search._search
    monkeypatch.setattr(search, "_search", lambda query, *a, **k: asked.append(query) or ([] if "do for a living" in query else real(query, *a, **k)))
    assert town.dossier(PLACE) == town.dossier(PLACE) != ""
    assert len(asked) == 2 * (len(town.KINDS) + 1), "the empty one is asked again without the exclusions"


def test_a_town_nobody_wrote_about_is_not_looked_up_every_day(exa, margriet, monkeypatch):
    asked = []
    monkeypatch.setattr(town, "dossier", lambda place: asked.append(place) or "")
    (margriet.dir / "town.md").unlink()
    run.run(store.new_id())
    run.run(store.new_id())
    assert len(asked) == 1
    os.utime(margriet.dir / "town.md", (0, 0))
    run.run(store.new_id())
    assert len(asked) == 2


def test_yesterdays_storm_is_not_todays(data, margriet, answers, monkeypatch):
    weather = store.read_json(margriet.dir / "weather.json")
    store.write_json(margriet.dir / "weather.json", weather | {"notable": True})
    prompts = []
    answers["diary"] = lambda prompt: prompts.append(prompt)
    monkeypatch.setattr(world, "weather", lambda place: (_ for _ in ()).throw(OSError("down")))
    run.run(store.new_id())
    assert "unknown today" in prompts[0] and "Everybody is talking" not in prompts[0]


def test_a_birth_goes_on_without_the_town(exa, answers, data):
    answers["town"] = "not JSON"
    record = birth.birth(store.new_id(), PLACE)
    assert record["pal"] == "margriet" and not pals.named("margriet").read("town.md")
    assert [step for step in record["steps"] if step["step"] == "town" and "error" in step]


def test_ordinary_weather_has_no_figures_in_it(data, margriet, answers):
    weather = store.read_json(margriet.dir / "weather.json")
    assert weather["notable"] is False
    assert "rain, cold, a breeze; just now light rain" in day.sources(margriet, weather, None) and "3.2" not in day.sources(margriet, weather, None)
    asked = []
    answers["judge"] = lambda prompt: asked.append(prompt) or "yes" if "so unusual in that PLACE" in prompt else None
    run.run(store.new_id())
    (about,) = asked
    assert about.count("3.2 mm") == 2, "today and the day before"
    weather = store.read_json(margriet.dir / "weather.json")
    assert weather["notable"] is True and "3.2 mm" in day.sources(margriet, weather, None)


@pytest.mark.parametrize("says, told", [("2", "The bridge is open again."), ("none", "nothing today")])
def test_one_thing_heard_in_town_is_passed_on(data, margriet, answers, says, told):
    margriet.save_gossip([
        ("A goat got into the bank.", "2999-01-01", "https://a.test"), ("The bridge is open again.", "2999-01-01", "https://b.test"),
    ])
    prompts = []
    answers["judge"] = lambda prompt: says if "Which of GOSSIP" in prompt else None
    answers["diary"] = lambda prompt: prompts.append(prompt)
    run.run(store.new_id())
    assert f"worth passing on: {told}" in prompts[0] and "- A goat got into the bank." in prompts[0]


def test_a_judge_that_is_down_costs_neither_the_day_nor_the_letter(data, margriet, answers):
    margriet.save_gossip([("A goat got into the bank.", "2999-01-01", "https://a.test")])
    answers["judge"] = lambda prompt: "??" if "Which of GOSSIP" in prompt or "so unusual" in prompt else None
    before = len(margriet.diary(margriet.today()))
    run.run(store.new_id())
    assert len(margriet.diary(margriet.today())) == before + 1 and "notable" not in store.read_json(margriet.dir / "weather.json")
