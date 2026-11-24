import io
import json
import subprocess
import urllib.error

import pytest

from control import connect as module
from control.codex import STATE, state
from control.connect import GATEWAY, Refused, boxes, connect, take_box
from control.sprites import SpritesError


class FakeOrganisation:
    """The connections of a Fly organisation. The same key always gives the same one."""

    def __init__(self):
        self.known = {}
        self.error = None

    def connections(self):
        return [{"id": one, **kept} for one, kept in self.known.items()]

    def connect_key(self, body):
        if self.error:
            raise SpritesError(self.error, "no")
        found = [one for one, kept in self.known.items() if kept["key"] == body["api_key"]]
        one = found[0] if found else f"id{len(self.known)}"
        self.known.setdefault(one, {"key": body["api_key"], "provider": body["provider"], "access_policy": body["access_policy"]})
        return {"id": one, **self.known[one]}

    def connect_custom(self, body):
        assert self.tested == body
        return self.connect_key({"provider": "custom_api", "api_key": body["access_token"], "access_policy": body["access_policy"]})

    def test_custom(self, body):
        self.tested = body
        return {"status": "error" if body["access_token"] == "bad" else "ok", "message": ""}

    def set_policy(self, connection, policy):
        self.known[connection]["access_policy"] = policy

    def disconnect(self, connection):
        del self.known[connection]


class FakeHome:
    name = "letterborn"

    def __init__(self):
        self.sprites = FakeOrganisation()
        self.settings = {}
        self.answer = "{}\n200"
        self.tried = []

    def penpal(self, *args, stdin=b""):
        if args == ("settings", "set"):
            for section, part in json.loads(stdin).items():
                self.settings.setdefault(section, {}).update(part)
        return json.loads(json.dumps(self.settings))

    def check(self, script, *args, stdin=b""):
        self.tried.append(args)
        return self.answer


@pytest.fixture(autouse=True)
def outside(monkeypatch):
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda *args, **more: io.BytesIO())


@pytest.fixture
def home():
    return FakeHome()


def test_a_key_becomes_a_connector_for_this_home_only(home):
    connect(home, "exa", "k")
    [kept] = home.sprites.known.values()
    assert kept["access_policy"] == {"name_prefix": "letterborn", "allowed_endpoints": ["/search", "/contents"]}
    assert home.settings["exa"]["connector"] == f"{GATEWAY}/exa/id0"
    assert home.tried == [("POST", f"{GATEWAY}/exa/id0/search")]


def test_a_key_that_does_not_work_leaves_nothing_behind(home):
    home.answer = '{"error":"no such key: hidden"}\n403'
    with pytest.raises(Refused, match="Exa answered with error 403") as refused:
        connect(home, "exa", "k")
    assert "hidden" not in str(refused.value)
    assert not home.sprites.known and not home.settings
    home.sprites.error = 400
    with pytest.raises(Refused, match="did not accept"):
        connect(home, "exa", "k")


def test_a_new_key_takes_the_place_of_the_old_one(home):
    home.sprites.known["theirs"] = {"key": "z", "provider": "exa", "access_policy": {"name_prefix": "other"}}
    connect(home, "exa", "old")
    connect(home, "exa", "new")
    assert [kept["key"] for kept in home.sprites.known.values()] == ["z", "new"]
    connect(home, "exa", "new")  # the same again
    assert [kept["key"] for kept in home.sprites.known.values()] == ["z", "new"]


def test_a_connector_that_may_have_been_saved_is_kept(home, monkeypatch):
    def lost(*args, stdin=b""):
        if args == ("settings", "set"):
            raise SpritesError(0, "no answer")
        return {}

    monkeypatch.setattr(home, "penpal", lost)
    with pytest.raises(SpritesError):
        connect(home, "exa", "k")
    assert len(home.sprites.known) == 1


def test_one_connection_is_changed_at_a_time(home):
    with module.CHANGING, pytest.raises(Refused, match="Something else"):
        connect(home, "exa", "k")
    connect(home, "exa", "k")


@pytest.mark.parametrize("prefix", ["other", "letterborn-2", "letter", "", None])
def test_a_connector_of_another_app_is_left_alone(home, prefix):
    home.sprites.known["theirs"] = {"key": "k", "provider": "exa", "access_policy": {"name_prefix": prefix}}
    with pytest.raises(Refused, match="Make a new key"):
        connect(home, "exa", "k")
    assert home.sprites.known["theirs"]["access_policy"] == {"name_prefix": prefix} and not home.settings


def test_agentmail_is_limited_to_the_inbox_of_its_key(home):
    home.answer = '{"inbox_id": "a@agentmail.to"}\n200'
    connect(home, "agentmail", "k")
    [kept] = home.sprites.known.values()
    assert kept["access_policy"]["allowed_endpoints"] == ["/v0/auth/me", "/v0/inboxes/a@agentmail.to/*"]
    assert home.settings["agentmail"]["inbox"] == "a@agentmail.to"


