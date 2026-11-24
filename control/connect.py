"""Connectors: a key kept in the Fly organisation and lent to this app's Sprite, which never sees it.

https://docs.fly.io/sprites/concepts/connectors. The gateway matches allowed endpoints against the decoded path.
"""

import contextlib
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

from .sprites import SpritesError

GATEWAY = "https://api.sprites.dev/v1/gateway"
PINECONE = "https://api.pinecone.io"
OPENROUTER = "https://openrouter.ai/api/v1/key"
OLLAMA = "https://ollama.com/v1/chat/completions"
PINGEN = "https://identity.pingen.com/auth/access-tokens"

# One call through the gateway, which answers only to the Sprite. Prints the status, then the reply.
CALL = """
curl -sS -m 15 -X "$1" -H "Content-Type: application/json" -w '\\n%{http_code}' --data-binary @- "$2"
"""
READ = """
curl -sS -m 15 -w '\\n%{http_code}' "$1"
"""


class Refused(Exception):
    """What the owner gave cannot be used, and why."""


# One change of the connections at a time, so that none removes what another has just connected.
CHANGING = threading.Lock()


class Service(NamedTuple):
    name: str
    setting: str  # where the Sprite looks for the gateway address
    endpoints: tuple[str, ...]
    test: str  # the path to call
    body: dict | None = None  # posted, if there is one
    tail: str = ""  # the Sprite's settings want this after the address
    base: str = ""  # of an API that takes a bearer token and that Fly's own connector, if any, does not open far enough
    costs: bool = False  # what the Sprite may call there costs money, so the key is tried on something else


SERVICES = {
    "openrouter": Service("OpenRouter", "provider.base_url", ("/v1/chat/completions",), "", tail="/v1", costs=True),
    # Fly's own OpenAI does not paint. The path to call is a free one, which the Sprite itself may not.
    "openai": Service(
        "OpenAI", "openai.connector", ("/chat/completions", "/images/generations"), "/models",
        base="https://api.openai.com/v1", costs=True,
    ),
    "gemini": Service("Gemini", "gemini.connector", ("/v1beta/models", "/v1beta/models/*"), "/v1beta/models", tail="/v1beta"),
    "deepseek": Service(
        "DeepSeek", "deepseek.connector", ("/chat/completions",), "/models", base="https://api.deepseek.com/v1", costs=True,
    ),
    # Its list of models is open to anyone, so the key itself is tried before.
    "ollama": Service(
        "Ollama", "ollama.connector", ("/v1/chat/completions", "/v1/models"), "/v1/models", tail="/v1",
    ),
    "agentmail": Service("AgentMail", "agentmail.connector", ("/v0/auth/me",), "/v0/auth/me"),
    "exa": Service("Exa", "exa.connector", ("/search", "/contents"), "/search", {"query": "town news", "numResults": 1}),
    "typesafe": Service(
        "TypeSafeAI", "typesafe.connector", ("/v1/systemone",), "/v1/systemone",
        {"model": "jev-latest", "state": "It is raining.",
         "questions": {"wet": {"type": "noul", "instructions": "Is it wet outside?"}}},
    ),
    "pinecone": Service(
        "Pinecone", "pinecone.connector", ("/indexes/letterborn", "/indexes/letterborn/*"), "/indexes/letterborn",
    ),
    "dropscan": Service(
        "Dropscan", "dropscan.connector", ("/mailings", "/mailings/*"), "/mailings", base="https://api.dropscan.de/v1",
    ),
}

# Signed in to instead of given a key. Nothing in Box is ever removed or changed, and these are all the paths in use.
BOX = Service(
    "Box", "box.connector", ("/2.0/folders", "/2.0/folders/*", "/2.0/files/*", "/upload/files/content"),
    "/2.0/folders/0/items?limit=1",
)


@contextlib.contextmanager
def alone():
    if not CHANGING.acquire(blocking=False):
        raise Refused("Something else is being connected. Try again in a moment.")
    try:
        yield
    finally:
        CHANGING.release()


def connect(home, service, key, scanbox=None):
    """Keep the key in a connector only this home may use, try it from the home, and save its address there."""
    with alone():
        return replace(home, service, key, scanbox)


