"""Providers with a key, with made-up answers: no keys, no network."""

import base64
import io
import json
import random
import urllib.error

import pytest
from PIL import Image

from penpal import models, paper, store

from test_cli import penpal

GATEWAY = "https://api.sprites.dev/v1/gateway/custom/made-up"
PICTURE = base64.b64encode(models.png(Image.new("RGB", (1200, 900), "red"))).decode()
CHAT = {"choices": [{"message": {"content": " hello ", "reasoning_content": "hm"}}]}
GEMINI = {"candidates": [{"content": {"parts": [{"text": "hm", "thought": True}, {"text": "hel"}, {"text": "lo"}]}}]}


@pytest.fixture
def asked(data, monkeypatch):
    """What was asked, as (path, body), and what is answered, by the end of the path."""
    asked, answers = [], {"/chat/completions": CHAT, ":generateContent": GEMINI}

    def answer(request, timeout):
        assert request.full_url.startswith(GATEWAY + "/") and not request.has_header("Authorization")
        asked.append((request.full_url.removeprefix(GATEWAY), json.loads(request.data)))
        said = next(said for end, said in answers.items() if request.full_url.endswith(end))
        said = said(asked[-1][1]) if callable(said) else said
        if isinstance(said, int):
            raise urllib.error.HTTPError(request.full_url, said, "No", {}, io.BytesIO(b"no such model"))
        return io.BytesIO(json.dumps(said).encode())

    monkeypatch.setattr(paper, "_open", answer)
    store.change_settings({name: {"connector": GATEWAY} for name in ("openai", "gemini", "deepseek", "ollama")} | {"provider": {"base_url": GATEWAY}})
    return asked, answers


@pytest.mark.parametrize("name, model, quick", [
    ("openrouter", "~anthropic/claude-sonnet-latest", {}), ("openai", "gpt-6.2-sol", {"reasoning_effort": "low"}),
    ("deepseek", "deepseek-flash", {"thinking": {"type": "disabled"}}),
    ("ollama", "deepseek-v4.1-flash", {"reasoning_effort": "none"}),
])
def test_minds_like_openai(asked, name, model, quick):
    store.change_settings({"provider": {"name": name}})
    assert models.think("plan", "hi", system="You.", images=[b"jpeg"]) == "hello"
    picture = {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,anBlZw=="}}
    assert asked[0] == [("/chat/completions", {"model": model, "messages": [
        {"role": "system", "content": "You."}, {"role": "user", "content": [{"type": "text", "text": "hi"}, picture]},
    ]})]
    store.change_settings({"provider": {"model": "another"}})
    models.think("postcard", "hi")
    body = asked[0][1][1]
    assert body["model"] == "another" and body.items() >= quick.items() and set(body) == {"model", "messages", *quick}


def test_a_role_may_have_a_model_of_its_own(asked):
    store.change_settings({"provider": {"name": "openai", "model": "main", "research_model": "finds", "decision_model": ""}})
    tasks = ("town", "soul", "plan", "judge", "reply", "diary")

    def used():
        asked[0].clear()
        for task in tasks:
            models.think(task, "hi")
        return [body["model"] for _, body in asked[0]]

    assert used() == ["finds", "finds", "finds", "main", "main", "main"]
    store.change_settings({"provider": {"model": None, "research_model": None, "decision_model": "decides"}})
    assert used() == ["gpt-6.2-sol"] * 3 + ["decides"] + ["gpt-6.2-sol"] * 2
    assert store.settings()["provider"]["research_model"] == ""


def test_the_models_of_the_roles_are_tried_too(data, monkeypatch):
    def ask(task, prompt, system, images, model):
        if model == "typo":
            raise models.ModelError("openai answered 404")
        return "hedgehog"

    monkeypatch.setitem(models.BACKENDS, "openai", ask)
    store.change_settings({"provider": {"name": "openai", "research_model": "fine"}})
    models.test()
    store.change_settings({"provider": {"name": "fake", "decision_model": "typo"}})
    models.test()
    store.change_settings({"provider": {"name": "openai"}})
    with pytest.raises(models.ModelError, match="^provider.decision_model: judge: openai answered 404$"):
        models.test()


def test_gemini(asked):
    store.change_settings({"provider": {"name": "gemini"}})
    assert models.think("plan", "hi", system="You.", images=[b"jpeg"]) == "hello"
    assert asked[0] == [("/models/gemini-flash-latest:generateContent", {
        "contents": [{"role": "user", "parts": [{"inlineData": {"mimeType": "image/jpeg", "data": "anBlZw=="}}, {"text": "hi"}]}],
        "systemInstruction": {"parts": [{"text": "You."}]},
    })]
    store.change_settings({"provider": {"model": "models/../x"}})
    models.think("postcard", "hi")
    path, body = asked[0][1]
    assert path == "/models/..%2Fx:generateContent" and body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}


@pytest.mark.parametrize("said", [404, {}, [], {"candidates": [{"finishReason": "SAFETY"}]}, {"choices": []}])
@pytest.mark.parametrize("name", ["openai", "gemini"])
def test_an_answer_with_nothing_in_it(asked, name, said):
    asked[1].update({"/chat/completions": said, ":generateContent": said})
    store.change_settings({"provider": {"name": name}})
    with pytest.raises(models.ModelError, match="no such model" if said == 404 else name):
        models.think("plan", "hi")
    with pytest.raises(models.ModelError) as error:
        models.think("plan", "hi", system="You are afraid of geese.")
    assert "no such model" not in str(error.value), "it may quote what it was told"
    assert ("SAFETY" in str(error.value)) is (name == "gemini" and "SAFETY" in str(said))


