import io
import json
import subprocess
import tarfile
import time

import pytest

from control import __main__ as cli
from control import home as module
from control.home import BASE, OURS, VERSION, CommandFailed, Home, NotInstalled, from_environment
from control.sprites import SpriteDown, Sprites, SpritesError, parse_exec

from .fake_sprites import TOKEN, FakeSprites


@pytest.fixture
def fake():
    server = FakeSprites()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def home(fake):
    return Home("my-app", Sprites(TOKEN, fake.url))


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
    sprite = fake.sprites["letterborn"]
    sprite["services"]["diary"]["status"] = "stopped"
    home.build()
    assert list(fake.sprites) == ["letterborn"] and sprite["public"]
    assert sprite["services"]["diary"]["status"] == "running"
    assert sprite["services"]["diary"]["definition"]["args"][-1] == "/data/public"
    assert f"{BASE}/install.sh" in sprite["files"]
    upload = tarfile.open(fileobj=io.BytesIO(sprite["files"][f"{BASE}/upload.tar.gz"]))
    assert upload.extractfile("VERSION").read().decode() == f"{VERSION}\n"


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
    assert fake.sprites["letterborn"]["commands"][-1][-2:] == ["run", "--force"]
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


@pytest.fixture
def run(fake, home, monkeypatch):
    """What the home answers to `run`, and then to each `status`."""
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: None)
    home.sprites.create(home.name)
    replies = [{"started": True, "run": "r1"}]

    def reply(argv):
        answer = replies.pop(0)
        return answer if isinstance(answer, bytes) else b"\x01" + json.dumps(answer).encode() + b"\x03\x00"

    fake.reply = reply
    return replies


DONE = {"running": False, "last_run": {"run": "r1", "finished": "2026-11-26T12:00:00Z"}}


def test_a_finished_run_leaves_a_checkpoint_and_the_last_five_are_kept(fake, home, run):
    home.sprites.checkpoint(home.name, "the owner's")
    home.sprites.checkpoint(home.name, None)
    for n in range(6):
        home.sprites.checkpoint(home.name, f"{cli.OURS}{n}")
    run += [{"running": True, "last_run": None}, b"", DONE]
    assert cli.daily(home) == {"started": True, "run": "r1", "checkpoint": "Checkpoint made"} and not run
    assert [(one["comment"] or "").removeprefix(cli.OURS) or None for one in fake.sprites[home.name]["checkpoints"]] == [
        "2026-11-26", "5", "4", "3", "2", None, "the owner's",
    ]


@pytest.mark.parametrize("last", [None, DONE["last_run"] | {"run": "r0"}, DONE["last_run"] | {"finished": None}])
def test_a_run_that_did_not_finish_leaves_none(fake, home, run, last):
    run.append({"running": False, "last_run": last})
    assert cli.daily(home)["checkpoint"] is None and not fake.made


def test_a_run_that_did_not_start_is_not_waited_for(fake, home, run):
    run[:] = [{"started": False, "reason": "a run is already going"}]
    assert cli.daily(home) == {"started": False, "reason": "a run is already going"} and not fake.made


@pytest.mark.parametrize("reply", [b"", b"not json", b'{"type":"error","error":"no room"}'])
def test_the_run_stands_when_the_checkpoint_fails(fake, home, run, reply, capsys):
    fake.checkpoint_reply = reply
    run.append(DONE)
    assert cli.daily(home) == {"started": True, "run": "r1"}
    assert "no checkpoint: " in capsys.readouterr().out


def test_a_checkpoint_stands_when_the_old_ones_cannot_go(fake, home, run, monkeypatch, capsys):
    monkeypatch.setattr(home.sprites, "checkpoints", lambda name: [{}] * 7 + [{"comment": f"{cli.OURS}1"}])
    run.append(DONE)
    assert cli.daily(home)["checkpoint"] == "Checkpoint made"
    assert "still there" in capsys.readouterr().out


def test_a_run_without_an_end_is_not_waited_for_for_ever(fake, home, run, monkeypatch):
    monkeypatch.setattr(cli, "RUN", 0.2)
    started = says('{"started": true, "run": "r1"}')
    fake.reply = lambda argv: started(argv) if argv[-1] == "run" else says('{"running": true}')(argv)
    assert cli.daily(home)["checkpoint"] is None and not fake.made


def test_update_only_touches_an_out_of_date_home(fake, home):
    assert cli.update(home) == {"home": "none"} and not fake.sprites
    home.sprites.create(home.name)
    fake.reply = says(f"{VERSION}\nidle\n0\nDone\n")
    assert cli.update(home)["home"] == "ready"
    assert not fake.sprites["letterborn"]["files"]
    fake.reply = says("old\nidle\n0\nDone\n")
    assert cli.update(home)["home"] == "installing"
    assert fake.sprites["letterborn"]["files"]
    # Nothing is being installed and the old version is still there.
    assert cli.report(home.state())["home"] == "failed"


def test_the_home_is_named_letterborn_unless_told_otherwise(monkeypatch):
    monkeypatch.setenv("FLY_APP_NAME", "my-app")
    monkeypatch.setenv("SPRITES_TOKEN", TOKEN)
    monkeypatch.delenv("SPRITE_NAME", raising=False)
    assert from_environment().name == "letterborn"
    monkeypatch.setenv("SPRITE_NAME", "penpal-dev-home-2")
    assert from_environment().name == "penpal-dev-home-2"


