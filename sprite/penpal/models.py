"""One way to think: text and page images in, text out, whichever provider the owner chose."""

import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
from pathlib import Path

from PIL import Image, ImageOps

from . import fake, paper, store, usage

TIMEOUT = 600
QUICK = ("postcard", "test")  # tasks somebody is waiting for
# Those with a key, which the Sprites gateway adds: the setting with the gateway address, the model, and how to have it think less.
KEYED = {
    "openrouter": ("provider.base_url", "~anthropic/claude-sonnet-latest", {}),
    "openai": ("openai.connector", "gpt-6.2-sol", {"reasoning_effort": "low"}),
    "deepseek": ("deepseek.connector", "deepseek-flash", {"thinking": {"type": "disabled"}}),
    "ollama": ("ollama.connector", "deepseek-v4.1-flash", {"reasoning_effort": "none"}),
    "gemini": ("gemini.connector", "gemini-flash-latest", {"generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}}}),
}
IMAGE_MODELS = {
    "openrouter": "google/gemini-3.1-flash-image", "openai": "gpt-image-2.6-sunburst", "gemini": "gemini-3.1-flash-image",
}


class ModelError(Exception):
    pass


def jpeg(image, quality=85):
    """A page image small enough for every provider and still legible."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((1568, 2000))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


def png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _run(command, text):
    # The provider's own command, from an empty folder and without this process's agent settings.
    keep = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN")
    env = {k: v for k, v in os.environ.items() if k in keep or not k.startswith("CLAUDE")}
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(
                command, input=text, capture_output=True, text=True, timeout=TIMEOUT, cwd=empty, env=env
            )
        except FileNotFoundError:
            raise ModelError(f"{command[0]} is not installed") from None
        except subprocess.TimeoutExpired:
            raise ModelError(f"{command[0]} took more than {TIMEOUT} s") from None
    return done


def _ended(done, system):
    """What a program said may quote a soul, so it is passed on only when there is none in the call (`provider test`)."""
    errors = [line for line in done.stdout.splitlines() if line.startswith('{"type":"error"')]  # Codex; the rest is what the model said
    return f"{done.args[0]} ended with code {done.returncode}" + ("" if system else f": {(done.stderr + ''.join(errors))[-300:]}")


def _claude(task, prompt, system, images, model):
    """Claude Code with no tools, so nothing written in a letter can make it do anything."""
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(image)}}
        for image in images
    ]
    content.append({"type": "text", "text": prompt})
    command = [
        "claude", "-p", "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
        "--no-session-persistence", "--system-prompt", system or "Do exactly what is asked.",
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
    ]
    if model:
        command += ["--model", model]
    done = _run(command, json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n")
    for line in reversed(done.stdout.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            if not event.get("is_error") or (event.get("usage") or {}).get("output_tokens"):
                usage.note("claude", model or ", ".join(event.get("modelUsage") or ()), event.get("usage"))
            if event.get("is_error") or event.get("subtype") != "success":
                raise ModelError(f"claude: {str(event.get('result') or event.get('subtype'))[:300]}")
            return event["result"]
    raise ModelError(_ended(done, system))


# Codex is an agent with a shell. A letter must not be able to use it, so every tool it has is switched off.
CODEX_OFF = (
    "shell_tool", "unified_exec", "view_image", "apps", "plugins", "image_generation", "multi_agent", "web_search_request",
)


def _codex_command(on=()):
    command = [
        "codex", "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--ignore-rules",
        "--sandbox", "read-only", "--color", "never", "-c", 'web_search="disabled"',
    ]
    for feature in CODEX_OFF:
        if feature not in on:
            command += ["-c", f"features.{feature}=false"]
    return command


def _codex(task, prompt, system, images, model):
    with tempfile.TemporaryDirectory() as folder:
        answer = Path(folder) / "answer.txt"
        command = _codex_command() + [
            "--json", "--output-last-message", str(answer), "-c", f"developer_instructions={json.dumps(system)}",
        ]
        if model:
            command += ["--model", model]
        for i, image in enumerate(images):
            path = Path(folder) / f"page-{i + 1}.jpg"
            path.write_bytes(image)
            command.append(f"--image={path}")
        done = _run([*command, "-"], prompt)
        _codex_used(done, model)
        if done.returncode or not answer.exists():
            raise ModelError(_ended(done, system))
        return answer.read_text("utf-8")


def _codex_used(done, model, images=0):
    said = None
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            said = event.get("usage") or {}
    if images or said is not None:
        usage.note("codex", model, said, images)


def _chat(name):
    """One whose API is like OpenAI's."""
    _, default, less = KEYED[name]

    def ask(task, prompt, system, images, model):
        content = [{"type": "text", "text": prompt}]
        content += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _b64(i)}} for i in images]
        messages = [{"role": "system", "content": system}] if system else []
        body = {"model": model or default, "messages": [*messages, {"role": "user", "content": content}]}
        body |= less if task in QUICK else {}
        return _post(name, body["model"], "/chat/completions", body, _message, system).get("content") or ""

    return ask


