import json
import re
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from control import web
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

    def penpal(self, *args, stdin=b"", timeout=60):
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
    rules = [rule for rule in client.application.url_map.iter_rules() if rule.rule.startswith("/api/")]
    calls = [
        (method, re.sub("<any.*?>", "release", re.sub("<(?!any).*?>", "x", rule.rule.removeprefix("/api/"))))
        for rule in rules for method in rule.methods & {"GET", "POST"}
        if rule.endpoint not in ("login", "logout")
    ]
    assert len(calls) > 20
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
    client.post("/api/run", json={}, **HTTPS)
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
    "path, body, command",
    [
        ("run", {}, ("run", "--force")),
        ("run", {"only": "post"}, ("run", "--force", "--only", "post")),
        ("run", {"only": "diary"}, ("run", "--force", "--only", "diary")),
        ("candidates", {"place": {"id": 5}}, ("pal", "candidate", "--place=5")),
        ("candidates", {"place": None, "portrait": False}, ("pal", "candidate", "--random", "--no-portrait")),
        ("candidates", {}, ("pal", "candidate", "--random")),
        ("place", {}, ("place", "--random")),
        ("candidates/ab/pick", {}, ("pal", "create", "--candidate=ab")),
        ("place", {"id": 5}, ("place", "--place=5")),
        ("paper/test", {}, ("paper", "test")),
        ("post/begin", {}, ("post", "begin")),
        ("owner/confirm", {"code": " --x "}, ("owner", "confirm", "--", "--x")),
    ],
)
def test_the_wizard_runs_commands(client, home, path, body, command):
    sign_in(client)
    assert client.post(f"/api/{path}", json=body, **HTTPS).status_code == 200
    assert home.calls == [command]


@pytest.mark.parametrize("only", ["all", "--wait", ["post"], 1])
def test_only_known_parts_of_a_run_are_started(client, home, only):
    sign_in(client)
    assert client.post("/api/run", json={"only": only}, **HTTPS).status_code == 400
    assert not home.calls


@pytest.mark.parametrize("bad", [[], "x", 5, {"id": "--random"}, {"lat": 1}])
def test_what_is_no_place_starts_nothing(client, home, bad):
    sign_in(client)
    for path, body in (("place", bad), ("candidates", {"place": bad or "x"}), ("candidates", [bad])):
        assert client.post(f"/api/{path}", json=body, **HTTPS).status_code == 400
    assert not home.calls


def test_a_person_who_is_gone_is_told_from_a_home_that_is_away(client, home, monkeypatch):
    sign_in(client)
    for error, status in ((CommandFailed("there is no such candidate"), 404), (SpritesError(0, "away"), 502), (SpriteDown(502, "", "x"), 503)):
        def fail(*args, **more):
            raise error
        monkeypatch.setattr(home, "penpal", fail)
        assert client.get("/api/candidates/ab", **HTTPS).status_code == status


@pytest.mark.parametrize("error", [None, CommandFailed("not signed in"), SpriteDown(0, "slow", "x")])
@pytest.mark.parametrize("models", [{}, {"research_model": "", "decision_model": ""}, {"research_model": "r", "decision_model": "d"}])
def test_a_provider_that_does_not_answer_is_not_kept(client, home, monkeypatch, error, models):
    sign_in(client)
    changes = []

    def penpal(*args, stdin=b"", timeout=60):
        if args == ("provider", "test") and error:
            raise error
        if args == ("settings", "set"):
            changes.append(json.loads(stdin)["provider"])
        return {"provider": {"name": "claude", "model": "m", **models}}

    monkeypatch.setattr(home, "penpal", penpal)
    for name in ("claude", "codex"):
        assert client.post("/api/provider/test", json={"name": name}, **HTTPS).status_code == (502 if error else 200)
    models = {key: value for key, value in models.items() if value}
    back = [{"name": "claude", "model": "m", **models}] if error else []
    assert changes == [{"name": "codex", "model": None, **dict.fromkeys(models)}, *back]


