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
            raise SpritesError(error.code, error.read().decode(errors="replace")[:500]) from None
        except (OSError, http.client.HTTPException) as error:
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

    def service(self, name, service, cmd, *args, http_port):
        """Define a service and make sure it is running. Safe to repeat."""
        path = f"/v1/sprites/{name}/services/{service}"
        definition = {"cmd": cmd, "args": args, "needs": [], "http_port": http_port}
        self.request("PUT", path, {"duration": "1s"}, definition)
        # A stopped service stays stopped, and defining it again does not start it.
        if json.loads(self.request("GET", path))["state"]["status"] != "running":
            self.request("POST", f"{path}/start", {"duration": "1s"})

    def exec(self, name, *argv, timeout=60):
        """Run a command and wait for it. It must be short: detach anything long."""
        query = [("cmd", arg) for arg in argv]
        return parse_exec(self.request("POST", f"/v1/sprites/{name}/exec", query, b"", timeout))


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
