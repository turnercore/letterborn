import pytest

from control import postbox as module
from control.home import CommandFailed, NotInstalled
from control.postbox import AN_HOUR, Postbox, sender
from control.sprites import SpriteDown, SpritesError
from control.web import create_app

DIARY = "https://letterborn-ab12.sprites.app"
CARD = {"from": "Ada", "text": "Hello from the train."}
ANSWER = {"text": "Dear Ada", "image": "aGk=", "strokes": {"pages": []}}


class FakeHome:
    def __init__(self):
        self.cards = []
        self.answer = ANSWER | {"more": "not for visitors"}

    def url(self):
        return DIARY + "/"

    def postcard(self, slug, card, timeout):
        self.cards.append((slug, card))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def home():
    return FakeHome()


@pytest.fixture
def client(home, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "p")
    monkeypatch.setenv("SPRITES_TOKEN", "t")
    return create_app(home).test_client()


def post(client, card=CARD, slug="guanglu", origin=DIARY, ip="1.2.3.4"):
    return client.post(f"/open-mail/{slug}", json=card, headers={"Origin": origin, "Fly-Client-IP": ip} if origin else {})


def test_a_postcard_is_answered(client, home):
    response = post(client, {"from": " Ada ", "text": " Hello \n", "channel": "paper"})
    assert response.status_code == 200 and response.json == ANSWER
    assert response.headers["Access-Control-Allow-Origin"] == DIARY and "Set-Cookie" not in response.headers
    assert home.cards == [("guanglu", {"from": "Ada", "text": "Hello"})]


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example", "https://x.sprites.app", DIARY + ".evil.example", "http://localhost"])
def test_only_the_diary_may_ask(client, home, origin):
    for response in (post(client, origin=origin), client.options("/open-mail/guanglu", headers={"Origin": origin} if origin else {})):
        assert response.status_code == 403 and "Access-Control-Allow-Origin" not in response.headers
    assert not home.cards


def test_the_browser_is_told_first(client, home):
    response = client.options("/open-mail/guanglu", headers={"Origin": DIARY})
    assert response.status_code == 204 and response.headers["Access-Control-Allow-Headers"] == "Content-Type" and not home.cards


def test_the_diary_may_post_nowhere_else(client):
    response = client.post("/api/login", json={"password": "p"}, headers={"Origin": DIARY})
    assert response.status_code == 403 and "Access-Control-Allow-Origin" not in response.headers


@pytest.mark.parametrize(
    "card",
    [None, [], "x", {}, {"from": "A"}, {"from": "  ", "text": "x"}, {"from": "A", "text": " "}, {"from": 1, "text": "x"},
     {"from": "a" * 41, "text": "x"}, {"from": "A", "text": "x" * 501}],
)
def test_a_bad_card_is_refused(client, home, card):
    response = post(client, card)
    assert response.status_code == 400 and response.json["error"] and not home.cards


@pytest.mark.parametrize("slug", ["-x", "..", "a_b", "--set"])
def test_a_name_is_a_name(client, home, slug):
    assert post(client, slug=slug).status_code == 404 and not home.cards


@pytest.mark.parametrize(
    "answer, status",
    [({"refused": "closed"}, 404), ({"refused": "full"}, 429), ({"refused": "busy"}, 503), (NotInstalled(), 404), (CommandFailed("secret"), 503),
     (SpriteDown(502, "secret", "x"), 503), (SpritesError(401, "secret"), 503)],
)
def test_no_reason_leaks(client, home, answer, status):
    home.answer = answer
    response = post(client)
    assert response.status_code == status and "secret" not in response.text
    assert response.headers["Access-Control-Allow-Origin"] == DIARY


def test_so_many_in_an_hour(client, home):
    assert [post(client).status_code for _ in range(AN_HOUR + 1)] == [200] * AN_HOUR + [429]
    assert post(client, ip="5.6.7.8").status_code == 200 and len(home.cards) == AN_HOUR + 1


def test_the_hour_passes(home):
    box = Postbox(home)
    assert [box.count("a", at) for at in range(6)] == [True] * 5 + [False]
    assert box.count("b", 10) and box.count("a", 3601)
    box.count("c", 9000)
    assert list(box.lately) == ["c"]  # nothing is kept about the others


def test_one_at_a_time(home):
    box = Postbox(home)
    inside = []

    def postcard(slug, card, timeout):
        inside.append(box.take("guanglu", CARD, "9.9.9.9"))
        return ANSWER

    home.postcard = postcard
    assert box.take("guanglu", CARD, "1.1.1.1")[0] == 200 and inside == [(503, {"error": module.BUSY})]
    home.postcard = lambda *args, **more: ANSWER
    assert box.take("guanglu", CARD, "9.9.9.9")[0] == 200


def test_who_it_is_from():
    assert sender("2a01:4f8:1:2::1") == sender("2a01:4f8:1:2:ffff::9") != sender("2a01:4f8:1:3::1")
    assert sender("1.2.3.4") == "1.2.3.4" and sender("") == ""


def test_strangers_cannot_make_us_ask_for_our_address_again_and_again(client, home, monkeypatch):
    asked = []

    def down():
        asked.append(1)
        raise SpritesError(0, "secret")

    monkeypatch.setattr(home, "url", down)
    assert [post(client).status_code for _ in range(3)] == [503, 403, 403] and len(asked) == 1
