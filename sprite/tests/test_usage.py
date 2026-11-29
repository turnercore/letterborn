"""Tokens as the providers report them, no token in two kinds."""

import json
import subprocess

import pytest

from penpal import models, run, store, usage

from test_cli import penpal
from test_minds import CHAT, GEMINI, PICTURE, asked  # noqa: F401


def lines():
    return [json.loads(line) for line in store.read(store.data() / "usage.jsonl").splitlines()]


def counts(line):
    return [line[kind] for kind in usage.KINDS]


@pytest.mark.parametrize("name, end, reply, model, counted", [
    ("openai", "/chat/completions", CHAT | {"usage": {
        "prompt_tokens": 100, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 30},
        "completion_tokens_details": {"reasoning_tokens": 20},
    }}, "gpt-6.2-sol", [70, 30, 30, 20, 0]),
    ("deepseek", "/chat/completions", CHAT | {"usage": {
        "prompt_tokens": 100, "completion_tokens": 50, "prompt_cache_hit_tokens": 40, "prompt_cache_miss_tokens": 60,
    }}, "deepseek-flash", [60, 50, 40, 0, 0]),
    ("gemini", ":generateContent", GEMINI | {"usageMetadata": {
        "promptTokenCount": 100, "candidatesTokenCount": 50, "thoughtsTokenCount": 20, "cachedContentTokenCount": 10,
    }}, "gemini-flash-latest", [90, 50, 10, 20, 0]),
    ("openrouter", "/chat/completions", CHAT, "~anthropic/claude-sonnet-latest", [0, 0, 0, 0, 0]),
    ("openai", "/chat/completions", CHAT | {"usage": ["odd"]}, "gpt-6.2-sol", [0, 0, 0, 0, 0]),
    ("openai", "/chat/completions", CHAT | {"usage": {"prompt_tokens": "9", "completion_tokens": -4}}, "gpt-6.2-sol", [0, 0, 0, 0, 0]),
])
def test_those_with_a_key(asked, name, end, reply, model, counted):  # noqa: F811
    asked[1][end] = reply
    store.change_settings({"provider": {"name": name}})
    with usage.of(pal="margriet"):
        assert models.think("plan", "hi", system="You are SECRET.") == "hello"
    (line,) = lines()
    assert counts(line) == counted
    assert (line["provider"], line["model"], line["task"], line["pal"], line["run"]) == (name, model, "plan", "margriet", "")
    assert set(line) == {"ts", "provider", "model", "task", "pal", "run", *usage.KINDS}


def test_an_answer_that_cannot_be_used_is_counted_and_one_that_never_came_is_not(asked):  # noqa: F811
    store.change_settings({"provider": {"name": "openai"}})
    asked[1]["/chat/completions"] = {"choices": [], "usage": {"prompt_tokens": 7}}
    with pytest.raises(models.ModelError):
        models.think("plan", "hi")
    assert [counts(line)[0] for line in lines()] == [7, 7], "it was asked twice"
    asked[1]["/chat/completions"] = 500
    with pytest.raises(models.ModelError):
        models.think("plan", "hi")
    assert len(lines()) == 2


@pytest.mark.parametrize("name, end, reply", [
    ("openai", "/images/generations", {"data": [{"b64_json": PICTURE}], "usage": {"input_tokens": 9, "output_tokens": 200}}),
    ("gemini", ":generateContent", {"candidates": [{"content": {"parts": [{"inlineData": {"data": PICTURE}}]}}], "usageMetadata": {
        "promptTokenCount": 9, "candidatesTokenCount": 200}}),
    ("openrouter", "/chat/completions", {"choices": [{"message": {"images": [{"image_url": {"url": "data:image/png;base64," + PICTURE}}]}}],
        "usage": {"prompt_tokens": 9, "completion_tokens": 200}}),
])
def test_a_portrait_is_one_picture_and_a_refusal_is_none(asked, name, end, reply):  # noqa: F811
    asked[1][end] = reply
    store.change_settings({"portrait": {"provider": name}})
    assert models.portrait("Somebody.")
    asked[1][end] = {"choices": [{"message": {}}], "candidates": [{"content": {"parts": [{"text": "No."}]}}]}
    with pytest.raises(models.ModelError):
        models.portrait("Somebody.")
    assert [counts(line) for line in lines()] == [[9, 200, 0, 0, 1], [0, 0, 0, 0, 0]]
    assert {line["task"] for line in lines()} == {"portrait"}


