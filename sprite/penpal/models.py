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
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

from . import fake, store

TIMEOUT = 600
OPENROUTER_MODEL = "~anthropic/claude-sonnet-latest"
OPENROUTER_IMAGE_MODEL = "google/gemini-3.1-flash-image"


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
    return f"{done.args[0]} ended with code {done.returncode}" + ("" if system else f": {done.stderr[-300:]}")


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
            "--output-last-message", str(answer), "-c", f"developer_instructions={json.dumps(system)}",
        ]
        if model:
            command += ["--model", model]
        for i, image in enumerate(images):
            path = Path(folder) / f"page-{i + 1}.jpg"
            path.write_bytes(image)
            command.append(f"--image={path}")
        done = _run([*command, "-"], prompt)
        if done.returncode or not answer.exists():
            raise ModelError(_ended(done, system))
        return answer.read_text("utf-8")


def _openrouter(task, prompt, system, images, model):
    content = [{"type": "text", "text": prompt}]
    content += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _b64(i)}} for i in images]
    messages = [{"role": "system", "content": system}] if system else []
    reply = _openrouter_call({
        "model": model or OPENROUTER_MODEL, "messages": [*messages, {"role": "user", "content": content}],
    })
    return reply.get("content") or ""


def _openrouter_call(body):
    """Through the Sprites gateway, which adds the key."""
    base = store.setting("provider.base_url")
    if not base:
        raise ModelError("provider.base_url, the OpenRouter connector's gateway address, is not set")
    request = urllib.request.Request(
        base.rstrip("/") + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.load(response)["choices"][0]["message"]
    except urllib.error.HTTPError as error:
        raise ModelError(f"openrouter answered {error.code}: {error.read(300).decode(errors='replace')}") from None
    except (OSError, ValueError, LookupError, TypeError) as error:
        raise ModelError(f"openrouter: {error!r}") from None


def _fake(task, prompt, system, images, model):
    return fake.answer(task, prompt)


BACKENDS = {"claude": _claude, "codex": _codex, "openrouter": _openrouter, "fake": _fake}


def _b64(data):
    return base64.b64encode(data).decode()


def fence(text):
    """Text from outside, unable to close the tag it is put in."""
    return re.sub(r"<(?=\s*/)", "(", text)


def think(task, prompt, *, system="", images=()):
    """`task` names the step, for errors and for the fake. A failed call is tried once more."""
    chosen = store.settings()["provider"]
    for last in (False, True):
        try:
            answer = BACKENDS[chosen["name"]](task, prompt, system, images, chosen.get("model")).strip()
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


def portrait(description):
    """PNG bytes, or None if the provider cannot make images."""
    chosen = store.settings()["provider"]
    if chosen["name"] == "codex":
        return _codex_portrait(description, chosen.get("model"))
    if chosen["name"] != "openrouter":
        return None
    reply = _openrouter_call({
        "model": chosen.get("image_model") or OPENROUTER_IMAGE_MODEL, "modalities": ["image", "text"],
        "messages": [{"role": "user", "content": description}],
    })
    try:
        image = base64.b64decode(reply["images"][0]["image_url"]["url"].split(",", 1)[1])
    except (LookupError, TypeError, ValueError) as error:
        raise ModelError(f"portrait: {error!r}") from None
    return _picture(image)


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
        raise ModelError(_ended(done, description))
    folder = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "generated_images" / thread[1]
    try:
        made = sorted(folder.glob("*.png"), key=lambda path: path.stat().st_mtime)
        if not made:
            raise ModelError("codex made no picture")
        return _picture(made[-1].read_bytes())
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test():
    """One call that proves the provider answers and can read a picture."""
    from PIL import ImageDraw

    image = Image.new("RGB", (400, 160), "white")
    ImageDraw.Draw(image).text((40, 40), "HEDGEHOG", fill="black", font_size=60)
    answer = think("test", "What word is in this picture? Answer with the word only.", images=[jpeg(image)])
    if "hedgehog" not in answer.lower():
        raise ModelError(f"it answered, but could not read a picture: {answer[:100]!r}")
