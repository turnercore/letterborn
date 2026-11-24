import io
import tarfile

import pytest

from control import __main__ as cli
from control.home import BASE, VERSION, CommandFailed, Home, NotInstalled, from_environment
from control.sprites import Sprites, SpritesError, parse_exec

from .fake_sprites import TOKEN, FakeSprites


@pytest.fixture
def fake():
    server = FakeSprites()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def home(fake):
    return Home("my-app-home", Sprites(TOKEN, fake.url))


def says(stdout, code=0):
    return lambda argv: b"\x01" + stdout.encode() + bytes([3, code])


def test_exec_reply_is_split_into_streams_and_exit_code():
    # A chunk marker can fall inside a two-byte character.
    body = b"\x01caf\xc3\x01\xa9\x02oops\x01!\x03\x02"
    assert parse_exec(body) == (2, "café!", "oops")


@pytest.mark.parametrize("body", [b"", b"\x01half an answ"])
def test_a_cut_off_exec_reply_is_an_error(body):
    with pytest.raises(SpritesError, match="cut off"):
        parse_exec(body)


def test_errors_carry_the_status_and_never_the_token(fake):
    with pytest.raises(SpritesError) as error:
        Sprites("wrong/token", fake.url).get("x")
    assert error.value.status == 401 and "wrong/token" not in str(error.value)
    with pytest.raises(SpritesError) as error:
        Sprites(TOKEN, "http://127.0.0.1:9").get("x")
    assert error.value.status == 0 and TOKEN not in str(error.value)


def test_build_makes_a_public_home_and_can_be_repeated(fake, home):
    home.build()
    sprite = fake.sprites["my-app-home"]
    sprite["services"]["diary"]["status"] = "stopped"
    home.build()
    assert list(fake.sprites) == ["my-app-home"] and sprite["public"]
    assert sprite["services"]["diary"]["status"] == "running"
    assert sprite["services"]["diary"]["definition"]["args"][-1] == "/data/public"
    assert f"{BASE}/install.sh" in sprite["files"]
    upload = tarfile.open(fileobj=io.BytesIO(sprite["files"][f"{BASE}/upload.tar.gz"]))
    assert upload.extractfile("VERSION").read().decode() == f"{VERSION}\n"


def test_build_leaves_someone_elses_sprite_alone(fake, home):
    home.sprites.create(home.name)
    fake.reply = says("", 1)  # it has no pen pal folder
    with pytest.raises(CommandFailed, match="already a Sprite"):
        home.build()
    sprite = fake.sprites[home.name]
    assert not sprite["public"] and not sprite["files"] and not sprite["services"]


def test_state(fake, home):
    assert home.state() is None
    home.sprites.create(home.name)
    fake.reply = lambda argv: b"\x01\n\x02no such folder\x03\x01"
    state = home.state()
    assert (state["version"], state["installing"], state["failed"]) == ("", False, False)
    fake.reply = says("abc\ninstalling\n\nInstalling\n")
    state = home.state()
    assert (state["version"], state["installing"], state["failed"]) == ("abc", True, False)
    fake.reply = says("abc\nidle\n1\npip failed\n")
    state = home.state()
    assert state["failed"] and state["log"] == "pip failed" and not state["public"]
    fake.reply = says("abc\nidle\n\nkilled halfway\n")
    assert home.state()["failed"]
    fake.reply = says("abc\nidle\n0\nDone\n")
    assert not home.state()["failed"]


def test_penpal_runs_the_cli_and_reads_its_json(fake, home):
    home.sprites.create(home.name)
    fake.reply = says('{"run": "r1"}')
    assert home.penpal("run", "--force") == {"run": "r1"}
    assert fake.sprites["my-app-home"]["commands"][-1][-2:] == ["run", "--force"]
    fake.reply = says("boom", 1)
    with pytest.raises(CommandFailed, match="boom"):
        home.penpal("run")
    fake.reply = says("not json")
    with pytest.raises(CommandFailed, match="did not print JSON"):
        home.penpal("status")


def test_ping_does_nothing_without_a_home(fake, home, monkeypatch):
    assert "skipped" in cli.ping(home)  # no Sprite
    home.sprites.create(home.name)
    fake.reply = says("", 75)
    assert "skipped" in cli.ping(home)  # no code on it
    with pytest.raises(NotInstalled):
        home.penpal("run")


def test_ping_tries_again_then_gives_up(fake, home, monkeypatch):
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: None)
    home.sprites.create(home.name)
    replies = [b"", b'\x01{"run": "r1"}\x03\x00']
    fake.reply = lambda argv: replies.pop(0)
    assert cli.ping(home) == {"run": "r1"}
    fake.reply = says("no", 1)
    with pytest.raises(CommandFailed):
        cli.ping(home)


def test_update_only_touches_an_out_of_date_home(fake, home):
    assert cli.update(home) == {"home": "none"} and not fake.sprites
    home.sprites.create(home.name)
    fake.reply = says(f"{VERSION}\nidle\n0\nDone\n")
    assert cli.update(home)["home"] == "ready"
    assert not fake.sprites["my-app-home"]["files"]
    fake.reply = lambda argv: says("old\nidle\n0\nDone\n")(argv)
    assert cli.update(home)["home"] == "installing"
    assert fake.sprites["my-app-home"]["files"]
    # Nothing is being installed and the old version is still there.
    assert cli.report(home.state())["home"] == "failed"


def test_the_home_is_named_after_the_app_unless_told_otherwise(monkeypatch):
    monkeypatch.setenv("FLY_APP_NAME", "my-app")
    monkeypatch.setenv("SPRITES_TOKEN", TOKEN)
    monkeypatch.delenv("SPRITE_NAME", raising=False)
    assert from_environment().name == "my-app-home"
    monkeypatch.setenv("SPRITE_NAME", "my-app-home-2")
    assert from_environment().name == "my-app-home-2"