def test_an_inbox_in_use_stays_in_use(home):
    home.answer = '{"inbox_id": "a@agentmail.to"}\n200'
    connect(home, "agentmail", "k")
    [kept] = home.sprites.known.values()
    before = kept["access_policy"]
    home.answer = "\n503"
    with pytest.raises(Refused):
        connect(home, "agentmail", "k")
    assert kept["access_policy"] == before


@pytest.mark.parametrize("inbox", ['{"inbox_id": null}', '{"inbox_id": "a*"}', '{"inbox_id": "a/b@c.to"}'])
def test_a_key_to_more_than_an_inbox_is_refused(home, inbox):
    home.answer = inbox + "\n200"
    with pytest.raises(Refused, match="Open the inbox there"):
        connect(home, "agentmail", "k")
    assert not home.sprites.known


def test_dropscan_and_openrouter(home):
    connect(home, "dropscan", "token", "12345")
    assert home.sprites.tested["test_url"] == "https://api.dropscan.de/v1/mailings?scanbox_id=12345" and home.tried[0][0].endswith("/mailings?scanbox_id=12345")
    assert home.settings["dropscan"] == {"connector": f"{GATEWAY}/custom_api/id0", "scanbox": "12345"}
    connect(home, "openrouter", "key")
    assert home.settings["provider"]["base_url"] == f"{GATEWAY}/openrouter/id1/v1"


@pytest.mark.parametrize("service, key", [("dropscan", "bad"), ("openrouter", "k"), ("ollama", "k"), ("deepseek", "bad")])
def test_a_bad_key_is_found_before_the_old_one_goes(home, monkeypatch, service, key):
    def answer(request, *args, **kwargs):
        raise urllib.error.HTTPError(request.full_url, 401, "", {}, io.BytesIO())

    monkeypatch.setattr(module.urllib.request, "urlopen", answer)
    with pytest.raises(Refused, match="did not accept"):
        connect(home, service, key, "12345" if service == "dropscan" else None)
    assert not home.sprites.known


def test_gemini_is_tried_by_the_sprite(home):
    connect(home, "gemini", "key")
    assert home.tried == [(f"{GATEWAY}/gemini/id0/v1beta/models",)]
    assert home.settings["gemini"] == {"connector": f"{GATEWAY}/gemini/id0/v1beta"}


@pytest.mark.parametrize("code, refused", [(400, None), (500, "error 500")])
def test_ollama_is_tried_with_the_key_and_by_the_sprite(home, monkeypatch, code, refused):
    def answer(request, *args, **kwargs):
        assert request.get_method() == "POST" and request.get_header("Authorization") == "Bearer k"
        raise urllib.error.HTTPError(request.full_url, code, "", {}, io.BytesIO())

    monkeypatch.setattr(module.urllib.request, "urlopen", answer)
    if refused:
        with pytest.raises(Refused, match=refused):
            connect(home, "ollama", "k")
        assert not home.sprites.known
        return
    connect(home, "ollama", "k")
    assert home.tried == [(f"{GATEWAY}/ollama/id0/v1/models",)]
    assert home.settings["ollama"] == {"connector": f"{GATEWAY}/ollama/id0/v1"}


@pytest.mark.parametrize("service, paths", [("openai", ["/chat/completions", "/images/generations"]), ("deepseek", ["/chat/completions"])])
def test_a_key_that_costs_money_is_tried_on_something_free(home, service, paths):
    connect(home, service, "key")
    [connection] = home.sprites.known.values()
    assert home.sprites.tested["test_url"].endswith("/models") and not home.tried
    assert connection["access_policy"]["allowed_endpoints"] == paths
    assert home.settings[service] == {"connector": f"{GATEWAY}/custom_api/id0"}


@pytest.mark.parametrize("code, refused", [(401, "did not accept"), (409, None), (500, "error 500")])
def test_pinecone_gets_its_index(home, monkeypatch, code, refused):
    def answer(request, *args, **kwargs):
        assert request.get_header("Api-key") == "k"
        raise urllib.error.HTTPError(request.full_url, code, "", {}, io.BytesIO())

    monkeypatch.setattr(module.urllib.request, "urlopen", answer)
    if refused:
        with pytest.raises(Refused, match=refused):
            connect(home, "pinecone", "k")
    else:  # it is there already
        connect(home, "pinecone", "k")
    assert bool(home.sprites.known) == (not refused)


