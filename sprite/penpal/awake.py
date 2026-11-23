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
        if response.status >= 400 and response.status != 404:
            raise OSError(f"the Tasks API answered {response.status}")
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
            try:
                _call("PUT", name, {"expire": "5m"})
            except OSError as error:
                print(f"could not hold the Sprite awake: {error}", file=sys.stderr, flush=True)
            if done.wait(60):
                return

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(15)
        try:
            _call("DELETE", name)
        except OSError:
            pass  # it expires on its own
