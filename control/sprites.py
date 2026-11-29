"""A small client for the Sprites API (https://docs.fly.io/sprites/api)."""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

API = "https://api.sprites.dev"


class SpritesError(Exception):
    """The API refused a request, or could not be reached (status 0)."""

    def __init__(self, status, message):
        super().__init__(f"Sprites API error {status}: {message}" if status else message)
        self.status = status


class SpriteDown(SpritesError):
    """The Sprite itself did not answer: it did not start, or is far too slow."""

    def __init__(self, status, message, name):
        super().__init__(status, message)
        self.name = name

    def __str__(self):
        return (
            f"The pen pals' home, the Sprite {self.name}, is not answering. Fly may be unable to start it."
            " Try again in a few minutes. If it stays like this, report it to Fly support."
            f" (Sprites said: {super().__str__()})"
        )


class Result(NamedTuple):
    code: int
    stdout: str
    stderr: str


class Sprites:
    def __init__(self, token, api=API):
        self.token = token
        self.api = api

    def request(self, method, path, query=(), body=None, timeout=60):
        """Send bytes as they are and anything else as JSON. Returns the raw reply."""
        raw = isinstance(body, bytes)
        _, _, kind, *parts = path.split("/")
        inside = parts[0] if kind == "sprites" and len(parts) > 1 else None  # /v1/sprites/NAME/... has to wake the Sprite
        request = urllib.request.Request(
            f"{self.api}{path}?{urllib.parse.urlencode(query)}",
            method=method,
            data=body if raw or body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/octet-stream" if raw else "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            message = error.read().decode(errors="replace")[:500]
            if inside and error.code in (502, 503, 504):
                raise SpriteDown(error.code, message, inside) from None
            raise SpritesError(error.code, message) from None
        except (OSError, http.client.HTTPException) as error:
            if inside and isinstance(error, TimeoutError):
                raise SpriteDown(0, f"no answer in {timeout} seconds", inside) from None
            raise SpritesError(0, f"Could not reach the Sprites API: {error}") from None

    def get(self, name):
        """The Sprite's details, or None if there is no such Sprite."""
        try:
            return json.loads(self.request("GET", f"/v1/sprites/{name}"))
        except SpritesError as error:
            if error.status == 404:
                return None
            raise

    def create(self, name):
        """Create the Sprite. False if there already is one of that name."""
        try:
            self.request("POST", "/v1/sprites", body={"name": name})
        except SpritesError as error:
            if error.status != 409:
                raise
            return False
        return True

    def make_public(self, name):
        self.request("PUT", f"/v1/sprites/{name}", body={"url_settings": {"auth": "public"}})

    def write(self, name, path, data):
        query = {"path": path, "workingDir": "/", "mkdir": "true"}
        self.request("PUT", f"/v1/sprites/{name}/fs/write", query, data)

    def connections(self):
        return json.loads(self.request("GET", "/v1/oauth/connections"))["connections"]

    def connect_key(self, body):
        return json.loads(self.request("POST", "/v1/oauth/connections/api_key", body=body))["connection"]

    def connect_custom(self, body):
        return json.loads(self.request("POST", "/v1/oauth/connections/custom_api", body=body))["connection"]

    def test_custom(self, body):
        """Try a credential without keeping it."""
        return json.loads(self.request("POST", "/v1/oauth/connections/custom_api/test", body=body, timeout=30))["result"]

    def box_sign_in(self):
        """Where to sign in to Box. Coming back from there, to Sprites, makes the connection."""
        return json.loads(self.request("GET", "/v1/oauth/box/authorize"))["authorize_url"]

    def set_policy(self, connection, policy):
        self.request("PUT", f"/v1/oauth/connections/{connection}", body={"access_policy": policy})

    def disconnect(self, connection):
        self.request("DELETE", f"/v1/oauth/connections/{connection}")

    def service(self, name, service, cmd, *args, http_port):
        """Define a service and make sure it is running. Safe to repeat."""
        path = f"/v1/sprites/{name}/services/{service}"
        definition = {"cmd": cmd, "args": args, "needs": [], "http_port": http_port}
        self.request("PUT", path, {"duration": "1s"}, definition)
        # A stopped service stays stopped, and defining it again does not start it.
        if json.loads(self.request("GET", path))["state"]["status"] != "running":
            self.request("POST", f"{path}/start", {"duration": "1s"})

    def checkpoint(self, name, comment):
        """Keep the disk as it is now. The reply is a line of JSON for each step, and the last one says whether it worked."""
        lines = self.request("POST", f"/v1/sprites/{name}/checkpoint", body={"comment": comment}, timeout=300).splitlines()
        last = json.loads(lines[-1]) if lines else {}
        if last.get("type") != "complete":
            raise SpritesError(0, f"The checkpoint did not finish: {last.get('error') or last.get('data')}")
        return last["data"]

    def checkpoints(self, name):
        return json.loads(self.request("GET", f"/v1/sprites/{name}/checkpoints"))

    def drop_checkpoint(self, name, checkpoint):
        self.request("DELETE", f"/v1/sprites/{name}/checkpoints/{checkpoint}")

    def exec(self, name, *argv, stdin=b"", timeout=60):
        """Run a command and wait for it. It must be short: detach anything long."""
        query = [("cmd", arg) for arg in argv] + [("stdin", "true")] * bool(stdin)
        return parse_exec(self.request("POST", f"/v1/sprites/{name}/exec", query, stdin, timeout))


def parse_exec(body):
    """Split an exec reply: chunks marked 1 (stdout) or 2 (stderr), then 3 and the exit code.

    Chunks carry no length, so this relies on commands printing text: a control
    byte below 4 in their output would be read as a marker.
    """
    if len(body) < 2 or body[-2] != 3:
        raise SpritesError(0, "The command was cut off before it finished")
    streams = {1: bytearray(), 2: bytearray()}
    current = streams[1]
    for byte in body[:-2]:
        if byte in streams:
            current = streams[byte]
        else:
            current.append(byte)
    out, err = (bytes(streams[i]).decode(errors="replace") for i in (1, 2))
    return Result(body[-1], out, err)