def _message(reply):
    return reply["choices"][0]["message"]


GEMINI_MOST = 7_000_000  # Fly's connector refuses more than 8 MB; this is for the pictures


def _gemini(task, prompt, system, images, model):
    _, default, less = KEYED["gemini"]
    for quality in (60, 35, 15):
        if sum(map(len, images)) * 4 / 3 <= GEMINI_MOST:
            break
        images = [jpeg(Image.open(io.BytesIO(image)), quality) for image in images]
    parts = [{"inlineData": {"mimeType": "image/jpeg", "data": _b64(image)}} for image in images] + [{"text": prompt}]
    body = {"contents": [{"role": "user", "parts": parts}]} | (less if task in QUICK else {})
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    said = _gemini_parts(model or default, body, system)
    return "".join(part["text"] for part in said if "text" in part and not part.get("thought"))


def _gemini_parts(model, body, private, choose=None):
    # Its own API: the one like OpenAI's paints with none of the current models.
    def pick(reply):
        candidate = (reply.get("candidates") or [{}])[0]
        if "parts" not in candidate.get("content", {}):
            raise ValueError(f"no answer: {candidate.get('finishReason') or reply.get('promptFeedback')}")
        parts = candidate["content"]["parts"]
        return choose(parts) if choose else parts

    path = f"/models/{urllib.parse.quote(model.removeprefix('models/'), safe='')}:generateContent"
    return _post("gemini", model, path, body, pick, private, images=1 if choose else 0)


def _post(name, model, path, body, pick, private, images=0):
    """`private`: what it says when it refuses may quote a soul, as with `_ended`. `images`: how many `pick` finds."""
    setting = KEYED[name][0]
    base = store.setting(setting)
    if not base:
        raise ModelError(f"{setting}, the connector's gateway address, is not set")
    try:
        reply = json.loads(paper.call(
            base.rstrip("/") + path, "POST", json.dumps(body).encode(), {"Content-Type": "application/json"}, timeout=TIMEOUT,
        ))
        try:
            picked = pick(reply)
        except Exception:
            usage.note(name, model, _used(reply))
            raise
        usage.note(name, model, _used(reply), images)
        return picked
    except urllib.error.HTTPError as error:
        why = "" if private else f": {error.read(300).decode(errors='replace')}"
        raise ModelError(f"{name} answered {error.code}{why}") from None
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
        raise ModelError(f"{name}: {error!r}") from None


def _used(reply):
    return reply.get("usage") or reply.get("usageMetadata") if isinstance(reply, dict) else None


def _fake(task, prompt, system, images, model):
    return fake.answer(task, prompt)


BACKENDS = {
    "claude": _claude, "codex": _codex, "openrouter": _chat("openrouter"), "openai": _chat("openai"), "gemini": _gemini,
    "deepseek": _chat("deepseek"), "ollama": _chat("ollama"), "fake": _fake,
}


def _b64(data):
    return base64.b64encode(data).decode()


def fence(text):
    """Text from outside, unable to close the tag it is put in."""
    return re.sub(r"<(?=\s*/)", "(", text)


# Steps that may have a model of their own, of the same provider.
ROLES = {"town": "research_model", "soul": "research_model", "plan": "research_model", "judge": "decision_model"}


def think(task, prompt, *, system="", images=()):
    """`task` names the step, for errors and for the fake. A failed call is tried once more."""
    chosen = store.settings()["provider"]
    model = chosen.get(ROLES.get(task)) or chosen.get("model")
    for last in (False, True):
        try:
            with usage.of(task=task):
                answer = BACKENDS[chosen["name"]](task, prompt, system, images, model).strip()
            if answer:
                return answer
            raise ModelError(f"{chosen['name']} gave an empty answer")
        except ModelError as error:
            if last:
                raise ModelError(f"{task}: {error}") from None


def think_json(task, prompt, keys, **more):
    """A JSON object holding at least `keys`."""
    ask = prompt + "\n\nAnswer with one JSON object and nothing else."
    for _ in range(2):
        answer = think(task, ask, **more)
        found = re.search(r"\{.*\}", answer, re.S)
        try:
            value = json.loads(found[0], strict=False)
        except (TypeError, ValueError):
            continue
        if all(key in value for key in keys):
            return value
    raise ModelError(f"{task}: the answer was not JSON with {', '.join(keys)}")


