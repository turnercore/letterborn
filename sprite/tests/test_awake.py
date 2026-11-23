import socketserver
import threading
from http.server import BaseHTTPRequestHandler

from penpal import awake


def test_the_sprite_is_held_and_let_go(tmp_path, monkeypatch):
    calls, held = [], threading.Event()

    class Tasks(BaseHTTPRequestHandler):
        def do_PUT(self):
            calls.append((self.command, self.path, self.rfile.read(int(self.headers.get("Content-Length", 0)))))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
            held.set()

        do_DELETE = do_PUT

        def log_message(self, *_):
            pass

        def address_string(self):
            return ""

    monkeypatch.setattr(awake, "SOCKET", str(tmp_path / "s"))
    with socketserver.ThreadingUnixStreamServer(awake.SOCKET, Tasks) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with awake.awake("20261123T2036-Run-1"):
            assert held.wait(5)
        server.shutdown()
    assert calls == [("PUT", "/v1/tasks/20261123t2036-run-1", b'{"expire": "5m"}'), ("DELETE", "/v1/tasks/20261123t2036-run-1", b"")]


def test_elsewhere_it_does_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(awake, "SOCKET", str(tmp_path / "none"))
    with awake.awake("run-1"):
        pass