def replace(home, service, key, scanbox):
    chosen = SERVICES[service]
    settings = home.penpal("settings", "get")
    if service == "pinecone":
        make_index(key)
    elif service == "openrouter":
        check_key("OpenRouter", OPENROUTER, key)
    elif service == "ollama":
        check_key("Ollama", OLLAMA, key, b"{}")
    connection = make(home, service, chosen, key, scanbox)
    try:
        address = f"{GATEWAY}/{connection['provider']}/{connection['id']}"
        changes = change(chosen.setting, address + chosen.tail)
        if chosen.costs:
            pass
        elif service == "agentmail":
            changes["agentmail"]["inbox"] = limit_to_inbox(home, connection, address)
        elif service == "dropscan":
            changes["dropscan"]["scanbox"] = scanbox
            try_out(home, chosen, address + test_path(chosen, scanbox))
        else:
            try_out(home, chosen, address + chosen.test)
    except Exception:
        if connection["new"]:
            home.sprites.disconnect(connection["id"])
        raise
    # If this fails it may have been saved all the same, so the connector stays. Trying again picks it up.
    saved = home.penpal("settings", "set", stdin=json.dumps(changes).encode())
    forget(home, settings, chosen, connection["id"])
    return saved


def test_path(chosen, scanbox):
    return chosen.test + ("?" + urllib.parse.urlencode({"scanbox_id": scanbox}) if scanbox else "")


def change(setting, value):
    section, key = setting.split(".")
    return {section: {key: value}}


def make(home, service, chosen, key, scanbox):
    """The connection. The same key always gives the same one, with the access it already had.

    shortcut: Fly matches names by how they start, so letterborn-2 may use what letterborn may. A label on the
    Sprite would tell them apart; worth it once somebody runs two apps that must not trust each other in one organisation.
    """
    policy = {"name_prefix": home.name, "allowed_endpoints": list(chosen.endpoints)}
    before = {known["id"] for known in home.sprites.connections()}
    try:
        if chosen.base:
            body = {
                "name": f"{home.name} {chosen.name}", "base_api_url": chosen.base, "access_token": key,
                "auth_method": "header", "auth_header_prefix": "Bearer", "access_policy": policy,
                "test_url": chosen.base + test_path(chosen, scanbox),
            }
            # Its name is taken by the one before, whose token this one would overwrite.
            if home.sprites.test_custom(body).get("status") != "ok":
                raise Refused(f"{chosen.name} did not accept that {'token and scanbox number' if scanbox else 'key'}.")
            connection = home.sprites.connect_custom(body)
        else:
            connection = home.sprites.connect_key({"provider": service, "api_key": key, "access_policy": policy})
    except SpritesError as error:
        if error.status == 403:
            raise Refused("This app's Sprites token may not make connectors. Make a full-access one at sprites.dev/account,"
                          " and run the install command again with it.") from None
        if error.status in (400, 422):
            raise Refused(f"{chosen.name} did not accept that key.") from None
        raise SpritesError(error.status, "The connector could not be made.") from None  # what they said may repeat the key
    connection["new"] = connection["id"] not in before
    has = connection.get("access_policy") or {}
    if not connection["new"] and has.get("name_prefix") != home.name:
        raise Refused(f"That key is already in a connector, and {home.name} may not use it. Make a new key for this app.")
    # Put right what an older version may have set. AgentMail's access depends on its inbox, and may be in use now.
    if not connection["new"] and service != "agentmail":
        home.sprites.set_policy(connection["id"], policy)
    return connection


def limit_to_inbox(home, connection, address):
    """Read the inbox from its key, and lend the Sprite that inbox and nothing else."""
    found = json.loads(try_out(home, SERVICES["agentmail"], f"{address}/v0/auth/me"))
    inbox = found.get("inbox_id") or ""
    if not re.fullmatch(r"[^@\s/*]+@[^@\s/*]+", inbox):  # it becomes a path that may end in *
        raise Refused("That key opens the whole AgentMail account. Open the inbox there and make a key inside it,"
                      " so that it can do nothing else.")
    home.sprites.set_policy(connection["id"], {
        "name_prefix": home.name, "allowed_endpoints": ["/v0/auth/me", f"/v0/inboxes/{inbox}/*"],
    })
    return inbox


def try_out(home, chosen, url):
    """Call it from inside the Sprite, as the pen pals will."""
    if chosen.body is None:
        output = home.check(READ, url)
    else:
        output = home.check(CALL, "POST", url, stdin=json.dumps(chosen.body).encode())
    body, _, status = output.rpartition("\n")
    if status != "200":
        # Not its own words, which may repeat the key.
        raise Refused(f"{chosen.name} answered with error {status} when it was tried. Check its account, and the key if you gave one.")
    return body