def test_a_painter_may_be_slow(client, home, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(home, "penpal", lambda *args, timeout: home.calls.append((args, timeout)) or {"ok": True})
    assert client.post("/api/portrait/test", **HTTPS).json == {"ok": True}
    assert home.calls == [(("provider", "test", "--portrait"), 50)]


def test_a_spot_on_the_map_becomes_its_town(client, home, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(home, "penpal", lambda *args, **more: home.calls.append(args) or {"id": 7})
    client.post("/api/place", json={"lat": -1.5, "lon": 2}, **HTTPS)
    assert home.calls == [("place", "--lat=-1.5", "--lon=2"), ("place", "--place=7")]


@pytest.mark.parametrize("body", [{}, [], {"key": " "}, {"key": 5}, {"key": None}])
def test_a_missing_key_is_said(client, home, body):
    sign_in(client)
    reply = client.post("/api/connect/exa", json=body, **HTTPS)
    assert reply.status_code == 400 and "missing" in reply.json["error"]
    assert client.post("/api/connect/nothing", json={"key": "k"}, **HTTPS).status_code == 404


@pytest.mark.parametrize("path", [
    "penpals/x/SOUL.md", "penpals/x/letters/0001-out/letter.json", "penpals/x/letters/0001-out/page-1.svg", "penpals/x/letters/0001-in-1.json", "penpals/x/between/a/page-1.png",
    "penpals/x/between/20261124T101119123456-0a9f/letter.md", "penpals/x/between/../letters/page-1.png",
    "penpals/x/letters/..%2f0001-out/page-1.png", "penpals/..%2fx/letters/0001-in-1.png", "penpals/..",
    "penpals/x/letters/0001-out/../page-1.png", "penpals/-x", "unsorted/a/x.pdf", "unsorted/a/1.json", "pages/x/1.png", "pages/..%2fx/1.jpg", "pages/-x/1.jpg", "penpals/x/letters/1/pages", "unsorted/..%2fa/1.png",
])
def test_only_letters_are_shown(client, home, path):
    sign_in(client)
    home.file = home.penpal = lambda *args: pytest.fail("looked for it")
    assert client.get(f"/api/{path}", **HTTPS).status_code == 404


@pytest.mark.parametrize("path, kind", [
    ("penpals/x/letters/0000-out/page-1.png", "image/png"), ("penpals/x/letters/0002-in-1.jpg", "image/jpeg"),
    ("penpals/x/letters/0000-out/page-1.json", "application/json"), ("penpals/x/between/20261124T101119123456-0a9f/page-2.png", "image/png"),
    ("unsorted/ab-1/1.pdf", "application/pdf"),
])
def test_a_page_is_shown(client, home, path, kind):
    sign_in(client)
    asked = []
    home.file = lambda path: asked.append(path) or (4, iter([b"pa", b"ge"]))
    reply = client.get(f"/api/{path}", **HTTPS)
    assert reply.data == b"page" and reply.mimetype == kind and reply.headers["Content-Length"] == "4"
    ours = "/page-" in path  # and may be kept a while; what came in may not
    assert reply.headers["Cache-Control"] == ("private, max-age=600" if ours else "no-store")
    assert reply.headers.get("Content-Disposition") == ("attachment" if kind.endswith("pdf") else None)
    assert asked == [f"/data/{path}"]


@pytest.mark.parametrize(
    "path, body, command",
    [
        ("pause", {"paused": True}, ("pal", "pause", "x")),
        ("pause", {"paused": False}, ("pal", "pause", "x", "--off")),
        ("archive", {}, ("pal", "archive", "x")),
        ("soul", {}, ("pal", "soul", "x")),
        ("letters/0002/release", {}, ("letter", "release", "x", "0002")),
        ("letters/0002/redraw", {}, ("letter", "redraw", "x", "0002")),
        ("letters/0002/discard", {}, ("letter", "discard", "x", "0002")),
    ],
)
def test_the_owner_looks_after_a_pen_pal(client, home, path, body, command):
    sign_in(client)
    assert client.post(f"/api/penpals/x/{path}", json=body, **HTTPS).status_code == 200
    assert home.calls == [command]


def test_a_soul_travels_on_standard_input_and_is_never_kept(client, home):
    sign_in(client)
    reply = client.post("/api/penpals/x/soul/change", json={"soul": "A söul"}, **HTTPS)
    assert home.calls == [("pal", "soul", "x", "--set")] and home.stdin.decode() == "A söul"
    assert reply.headers["Cache-Control"] == "no-store"
    assert client.post("/api/penpals/x/soul/change", json={"soul": " "}, **HTTPS).status_code == 400
    assert client.get("/api/penpals/x/soul", **HTTPS).status_code in (404, 405)


def test_post_for_nobody_is_given_to_somebody(client, home):
    sign_in(client)
    client.post("/api/unsorted/ab/assign", json={"pal": "x"}, **HTTPS)
    assert home.calls == [("unsorted", "assign", "ab", "x")]
    for pal in ("", "--x", "a/b", None):
        assert client.post("/api/unsorted/ab/assign", json={"pal": pal}, **HTTPS).status_code in (400, 404)
    assert len(home.calls) == 1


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


def test_box_is_signed_in_to_first(client, home, monkeypatch):
    sign_in(client)
    assert client.post("/api/box", json={}, **HTTPS).status_code == 409
    known = [{"id": "b", "provider": "box", "updated_at": "1"}, {"id": "e", "provider": "exa", "updated_at": "1"}]
    home.sprites = SimpleNamespace(connections=lambda: known, box_sign_in=lambda: "https://box.example")
    assert client.post("/api/box/start", json={}, **HTTPS).json == {"link": "https://box.example"}
    monkeypatch.setattr(web, "take_box", lambda home, before: {"before": before})
    assert client.post("/api/box", json={}, **HTTPS).json == {"before": {"b": "1"}}


@pytest.mark.parametrize("path, command, folder", [
    ("penpals/x/letters/0002", ("letter", "pages", "x", "0002"), "x-0002"), ("unsorted/ab-1", ("unsorted", "pages", "ab-1"), "ab-1"),
])
def test_a_scan_is_shown_as_pages(client, home, path, command, folder):
    sign_in(client)
    asked = []
    home.penpal = lambda *args, timeout: asked.append(args) or {"pages": [f"/data/cache/pages-{folder}/01.jpg"]}
    home.file = lambda path: asked.append(path) or (4, iter([b"page"]))
    [page] = client.get(f"/api/{path}/pages", **HTTPS).json["pages"]
    reply = client.get(page, **HTTPS)
    assert reply.data == b"page" and reply.mimetype == "image/jpeg" and reply.headers["Cache-Control"] == "no-store"
    assert asked == [command, f"/data/cache/pages-{folder}/01.jpg"]