def test_a_home_that_never_signed_in_to_codex_says_so(tmp_path):
    script = STATE.replace("/home/sprite/penpal", str(tmp_path))
    (tmp_path / "app").write_text("me")
    done = subprocess.run(["bash", "-c", script, "me"], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    assert done.returncode == 0 and done.stdout == "no\nover\n"


def test_codex_sign_in_is_read_from_its_own_words(home):
    home.answer = "no\nwaiting\nOpen \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\nand enter \x1b[94mAB12-CD34E\x1b[0m\n"
    assert state(home) == {
        "signed_in": False, "waiting": True, "link": "https://auth.openai.com/codex/device", "code": "AB12-CD34E", "problem": "",
    }
    home.answer = "no\nover\nError: the code has expired\n"
    assert state(home)["problem"] == "Error: the code has expired" and not state(home)["link"]
    home.answer = "yes\nover\n"
    assert state(home) == {"signed_in": True, "waiting": False, "link": None, "code": None, "problem": ""}


def sign_in_to_box(home, one, policy=None, at="2026-11-25T10:00:00Z"):
    home.sprites.known[one] = {"provider": "box", "access_policy": policy, "updated_at": at}


def test_signing_in_to_box_gives_a_connector_for_this_home_only(home):
    sign_in_to_box(home, "theirs", {"name_prefix": "other"})
    before = boxes(home)
    sign_in_to_box(home, "ours")
    take_box(home, before)
    assert home.sprites.known["ours"]["access_policy"] == {"name_prefix": "letterborn", "allowed_endpoints": list(module.BOX.endpoints)}
    assert home.settings["box"]["connector"] == f"{GATEWAY}/box/ours"
    assert home.tried == [(f"{GATEWAY}/box/ours/2.0/folders/0/items?limit=1",)]
    assert home.sprites.known["theirs"]["access_policy"] == {"name_prefix": "other"}


@pytest.mark.parametrize("policy", [{"name_prefix": "other"}, {"name_prefix": "letter"}, {"allow_all": True}, {"sprite_labels": ["x"]}])
def test_a_box_account_others_use_is_left_alone(home, policy):
    sign_in_to_box(home, "theirs", policy)
    before = boxes(home)
    sign_in_to_box(home, "theirs", policy, at="2026-11-25T10:01:00Z")
    with pytest.raises(Refused, match="no new Box connection"):
        take_box(home, before)
    assert home.sprites.known["theirs"]["access_policy"] == policy and not home.settings


def test_one_of_two_new_boxes_is_not_guessed(home):
    sign_in_to_box(home, "ours")
    sign_in_to_box(home, "theirs", at="2026-11-25T10:00:05Z")
    with pytest.raises(Refused, match="More than one"):
        take_box(home, {})
    assert home.sprites.known["theirs"]["access_policy"] is None and not home.settings
    before = boxes(home)
    sign_in_to_box(home, "ours", at="2026-11-25T10:02:00Z")
    take_box(home, before)
    assert home.settings["box"]["connector"] == f"{GATEWAY}/box/ours"


def test_a_home_that_does_not_answer_does_not_cost_the_sign_in(home, monkeypatch):
    sign_in_to_box(home, "ours")
    with monkeypatch.context() as patch:
        patch.setattr(home, "check", lambda *args: (_ for _ in ()).throw(SpritesError(0, "no answer")))
        with pytest.raises(SpritesError):
            take_box(home, {})
    assert take_box(home, {}) and home.settings["box"]["connector"] == f"{GATEWAY}/box/ours"


def test_box_is_not_taken_before_signing_in(home):
    sign_in_to_box(home, "lying about")
    with pytest.raises(Refused, match="no new Box connection"):
        take_box(home, boxes(home))


def test_a_box_that_does_not_work_leaves_nothing_behind(home):
    home.answer = '{"entries":["private"]}\n403'
    sign_in_to_box(home, "ours")
    with pytest.raises(Refused, match="Box answered with error 403") as refused:
        take_box(home, {})
    assert "private" not in str(refused.value)
    assert not home.sprites.known and not home.settings


def test_signing_in_to_the_same_box_again_keeps_the_connector(home):
    sign_in_to_box(home, "ours", {"name_prefix": "letterborn"})
    home.settings = {"box": {"connector": f"{GATEWAY}/box/ours"}}
    before = boxes(home)
    sign_in_to_box(home, "ours", {"name_prefix": "letterborn"}, at="2026-11-25T10:01:00Z")
    home.answer = "\n401"
    with pytest.raises(Refused):
        take_box(home, before)
    assert list(home.sprites.known) == ["ours"]
    home.answer = "{}\n200"
    take_box(home, before)
    assert list(home.sprites.known) == ["ours"]


def test_another_box_account_replaces_the_one_before(home):
    sign_in_to_box(home, "ours", {"name_prefix": "letterborn"})
    home.settings = {"box": {"connector": f"{GATEWAY}/box/ours"}}
    before = boxes(home)
    sign_in_to_box(home, "new")
    take_box(home, before)
    assert list(home.sprites.known) == ["new"] and home.settings["box"]["connector"] == f"{GATEWAY}/box/new"
