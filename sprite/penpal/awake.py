"""Hold the Sprite awake while work is going on. Does nothing on a machine that is not a Sprite."""

import http.client
import json
import os
import socket
import sys
import threading
from contextlib import contextmanager

SOCKET = "/.sprite/api.sock"


class _Connection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def _call(method, name, body=None):
    connection = _Connection("sprite", timeout=10)
    try:
        connection.request(method, f"/v1/tasks/{name}", body and json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status >= 400 and (method, response.status) != ("DELETE", 404):
            raise OSError(f"the Tasks API answered {response.status}: {response.read(200)!r}")
    finally:
        connection.close()


@contextmanager
def awake(name):
    """A 5-minute task refreshed every minute: it lapses by itself if this process dies."""
    if not os.path.exists(SOCKET):
        yield
        return
    done = threading.Event()

    def beat():
        while True:
            pause = 60
            try:
                _call("PUT", name, {"expire": "5m"})
            except (OSError, http.client.HTTPException) as error:
                pause = 3  # the Tasks API sometimes stalls
                print(f"could not hold the Sprite awake: {error!r}", file=sys.stderr, flush=True)
            if done.wait(pause):
                return

    name = name.lower()  # the only letters the Tasks API takes
    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(15)
        try:
            _call("DELETE", name)
        except (OSError, http.client.HTTPException):
            pass  # it expires on its own