@pytest.mark.parametrize("name, path, model, said", [
    ("openai", "/images/generations", "gpt-image-2.6-sunburst", {"data": [{"b64_json": PICTURE}]}),
    ("gemini", ":generateContent", "gemini-3.1-flash-image", {"candidates": [{"content": {"parts": [
        {"text": "Here."}, {"inlineData": {"mimeType": "image/png", "data": PICTURE}},
    ]}}]}),
    ("openrouter", "/chat/completions", "google/gemini-3.1-flash-image", {"choices": [{"message": {"images": [
        {"image_url": {"url": "data:image/png;base64," + PICTURE}},
    ]}}]}),
])
def test_another_paints_than_thinks(asked, name, path, model, said):
    asked[1][path] = said
    store.change_settings({"provider": {"name": "claude"}, "portrait": {"provider": "none"}})
    assert models.portrait("Somebody.") is None
    store.change_settings({"portrait": {"provider": name}})
    with Image.open(io.BytesIO(models.portrait("Somebody."))) as picture:
        assert picture.size == (800, 600)
    models.test_portrait()
    assert all(model in f"{where} {body}" for where, body in asked[0]) and len(asked[0]) == 2
    store.change_settings({"portrait": {"model": "another"}})
    models.portrait("Somebody.")
    assert "another" in str(asked[0][-1])
    asked[1][path] = {"data": [{}], "candidates": [{"content": {"parts": [{"text": "No."}]}}], "choices": [{"message": {"images": None}}]}
    with pytest.raises(models.ModelError):
        models.portrait("Somebody.")


def test_who_paints(data):
    def painter(mind, **portrait):
        store.change_settings({"provider": {"model": None, "image_model": None} | mind, "portrait": {"provider": "", "model": ""} | portrait})
        return models.painter()

    assert painter({"name": "codex", "model": "sol"}) == ("codex", "sol")
    assert painter({"name": "openai", "model": "sol"}, provider="codex") == ("codex", "")
    assert painter({"name": "openrouter", "image_model": "old"}) == ("openrouter", "old")
    assert painter({"name": "openrouter", "image_model": "old"}, model="new") == ("openrouter", "new")
    assert painter({"name": "claude"}) == ("claude", "")
    for name in ("openai", "openrouter", "gemini"):
        section, key = models.KEYED[name][0].split(".")
        store.change_settings({section: {key: f"https://api.sprites.dev/v1/gateway/{name}/made-up"}})
        assert painter({"name": "ollama"})[0] == painter({"name": "deepseek"})[0] == painter({"name": "claude"})[0] == name, "the one that has a connector"
        store.change_settings({section: {key: None}})
    store.change_settings({one: {"connector": "https://api.sprites.dev/v1/gateway/custom/made-up"} for one in ("openai", "gemini")})
    assert painter({"name": "claude"}) == ("claude", ""), "of several, the owner chooses"
    assert painter({"name": "codex"}) == ("codex", "") and painter({"name": "claude"}, provider="none") == ("none", "")
    store.change_settings({"openai": {"connector": None}, "gemini": {"connector": None}, "provider": {"base_url": None}})
    assert painter({"name": "deepseek"}) == ("deepseek", "")
    code, answer = penpal("provider", "test", "--portrait")  # another process, so nothing here that would ask anybody
    assert code == 1 and "deepseek cannot paint" in answer["error"]


def test_a_model_that_cannot_see(asked):
    asked[1]["/chat/completions"] = lambda body: 400 if "image_url" in str(body) else CHAT
    store.change_settings({"provider": {"name": "deepseek", "model": "deepseek-v4-pro"}})
    with pytest.raises(models.ModelError, match="choose another model"):
        models.test()
    for code in (401, 429):
        asked[1]["/chat/completions"] = lambda body: code if "image_url" in str(body) else CHAT
        with pytest.raises(models.ModelError, match=f"deepseek answered {code}"):
            models.test()


def test_the_settings_are_always_shown_and_can_be_put_back(data):
    shown = penpal("settings", "get")[1]
    assert shown["portrait"] == {"provider": "", "model": ""} and shown["provider"]["model"] == ""
    assert all(shown[name] == {"connector": ""} for name in ("openai", "gemini", "deepseek", "ollama"))
    assert penpal("settings", "set", stdin='{"house": {"open_letters_daily_cap": 200}, "provider": {"name": "ollama"}}')[0] == 0
    assert penpal("settings", "set", stdin='{"house": {"open_letters_daily_cap": 201}}')[0] == 1
    assert penpal("settings", "set", stdin=json.dumps(shown))[0] == 0
    for bad in ({"portrait": {"provider": "deepseek"}}, {"openai": {"connector": "https://api.openai.com/v1"}}):
        assert penpal("settings", "set", stdin=json.dumps(bad))[0] == 1


def test_a_long_letter_is_not_too_much_for_flys_gemini(asked):
    store.change_settings({"provider": {"name": "gemini"}})
    noise = Image.frombytes("RGB", (1400, 1980), random.Random(1).randbytes(1400 * 1980 * 3))
    scan = models.jpeg(noise)
    assert models.think("transcribe", "read", images=[scan] * 9) == "hello" and len(scan) * 9 > 8_000_000
    body = asked[0][0][1]
    assert len(json.dumps(body)) < 8_000_000 and len(body["contents"][0]["parts"]) == 10
    with pytest.raises(models.ModelError):
        store.change_settings({"portrait": {"provider": "none"}})
        assert models.portrait("a face") is None
        models.test_portrait()
