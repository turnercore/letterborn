"""A stand-in for the Sprites API: enough of it to test the client against."""

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "org/id/secret"


class FakeSprites(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.sprites = {}  # name -> {"public", "files", "services", "commands"}
        self.reply = lambda argv: b"\x03\x00"  # what exec answers
        self.exec_status = 200
        self.stdin = None  # of the last command: the query's say, and the body
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, status, body):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        fake = self.server
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qsl(url.query)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.headers["Authorization"] != f"Bearer {TOKEN}":
            return self.answer(401, {"error": "unauthorized"})
        _, _, _, *path = url.path.split("/")  # after /v1/sprites
        if not path:
            name = json.loads(body)["name"]
            if name in fake.sprites:
                return self.answer(409, {"error": "already exists"})
            fake.sprites[name] = {"public": False, "files": {}, "services": {}, "commands": []}
            return self.answer(201, {"name": name})
        sprite = fake.sprites.get(path[0])
        if sprite is None:
            return self.answer(404, {"error": "sprite not found"})
        match self.command, path[1:]:
            case "GET", []:
                auth = "public" if sprite["public"] else "sprite"
                url = f"https://{path[0]}.example"
                return self.answer(200, {"url": url, "url_settings": {"auth": auth}})
            case "PUT", []:
                sprite["public"] = json.loads(body)["url_settings"]["auth"] == "public"
                return self.answer(200, {})
            case "PUT", ["fs", "write"]:
                sprite["files"][dict(query)["path"]] = body
                return self.answer(200, {})
            case "PUT", ["services", service]:
                old = sprite["services"].get(service, {"status": "running"})
                sprite["services"][service] = old | {"definition": json.loads(body)}
                return self.answer(200, {})
            case "GET", ["services", service]:
                status = sprite["services"][service]["status"]
                return self.answer(200, {"state": {"status": status}})
            case "POST", ["services", service, "start"]:
                sprite["services"][service]["status"] = "running"
                return self.answer(200, {})
            case "POST", ["exec"]:
                argv = [value for key, value in query if key == "cmd"]
                sprite["commands"].append(argv)
                fake.stdin = dict(query).get("stdin"), body
                return self.answer(fake.exec_status, fake.reply(argv))
        self.answer(404, {"error": "no such endpoint"})

    do_GET = do_PUT = do_POST = handle_any