def portrait(description, private=True):
    """PNG bytes, or None if nobody who can paint is chosen."""
    with usage.of(task="portrait"):
        return _portrait(description, private)


def _portrait(description, private):
    name, model = painter()
    if name == "codex":
        return _codex_portrait(description, model)
    if name not in IMAGE_MODELS:
        return None
    model = model or IMAGE_MODELS[name]
    if name == "gemini":
        image = _gemini_parts(model, {
            "contents": [{"role": "user", "parts": [{"text": description}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }, private, lambda parts: [part["inlineData"]["data"] for part in parts if "inlineData" in part and not part.get("thought")][0])
    elif name == "openai":
        body = {"model": model, "prompt": description}
        image = _post(name, model, "/images/generations", body, lambda reply: reply["data"][0]["b64_json"], private, images=1)
    else:
        body = {"model": model, "modalities": ["image", "text"], "messages": [{"role": "user", "content": description}]}
        image = _post(
            name, model, "/chat/completions", body,
            lambda reply: _message(reply)["images"][0]["image_url"]["url"].split(",", 1)[1], private, images=1,
        )
    try:
        image = base64.b64decode(image)
    except (TypeError, ValueError) as error:
        raise ModelError(f"portrait: {error!r}") from None
    return _picture(image)


def painter():
    """Who paints, and the model if one was chosen. Unless somebody was, whoever writes; if they cannot, the one that has a connector."""
    mind, chosen = store.settings()["provider"], store.settings()["portrait"]
    name, model = chosen["provider"] or mind["name"], chosen["model"]
    if not chosen["provider"] and name in ("claude", "deepseek", "ollama"):
        able = [one for one in IMAGE_MODELS if store.setting(KEYED[one][0])]
        name = able[0] if len(able) == 1 else name  # of several, the owner chooses
    if not model and name == "openrouter":
        model = mind.get("image_model")  # its name before others could paint
    if not model and name == mind["name"] == "codex":
        model = mind["model"]
    return name, model


def _picture(image):
    try:
        picture = Image.open(io.BytesIO(image)).convert("RGB")
    except (ValueError, OSError, Image.DecompressionBombError) as error:
        raise ModelError(f"portrait: {error!r}") from None
    picture.thumbnail((800, 800))
    return png(picture)


def _codex_portrait(description, model):
    """Codex leaves the pictures it makes in a folder named after the thread."""
    command = _codex_command(on=("image_generation",)) + ["--json"]
    done = _run([*command, *(["--model", model] if model else []), "-"], description)
    thread = re.search(r'^\{"type":\s*"thread\.started",\s*"thread_id":\s*"([0-9a-f-]{8,64})"', done.stdout, re.M)
    if not thread:
        _codex_used(done, model)
        raise ModelError(_ended(done, description))
    folder = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "generated_images" / thread[1]
    try:
        made = sorted(folder.glob("*.png"), key=lambda path: path.stat().st_mtime)
        _codex_used(done, model, images=1 if made else 0)
        if not made:
            raise ModelError("codex made no picture")
        return _picture(made[-1].read_bytes())
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test():
    """One call that proves the provider answers and can read a picture, and one for each role with a model of its own."""
    from PIL import ImageDraw

    image = Image.new("RGB", (400, 160), "white")
    ImageDraw.Draw(image).text((40, 40), "HEDGEHOG", fill="black", font_size=60)
    try:
        answer = think("test", "What word is in this picture? Answer with the word only.", images=[jpeg(image)])
    except ModelError as error:
        if not re.search("answered (400|404|415|422)", str(error)):
            raise
        think("test", "Answer with the word yes.")  # tells why, if it does not answer at all
        raise ModelError("it answers, but not about a picture, and letters are pictures: choose another model") from None
    if "hedgehog" not in answer.lower():
        raise ModelError(f"it answered, but could not read a picture: {answer[:100]!r}")
    for task, role in (("soul", "research_model"), ("judge", "decision_model")):
        if store.setting(f"provider.{role}"):
            try:
                think(task, "Answer with exactly one of: yes | no")
            except ModelError as error:
                raise ModelError(f"provider.{role}: {error}") from None


def test_portrait():
    if not portrait("A small quiet painting of one red apple on a wooden table. Generate the picture, nothing else.", private=False):
        who = painter()[0]
        raise ModelError("nobody paints: portrait.provider is none" if who == "none" else f"{who} cannot paint: choose who paints in portrait.provider")
