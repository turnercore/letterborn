"""Where things live on disk: paths, atomic writes, locks and the owner's settings."""

import fcntl
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

MASK = "********"


def data():
    return Path(os.environ.get("PENPAL_DATA", "/data"))


def make_tree():
    for name in ("penpals", "candidates", "archive", "unsorted", "inbox", "outbox", "public", "runs", "births", "cache", "locks"):
        (data() / name).mkdir(parents=True, exist_ok=True)
    config = data() / "config"
    config.mkdir(mode=0o700, exist_ok=True)
    config.chmod(0o700)


def now():
    return datetime.now(timezone.utc)


def stamp():
    return now().isoformat(timespec="seconds")


def new_id():
    return f"{now():%Y%m%dT%H%M%S%f}-{os.urandom(2).hex()}"


def write(path, content, mode=0o644):
    """Replace a file in one step, so a run killed half way never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.{os.getpid()}.partial")
    with open(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(partial, path)


def write_json(path, value, mode=0o644):
    write(path, json.dumps(value, indent=1, ensure_ascii=False) + "\n", mode)


def read(path, default=""):
    try:
        return Path(path).read_text("utf-8")
    except FileNotFoundError:
        return default


def read_json(path, default=None):
    text = read(path, None)
    return default if text is None else json.loads(text)


class Locked(Exception):
    pass


def lock(path, wait=1.0):
    """An open file holding the lock. The kernel drops it when the last holder exits, however it exits."""
    file = open(path, "a")
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                if os.path.samestat(os.stat(path), os.fstat(file.fileno())):
                    return file
            except FileNotFoundError:  # archived while this waited
                file.close()
                raise
            file.close()
            file = open(path, "a")
        except BlockingIOError:
            if time.monotonic() >= deadline:
                file.close()
                raise Locked(str(path)) from None
            time.sleep(0.1)


def is_locked(path):
    try:
        lock(path, wait=0).close()
        return False
    except FileNotFoundError:
        return False
    except Locked:
        return True


@contextmanager
def locked(path, wait=1.0):
    file = lock(path, wait)
    try:
        yield
    finally:
        file.close()


# Settings: one mode-600 file outside every pen pal's folder.

PROVIDERS = ("claude", "codex", "openrouter", "openai", "gemini", "deepseek", "ollama", "fake")
PAINTERS = ("codex", "openrouter", "openai", "gemini")
GATEWAY = "https://api.sprites.dev/v1/gateway/"


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 500 and value.isprintable()


def _email(value):
    return _text(value) and bool(re.fullmatch(r"[^@\s<>\",;]+@[^@\s<>\",;]+\.[^@\s<>\",;]+", value))


def _address(value):
    return isinstance(value, list) and 2 <= len(value) <= 6 and all(_text(line) for line in value)


def _gateway(value):
    return _text(value) and value.startswith(GATEWAY)


def _or_empty(valid):
    return lambda value: value == "" or valid(value)


SETTINGS = {
    "owner.name": _text,
    "owner.email": _email,
    "owner.postal_address": _address,
    "agentmail.connector": _gateway,
    "agentmail.inbox": _email,
    "exa.connector": _gateway,
    "typesafe.connector": _gateway,
    "pinecone.connector": _gateway,
    "box.connector": _gateway,
    "provider.name": lambda value: value in PROVIDERS,
    "provider.model": _or_empty(_text),
    "provider.research_model": _or_empty(_text),
    "provider.decision_model": _or_empty(_text),
    "provider.base_url": _gateway,
    "provider.image_model": _text,
    "openai.connector": _or_empty(_gateway),
    "gemini.connector": _or_empty(_gateway),
    "deepseek.connector": _or_empty(_gateway),
    "ollama.connector": _or_empty(_gateway),
    "portrait.provider": _or_empty(lambda value: value in (*PAINTERS, "none")),
    "portrait.model": _or_empty(_text),
    "paper.enabled": lambda value: isinstance(value, bool),
    "paper.colour": lambda value: isinstance(value, bool),
    "paper.auto_send": lambda value: isinstance(value, bool),
    "paper.monthly_cap": lambda value: type(value) is int and 0 <= value <= 100,
    "proactive.enabled": lambda value: isinstance(value, bool),
    "proactive.min_days": lambda value: type(value) is int and 3 <= value <= 30,
    "proactive.allow_paper": lambda value: isinstance(value, bool),
    "house.open_letters": lambda value: isinstance(value, bool),
    "house.open_letters_daily_cap": lambda value: type(value) is int and 1 <= value <= 200,
    "house.open_letters_url": lambda value: value == "" or _text(value) and bool(re.fullmatch(r"https://[\w.-]+(:\d+)?", value)),
    "house.penpals_write_each_other": lambda value: isinstance(value, bool),
    "letters.max_pages": lambda value: type(value) is int and 1 <= value <= 4,
    "pingen.client_id": _text,
    "pingen.client_secret": _text,
    "dropscan.scanbox": _text,
    "dropscan.connector": _gateway,
}
SECRET = ("pingen.client_secret",)
DEFAULTS = {
    "provider": {"name": "claude", "model": "", "research_model": "", "decision_model": ""}, "portrait": {"provider": "", "model": ""},
    "openai": {"connector": ""}, "gemini": {"connector": ""}, "deepseek": {"connector": ""}, "ollama": {"connector": ""}, "letters": {"max_pages": 2},
    "paper": {"enabled": False, "colour": False, "monthly_cap": 8, "auto_send": False},
    "proactive": {"enabled": True, "min_days": 7, "allow_paper": False},
    "house": {
        "penpals_write_each_other": False, "open_letters": False, "open_letters_daily_cap": 20, "open_letters_url": "",
    },
}


def _settings_path():
    return data() / "config" / "settings.json"


def settings():
    saved = read_json(_settings_path(), {})
    return {name: DEFAULTS.get(name, {}) | saved.get(name, {}) for name in {**DEFAULTS, **saved}}


def setting(name, default=None):
    section, key = name.split(".")
    return settings().get(section, {}).get(key, default)


def masked_settings():
    found = settings()
    for name in SECRET:
        section, key = name.split(".")
        if found.get(section, {}).get(key):
            found[section][key] = MASK
    return found


def change_settings(changes):
    """Merge {"section": {"key": value}} into the settings. null removes a key; a masked secret is left alone."""
    if not isinstance(changes, dict) or not all(isinstance(part, dict) for part in changes.values()):
        raise ValueError('settings must look like {"section": {"key": value}}')
    with locked(data() / "locks" / "settings", wait=10):
        saved = read_json(_settings_path(), {})
        for section, part in changes.items():
            for key, value in part.items():
                name = f"{section}.{key}"
                if name not in SETTINGS:
                    raise ValueError(f"unknown setting {name}")
                if name in SECRET and value == MASK:
                    continue
                if value is None:
                    saved.get(section, {}).pop(key, None)
                elif not SETTINGS[name](value):
                    raise ValueError(f"{name} is not valid")
                else:
                    saved.setdefault(section, {})[key] = value
        write_json(_settings_path(), saved, 0o600)


def scrub(text):
    """Take the owner's private settings out of text bound for a log."""
    found = settings()
    owner = found.get("owner", {})
    private = [owner.get("email"), *owner.get("postal_address", []), *found.get("pingen", {}).values()]
    for value in sorted(filter(None, private), key=len, reverse=True):
        text = re.sub(re.escape(value), "[private]", text, flags=re.I)
    return text