def test_claude_and_codex(data, monkeypatch):
    said = {"type": "result", "subtype": "success", "result": "hello", "modelUsage": {"claude-opus-5-5": {}}, "usage": {
        "input_tokens": 2, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 40, "output_tokens": 9,
        "output_tokens_details": {"thinking_tokens": 4},
    }}
    monkeypatch.setattr(models, "_run", lambda *_: subprocess.CompletedProcess(["claude"], 0, json.dumps(said), ""))
    store.change_settings({"provider": {"name": "claude"}})
    assert models.think("plan", "hi") == "hello"
    said |= {"is_error": True, "usage": {"input_tokens": 0, "output_tokens": 0}}  # signed out, say
    with pytest.raises(models.ModelError):
        models.think("plan", "hi")

    def codex(command, text):
        with open(command[command.index("--output-last-message") + 1], "w") as file:
            file.write("hello")
        assert "--json" in command
        events = [{"type": "turn.started"}, {"type": "turn.completed", "usage": {
            "input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 9, "reasoning_output_tokens": 4}}]
        return subprocess.CompletedProcess(command, 0, "not JSON\n" + "\n".join(map(json.dumps, events)), "")

    monkeypatch.setattr(models, "_run", codex)
    store.change_settings({"provider": {"name": "codex"}})
    assert models.think("plan", "hi") == "hello"
    claude, codex = lines()
    assert counts(claude) == [102, 5, 40, 4, 0] and claude["model"] == "claude-opus-5-5"
    assert counts(codex) == [40, 5, 60, 4, 0] and codex["model"] == ""


def test_it_is_added_up_in_status(data, margriet, monkeypatch):
    nothing = {"calls": 0, "input": 0, "output": 0, "cache_read": 0, "reasoning": 0, "images": 0}
    assert penpal("status")[1]["usage"] == {"last_run": None, "month": nothing, "total": nothing}

    def counted(task, prompt, system, images, model):
        usage.note("openai", "m", {"prompt_tokens": 10, "completion_tokens": 1})
        return models._fake(task, prompt, system, images, model)

    monkeypatch.setitem(models.BACKENDS, "fake", counted)
    models.think("test", "hi")
    run.run("run-1")
    made = [line for line in lines() if line["run"] == "run-1"]
    assert made and {line["pal"] for line in made} == {"margriet"} and lines()[0]["pal"] == lines()[0]["run"] == ""
    path = data / "usage.jsonl"
    old = made[0] | {"ts": "2020-01-01T00:00:00+00:00", "run": "run-0", "images": 1}
    path.write_text(path.read_text() + json.dumps(old) + '\n{"ts": "2099-')
    n = len(made)
    said = penpal("status")[1]["usage"]
    assert said["last_run"] == nothing | {"calls": n, "input": 10 * n, "output": n}
    assert said["month"] == nothing | {"calls": n + 1, "input": 10 * n + 10, "output": n + 1}
    assert said["total"] == nothing | {"calls": n + 2, "input": 10 * n + 20, "output": n + 2, "images": 1}


def test_an_answer_is_not_lost_when_it_cannot_be_counted(asked):  # noqa: F811
    (store.data() / "usage.jsonl").mkdir()
    store.change_settings({"provider": {"name": "openai"}})
    assert models.think("plan", "hi") == "hello"
