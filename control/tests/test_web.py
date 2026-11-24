import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from control.home import CommandFailed, NotInstalled
from control.sprites import SpriteDown, SpritesError
from control.web import PAGES, create_app

HTTPS = {"base_url": "https://localhost"}


class FakeHome:
    def __init__(self):
        self.current = None
        self.built = 0
        self.calls = []
        self.stdin = None
        self.error = None

    def state(self):
        if self.error:
            raise self.error
        return self.current

    def build(self):
        self.built += 1
        self.current = READY | {"installing": True, "version": ""}

    def penpal(self, *args, stdin=b""):
        self.calls.append(args)
        self.stdin = stdin
        return {"pals": []}


READY = {
    "url": "https://x.example",
    "public": True,
    "version": "dev",
    "installing": False,
    "failed": False,
    "log": "Done",
}


@pytest.fixture
def home():
    return FakeHome()


@pytest.fixture
def client(home, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "correct hörse")
    monkeypatch.setenv("SPRITES_TOKEN", "t")
    app = create_app(home)
    app.config["WRONG_PASSWORD_WAIT"] = 0
    return app.test_client()


def sign_in(client, password="correct hörse"):
    return client.post("/api/login", json={"password": password}, **HTTPS)


def test_everything_needs_the_password(client, home):
    calls = [("GET", path) for path in ("home", "overview", "settings")]
    calls += [("POST", path) for path in ("home", "run", "settings")]
    for method, path in calls:
        reply = client.open(f"/api/{path}", method=method, json={} if method == "POST" else None, **HTTPS)
        assert reply.status_code == 401 and reply.json == {"error": "Please sign in."}
    assert not home.built and not home.calls


@pytest.mark.parametrize("password", ["", "correct horse", "correct hörse ", None, 5, ["correct hörse"]])
def test_a_wrong_password_does_not_sign_in(client, password):
    assert sign_in(client, password).status_code == 403
    assert client.get("/api/home", **HTTPS).status_code == 401


@pytest.mark.parametrize("body", [[], "correct hörse", 5])
def test_a_sign_in_that_is_not_an_object_is_refused(client, body):
    assert client.post("/api/login", json=body, **HTTPS).status_code == 403


def test_guesses_at_the_same_time_are_turned_away(client):
    client.application.config["WRONG_PASSWORD_WAIT"] = 1
    with ThreadPoolExecutor() as pool:
        guess = lambda _: sign_in(client.application.test_client(), "x")
        codes = [reply.status_code for reply in pool.map(guess, range(4))]
    assert sorted(codes) == [403, 429, 429, 429]


def test_other_sites_are_refused(client, home):
    sign_in(client)
    for origin, status in (("https://evil.example", 403), ("null", 403), ("https://localhost", 200)):
        assert client.post("/api/home", headers={"Origin": origin}, **HTTPS).status_code == status
    assert home.built == 1


def test_cookie_is_locked_down(client):
    cookie = sign_in(client).headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_wizard_then_overview(client, home):
    sign_in(client)
    assert client.get("/api/overview", **HTTPS).json["home"] is None
    assert client.post("/api/home", **HTTPS).json["home"]["installing"]
    assert client.get("/api/overview", **HTTPS).json["status"] is None
    assert home.built == 1 and not home.calls
    home.current = READY
    reply = client.get("/api/overview", **HTTPS)
    assert reply.json["status"] == {"pals": []} and reply.headers["Cache-Control"] == "no-store"
    assert home.calls == [("status",)]  # reading starts nothing
    client.post("/api/run", **HTTPS)
    assert home.calls[-1] == ("run", "--force")


def test_settings_travel_on_standard_input(client, home):
    sign_in(client)
    client.get("/api/settings", **HTTPS)
    assert home.calls[-1] == ("settings", "get")
    changes = {"pingen": {"client_secret": "hëmlig"}}
    assert client.post("/api/settings", json=changes, **HTTPS).status_code == 200
    assert home.calls[-1] == ("settings", "set") and json.loads(home.stdin) == changes
    assert client.post("/api/settings", data="x", **HTTPS).status_code == 415


@pytest.mark.parametrize(
    "error, status, words",
    [
        (SpriteDown(502, "failed to start machine", "letterborn"), 503, "the Sprite letterborn, is not answering"),
        (SpritesError(401, "unauthorized"), 502, "token was refused"),
        (CommandFailed("provider.name is not valid"), 502, "provider.name is not valid"),
        (NotInstalled(), 409, "no home yet"),
    ],
)
def test_errors_are_said_in_words(client, home, error, status, words):
    sign_in(client)
    home.error = error
    reply = client.get("/api/overview", **HTTPS)
    assert reply.status_code == status and words in reply.json["error"]


def test_a_status_that_cannot_be_read_still_shows_the_home(client, home, monkeypatch):
    sign_in(client)
    home.current = READY

    def fail(*args):
        raise CommandFailed("no")

    monkeypatch.setattr(home, "penpal", fail)
    reply = client.get("/api/overview", **HTTPS).json
    assert reply["problem"] == "no" and reply["status"] is None and reply["home"]["url"] == READY["url"]


def test_pages_are_the_built_panel_under_a_strict_policy(client, tmp_path):
    (tmp_path / "index.html").write_text("panel")
    client.application.static_folder = tmp_path
    for path in PAGES:
        reply = client.get(path, **HTTPS)
        assert reply.data == b"panel" and reply.headers["Cache-Control"] == "no-store"
        assert "script" not in reply.headers["Content-Security-Policy"]
        assert "default-src 'self'" in reply.headers["Content-Security-Policy"]
    assert client.get("/nowhere", **HTTPS).status_code == 404


def test_sign_out(client):
    sign_in(client)
    client.post("/api/logout", **HTTPS)
    assert client.get("/api/home", **HTTPS).status_code == 401


def test_missing_secrets_refuse_everything(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("SPRITES_TOKEN", "t")
    client = create_app(FakeHome()).test_client()
    assert sign_in(client, "").status_code == 503
