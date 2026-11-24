"""Exa with made-up answers: no keys, no network."""

import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone

import pytest

from penpal import day, paper, search, store
from penpal.log import Log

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
