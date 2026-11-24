"""Jev with made-up answers: no keys, no network."""

import io
import json
import urllib.error

import pytest

from penpal import judge, models, overview, paper, store
from penpal.log import Log

GATEWAY = "https://api.sprites.dev/v1/gateway/typesafe/made-up"
MOODS = ("calm", "cheerful", "tired")


@pytest.fixture
def jev(answers, monkeypatch):
    """What Jev says; the main model always says "no" or "none"."""
    store.change_settings({"typesafe": {"connector": GATEWAY}})
    said, asked = {}, []

    def answer(request, timeout):
        assert request.full_url == f"{GATEWAY}/v1/systemone" and not request.has_header("Authorization")
        asked.append(json.loads(request.data))
        if "refuse" in said:
            raise urllib.error.HTTPError(request.full_url, said["refuse"], "Refused", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps({"answers": {"it": said}}).encode())

    monkeypatch.setattr(paper, "_open", answer)
    answers["judge"] = lambda prompt: "none" if "none" in prompt else "no"
    return said, asked


@pytest.mark.parametrize("chance, is_it", [(0.98, "yes"), (0.8, "yes"), (0.79, "no"), (0.5, "no"), (0.02, "no")])
def test_yes_or_no_has_to_be_sure(jev, chance, is_it):
    said, asked = jev
    said["noul"] = chance
    assert judge.decide("Is it rain?", "Drops fell.") == is_it
    assert asked[0]["state"] == "Drops fell." and asked[0]["questions"]["it"] == {"type": "noul", "instructions": "Is it rain?"}


def test_how_sure_jev_was_is_kept_with_the_step(jev, answers, margriet):
    log = Log(margriet.dir / "log" / "r.json", "r")
    with log.step("weather"):
        with log.step("mood"):
            jev[0]["noul"] = 0.11
            assert judge.decide("Sad?", "Rain.") == "no"
            jev[0]["noul"] = 0.62
            answers["judge"] = "yes"
            assert judge.decide("Sure?", "Rain.") == "yes"
        jev[0]["noul"] = 0.953
        judge.decide("Wet?", "Rain.")
    with log.step("diary"):
        jev[0]["noul"] = 0.7
        answers["judge"] = "perhaps"
        judge.decide("Fails?", "Rain.")
    answers["judge"] = "yes"
    with log.step("notes"):
        jev[0]["refuse"] = 503
        judge.decide("Wet?", "Rain.")
    judge.decide("Nobody is counting?", "Rain.")
    kept = {line["text"]: line.get("judged") for line in overview.lines({"run": "r", "steps": [{"step": "pen pal margriet"}]}, [margriet])}
    assert kept == {
        "Settled on a mood": [
            {"answer": "no", "confidence": 0.89, "sure": True}, {"answer": "yes", "confidence": 0.62, "sure": False, "then": "yes"},
        ],
        "Looked at the weather": [{"answer": "yes", "confidence": 0.953, "sure": True}], "Kept notes": None,
        "Wrote their diary": [{"answer": "yes", "confidence": 0.7, "sure": False}],
    }


def test_an_unsure_no_is_asked_again(jev, answers):
    jev[0]["noul"] = 0.3
    answers["judge"] = "yes"  # 0.3 is not a no: the main model decides
    assert judge.decide("Is it sensitive?", "The code is 4471.") == "yes"


def test_whose_letter_has_to_be_sure_and_a_mood_does_not(jev):
    said, asked = jev
    said["probabilities"] = {"margriet": 0.6, "guanglu": 0.1, "none": 0.3}
    assert judge.decide("Whose?", "Hello.", ["margriet", "guanglu", "none"]) == "none"
    said["probabilities"] = {"margriet": 0.9, "guanglu": 0.05, "none": 0.05}
    assert judge.decide("Whose?", "Hello.", ["margriet", "guanglu", "none"]) == "margriet"
    said["probabilities"] = {"calm": 0.3, "cheerful": 0.2, "tired": 0.5}
    assert judge.decide("Mood?", "Rain.", MOODS) == "tired"
    assert asked[-1]["questions"]["it"]["criteria"] == dict.fromkeys(MOODS)


@pytest.mark.parametrize("said", [{"refuse": 400}, {"refuse": 503}, {}, {"noul": None}, {"probabilities": {"calm": 1}}])
def test_the_main_model_answers_when_jev_does_not(jev, said):
    jev[0].update(said)
    assert judge.decide("Is it rain?", "Drops fell.") == "no"
    with pytest.raises(models.ModelError):
        judge.decide("Mood?", "Rain.", MOODS)  # the main model's "no" is not a mood


@pytest.mark.parametrize("chance", [-1, 1.5, False, True, "0.01", float("nan"), 10**400, [0.01]])
def test_a_score_that_is_no_chance_is_no_answer(jev, answers, chance):
    jev[0]["noul"] = chance
    answers["judge"] = "yes"
    assert judge.decide("Is it sensitive?", "The code is 4471.") == "yes"
    jev[0]["probabilities"] = {"margriet": 0.9, "guanglu": chance, "none": 0.05}
    answers["judge"] = "none"
    assert judge.decide("Whose?", "Hello.", ["margriet", "guanglu", "none"]) == "none"


def test_chances_that_do_not_add_up_are_no_answer(jev):
    jev[0]["probabilities"] = {"margriet": 0.9, "guanglu": 0.9, "none": 0}
    assert judge.decide("Whose?", "Hello.", ["margriet", "guanglu", "none"]) == "none"


def test_a_sure_no_does_not_ask_the_main_model(jev, answers):
    jev[0]["noul"] = 0.2
    answers["judge"] = "yes"
    assert judge.decide("Is it sensitive?", "Rain again.") == "no"


def test_without_the_connector_jev_is_not_asked(jev):
    store.change_settings({"typesafe": {"connector": None}})
    assert judge.decide("Is it rain?", "Drops fell.") == "no" and jev[1] == []