@pytest.mark.parametrize("marker", [None, "", "other-app", "my-app-2", "my-app"])
def test_only_this_apps_own_home_is_touched(fake, tmp_path, marker):
    ran = []

    def really_run(argv):
        ran.append(argv)
        # Only the guard: what follows it would need a real Sprite.
        guard = [OURS.replace(BASE, str(tmp_path)) if part.startswith(OURS) else part for part in argv]
        done = subprocess.run(guard, capture_output=True)
        return b"\x01" + done.stdout + bytes([3, done.returncode])

    if marker is not None:
        (tmp_path / "app").write_text(marker)
    home = Home("my-app", Sprites(TOKEN, fake.url), "mine")
    home.sprites.create("mine")
    fake.reply = lambda argv: really_run(argv) if OURS in argv[2] else b"\x03\x00"
    uses = (home.state, lambda: home.penpal("status"), home.build)
    if marker == "my-app":
        home.state()
        home.build()
        assert fake.sprites["mine"]["public"]
        return
    for use in uses:
        with pytest.raises(CommandFailed, match=f"called mine.*{marker or 'delete it'}.*SPRITE_NAME"):
            use()
    assert not fake.sprites["mine"]["files"] and not fake.sprites["mine"]["public"]
    assert len(ran) == len(uses)


def test_a_new_home_says_whose_it_is(fake, home):
    home.build()
    assert fake.sprites["letterborn"]["files"][f"{BASE}/app"] == b"my-app"


@pytest.mark.parametrize("status", [502, 503, 504])
def test_a_sprite_that_does_not_start_is_told_apart(fake, home, status):
    home.sprites.create(home.name)
    fake.exec_status = status
    with pytest.raises(SpriteDown, match=f"Sprite {home.name}, is not answering.*Fly support"):
        home.state()
    fake.exec_status = 500
    with pytest.raises(SpritesError) as error:
        home.state()
    assert not isinstance(error.value, SpriteDown)


def test_a_sprite_that_never_answers_is_down(fake):
    sprites = Sprites(TOKEN, fake.url)
    sprites.create("x")
    fake.reply = lambda argv: time.sleep(1) or b"\x03\x00"
    with pytest.raises(SpriteDown, match="no answer in 0.2 seconds"):
        sprites.exec("x", "sleep", timeout=0.2)


def test_standard_input_reaches_the_command(fake, home):
    home.sprites.create(home.name)
    fake.reply = says("{}")
    home.penpal("settings", "set", stdin=b'{"a": 1}')
    assert fake.stdin == ("true", b'{"a": 1}')
    home.penpal("status")
    assert fake.stdin == (None, b"")


def test_errors_from_the_cli_come_from_its_json(fake, home):
    home.sprites.create(home.name)
    fake.reply = lambda argv: b'\x01{"error": "provider.name is not valid"}\x02Traceback\x03\x01'
    with pytest.raises(CommandFailed, match="^provider.name is not valid$"):
        home.penpal("settings", "set")


@pytest.mark.parametrize("age, scheduled", [(60, False), (7200, True), (None, True)])
def test_the_installers_start_is_not_the_daily_ping(monkeypatch, age, scheduled):
    built = "" if age is None else f"registry.fly.io/x-penpal-1:penpal-{int(time.time()) - age}@sha256:0"
    monkeypatch.setenv("FLY_IMAGE_REF", built)
    assert cli.is_scheduled() is scheduled


def test_only_the_daily_ping_is_marked(fake, home):
    home.sprites.create(home.name)
    fake.reply = says("{}")
    home.penpal("run", "--force")
    home.penpal("run", scheduled=True)
    by_hand, ping = fake.sprites[home.name]["commands"]
    assert "PENPAL_PING" not in by_hand[2] and ping[2] == f"export PENPAL_PING=1\n{by_hand[2]}"
    assert by_hand[-2:] == ["run", "--force"] and ping[-1] == "run"


def test_a_file_comes_as_text_in_pieces(fake, home, monkeypatch, tmp_path):
    home.build()
    kept = tmp_path / "scan.pdf"
    kept.write_bytes(bytes(range(256)) * 10)
    monkeypatch.setattr(module, "PIECE", 1000)

    def run(argv):  # all but the check of whose Sprite it is, which comes first
        done = subprocess.run(["bash", "-c", argv[2].removeprefix(OURS), *argv[3:]], capture_output=True)
        return b"\x01" + done.stdout + b"\x02" + done.stderr + bytes([3, done.returncode])

    fake.reply = run
    size, pieces = home.file(str(kept))
    pieces = list(pieces)
    assert size == 2560 and [len(piece) for piece in pieces] == [1000, 1000, 560] and b"".join(pieces) == kept.read_bytes()
    with pytest.raises(CommandFailed):
        home.file(str(tmp_path / "nothing"))
    _, pieces = home.file(str(kept))
    kept.write_bytes(b"another")
    with pytest.raises(CommandFailed):
        list(pieces)
