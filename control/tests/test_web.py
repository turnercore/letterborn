from concurrent.futures import ThreadPoolExecutor

import pytest

from control.web import create_app

HTTPS = {"base_url": "https://localhost"}


class FakeHome:
    def __init__(self):
        self.current = None
        self.built = 0
        self.calls = []

    def state(self):
        return self.current

    def build(self):
        self.built += 1

    def penpal(self, *args):
        self.calls.append(args)
        return {"town": "<b>Leeuwarden</b>"}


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


def sign_in(client):
    return client.post("/login", data={"password": "correct hörse"}, **HTTPS)


def test_everything_needs_the_password(client, home):
    pages = [("GET", "/"), ("GET", "/welcome"), ("GET", "/home"), ("POST", "/home"), ("POST", "/run")]
    for method, path in pages:
        assert client.open(path, method=method, **HTTPS).location == "/login"
    assert not home.built and not home.calls


@pytest.mark.parametrize("password", ["", "correct horse", "correct hörse "])
def test_a_wrong_password_does_not_sign_in(client, password):
    assert client.post("/login", data={"password": password}, **HTTPS).status_code == 403
    assert client.get("/welcome", **HTTPS).location == "/login"


def test_guesses_at_the_same_time_are_turned_away(client):
    client.application.config["WRONG_PASSWORD_WAIT"] = 1
    with ThreadPoolExecutor() as pool:
        guess = lambda _: client.application.test_client().post("/login", data={"password": "x"}, **HTTPS)
        codes = [reply.status_code for reply in pool.map(guess, range(4))]
    assert sorted(codes) == [403, 429, 429, 429]


def test_forms_on_other_sites_are_refused(client, home):
    sign_in(client)
    for origin, status in (("https://evil.example", 403), ("null", 403), ("https://localhost", 302)):
        assert client.post("/home", headers={"Origin": origin}, **HTTPS).status_code == status
    assert home.built == 1


def test_cookie_is_locked_down(client):
    cookie = sign_in(client).headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_wizard_then_status(client, home):
    sign_in(client)
    assert client.get("/", **HTTPS).location == "/welcome"
    assert b"Make their home" in client.get("/home", **HTTPS).data
    client.post("/home", **HTTPS)
    assert home.built == 1
    home.current = READY | {"installing": True, "version": ""}
    assert client.get("/", **HTTPS).location == "/home"
    assert b"Moving in" in client.get("/home", **HTTPS).data
    home.current = READY
    page = client.get("/", **HTTPS)
    assert b"&lt;b&gt;Leeuwarden" in page.data and page.headers["Cache-Control"] == "no-store"
    client.post("/run", **HTTPS)
    assert home.calls[-1] == ("run", "--force")


def test_sign_out(client):
    sign_in(client)
    client.post("/logout", **HTTPS)
    assert client.get("/welcome", **HTTPS).location == "/login"


def test_missing_secrets_refuse_everything(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("SPRITES_TOKEN", "t")
    client = create_app(FakeHome()).test_client()
    assert client.post("/login", data={"password": ""}, **HTTPS).status_code == 503