def check_key(name, url, key, body=None):
    """Try the pasted key itself. A body that asks for nothing is refused, but only after the key."""
    request = urllib.request.Request(url, body, {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Refused(f"{name} did not accept that key.") from None
        if not body or error.code not in (400, 404, 422):
            raise Refused(f"{name} answered with error {error.code}. Try again.") from None
    except (OSError, ValueError):
        raise Refused(f"{name} could not be reached. Try again.") from None


def make_index(key):
    """Pinecone's connector may not make an index, so this does, with the pasted key."""
    body = {"name": "letterborn", "cloud": "aws", "region": "us-east-1",
            "embed": {"model": "multilingual-e5-large", "field_map": {"text": "text"}}}
    request = urllib.request.Request(
        f"{PINECONE}/indexes/create-for-model", json.dumps(body).encode(),
        {"Api-Key": key, "Content-Type": "application/json", "X-Pinecone-API-Version": "2025-10"},
    )
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Refused("Pinecone did not accept that key.") from None
        if error.code != 409:  # 409: it is there already
            raise Refused(f"Pinecone could not make the index (error {error.code}).") from None
    except (OSError, ValueError):
        raise Refused("Pinecone could not be reached. Try again.") from None


def forget(home, settings, chosen, kept):
    """Drop the connector this one replaces, if this app made it."""
    section, key = chosen.setting.split(".")
    old = settings.get(section, {}).get(key) or ""
    for known in home.sprites.connections():
        ours = (known.get("access_policy") or {}).get("name_prefix") == home.name
        if known["id"] != kept and ours and f"/{known['id']}/" in f"{old}/":
            home.sprites.disconnect(known["id"])


def boxes(home):
    """{id: when it last changed} of the Box connections there are."""
    return {known["id"]: known["updated_at"] for known in home.sprites.connections() if known["provider"] == "box"}


def take_box(home, before):
    """Take the Box connection made by signing in since `before`, limit it to this home, try it and save its address.

    Signing in happens at Sprites and leaves a connection nobody may use. Others' connections are never touched.
    shortcut: a sign-in by another app of the organisation in these same minutes looks like ours, if ours was never
    finished. A callback of our own would tell them apart, once Sprites takes one for Box.
    """
    with alone():
        settings = home.penpal("settings", "get")
        made = [
            known for known in home.sprites.connections()
            if known["provider"] == "box" and before.get(known["id"]) != known["updated_at"]
            and only_for(known.get("access_policy") or {}, home.name)
        ]
        if not made:
            raise Refused("There is no new Box connection yet. Finish signing in first. If you have, another app in this"
                          " Fly organisation uses that Box account: sign in with one kept for this app.")
        if len(made) > 1:
            raise Refused("More than one Box connection has come at once, and there is no telling which is yours."
                          " Cancel, and sign in to Box again.")
        [connection] = made
        address = f"{GATEWAY}/box/{connection['id']}"
        try:
            home.sprites.set_policy(connection["id"], {"name_prefix": home.name, "allowed_endpoints": list(BOX.endpoints)})
            try_out(home, BOX, address + BOX.test)
        except Refused:  # after anything else it stays, limited, and trying again picks it up
            if connection["id"] not in before:
                home.sprites.disconnect(connection["id"])
            raise
        saved = home.penpal("settings", "set", stdin=json.dumps(change(BOX.setting, address)).encode())
        forget(home, settings, BOX, connection["id"])
        return saved


def only_for(policy, name):
    """Nobody may use it yet, or only this home may."""
    return not any(policy.get(way) for way in ("name_prefix", "sprite_labels", "allow_all")) or policy.get("name_prefix") == name


def check_pingen(client_id, client_secret):
    """Sign in to Pingen once, to know that the credentials are right: https://api.pingen.com/documentation"""
    body = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}
    try:
        urllib.request.urlopen(PINGEN, urllib.parse.urlencode(body).encode(), timeout=15).close()
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403):
            raise Refused("Pingen did not accept those credentials.") from None
        raise Refused(f"Pingen answered with error {error.code}. Try again.") from None
    except OSError:
        raise Refused("Pingen could not be reached. Try again.") from None
