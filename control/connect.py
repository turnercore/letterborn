"""Connectors: a key kept in the Fly organisation and lent to this app's Sprite, which never sees it.

https://docs.fly.io/sprites/concepts/connectors. The gateway matches allowed endpoints against the decoded path.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

from .sprites import SpritesError

GATEWAY = "https://api.sprites.dev/v1/gateway"
DROPSCAN = "https://api.dropscan.de/v1"
PINECONE = "https://api.pinecone.io"
PINGEN = "https://identity.pingen.com/auth/access-tokens"

# One call through the gateway, which answers only to the Sprite. Prints the status, then the reply.
CALL = """
curl -sS -m 45 -X "$1" -H "Content-Type: application/json" -w '\\n%{http_code}' --data-binary @- "$2"
"""
READ = """
curl -sS -m 45 -w '\\n%{http_code}' "$1"
"""


class Refused(Exception):
    """What the owner gave cannot be used, and why."""


class Service(NamedTuple):
    name: str
    setting: str  # where the Sprite looks for the gateway address
    endpoints: tuple[str, ...]
    test: str  # the path to call
    body: dict | None = None  # posted, if there is one
    tail: str = ""  # the Sprite's settings want this after the address


SERVICES = {
    "openrouter": Service("OpenRouter", "provider.base_url", ("/v1/chat/completions",), "/v1/chat/completions", None, "/v1"),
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
    "dropscan": Service("Dropscan", "dropscan.connector", ("/mailings", "/mailings/*"), "/mailings"),
}


def connect(home, service, key, scanbox=None):
    """Keep the key in a connector only this home may use, try it from the home, and save its address there."""
    chosen = SERVICES[service]
    settings = home.penpal("settings", "get")
    if service == "pinecone":
        make_index(key)
    connection = make(home, service, chosen, key)
    try:
        address = f"{GATEWAY}/{connection['provider']}/{connection['id']}"
        changes = change(chosen.setting, address + chosen.tail)
        if service == "openrouter":
            pass  # its one endpoint costs money; "provider test" is the test
        elif service == "agentmail":
            changes["agentmail"]["inbox"] = limit_to_inbox(home, connection, address)
        elif service == "dropscan":
            changes["dropscan"]["scanbox"] = scanbox
            try_out(home, chosen, f"{address}/mailings?" + urllib.parse.urlencode({"scanbox_id": scanbox}))
        else:
            try_out(home, chosen, address + chosen.test)
        saved = home.penpal("settings", "set", stdin=json.dumps(changes).encode())
    except Exception:
        if connection["new"]:
            home.sprites.disconnect(connection["id"])
        raise
    forget(home, settings, chosen, connection["id"])
    return saved


def change(setting, value):
    section, key = setting.split(".")
    return {section: {key: value}}


def make(home, service, chosen, key):
    """The connection. The same key always gives the same one, with the access it already had."""
    policy = {"name_prefix": home.name, "allowed_endpoints": list(chosen.endpoints)}
    before = {known["id"] for known in home.sprites.connections()}
    try:
        if service == "dropscan":
            connection = home.sprites.connect_custom({
                "name": f"{home.name} Dropscan", "base_api_url": DROPSCAN, "access_token": key,
                "auth_method": "header", "auth_header_prefix": "Bearer", "access_policy": policy,
            })
        else:
            connection = home.sprites.connect_key({"provider": service, "api_key": key, "access_policy": policy})
    except SpritesError as error:
        if error.status == 403:
            raise Refused("This app's Sprites token may not make connectors. Make a full-access one at sprites.dev/account,"
                          " and run the install command again with it.") from None
        if error.status in (400, 422):
            raise Refused(f"{chosen.name} did not accept that key.") from None
        raise
    connection["new"] = connection["id"] not in before
    has = connection.get("access_policy") or {}
    prefix = has.get("name_prefix")
    if not connection["new"] and not (prefix and home.name.startswith(prefix)):
        raise Refused(f"That key is already in a connector, and {home.name} may not use it. Make a new key for this app.")
    if not connection["new"] and prefix == home.name:  # ours, so put right what an older version may have set
        home.sprites.set_policy(connection["id"], policy)
    return connection


def limit_to_inbox(home, connection, address):
    """Read the inbox from its key, and lend the Sprite that inbox and nothing else."""
    found = json.loads(try_out(home, SERVICES["agentmail"], f"{address}/v0/auth/me"))
    inbox = found.get("inbox_id") or ""
    if not re.fullmatch(r"[^@\s/*]+@[^@\s/*]+", inbox):  # it becomes a path that may end in *
        raise Refused("That key opens the whole AgentMail account. Open the inbox there and make a key inside it,"
                      " so that it can do nothing else.")
    if connection["new"] or connection["access_policy"].get("name_prefix") == home.name:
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
        raise Refused(f"{chosen.name} answered {status} when it was tried: {body.strip()[:300]}")
    return body


def make_index(key):
    """Pinecone's connector may not make an index, so this does, with the pasted key."""
    body = {"name": "letterborn", "cloud": "aws", "region": "us-east-1",
            "embed": {"model": "multilingual-e5-large", "field_map": {"text": "text"}}}
    request = urllib.request.Request(
        f"{PINECONE}/indexes/create-for-model", json.dumps(body).encode(),
        {"Api-Key": key, "Content-Type": "application/json", "X-Pinecone-API-Version": "2025-10"},
    )
    try:
        urllib.request.urlopen(request, timeout=45).close()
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


def check_pingen(client_id, client_secret):
    """Sign in to Pingen once, to know that the credentials are right: https://api.pingen.com/documentation"""
    body = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}
    try:
        urllib.request.urlopen(PINGEN, urllib.parse.urlencode(body).encode(), timeout=30).close()
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403):
            raise Refused("Pingen did not accept those credentials.") from None
        raise Refused(f"Pingen answered with error {error.code}. Try again.") from None
    except OSError:
        raise Refused("Pingen could not be reached. Try again.") from None
