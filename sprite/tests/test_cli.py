"""The commands the control app drives."""

import json
import subprocess
import sys
import time

import pytest

from penpal import models, store

pytestmark = pytest.mark.usefixtures("data")


def penpal(*arguments, stdin=""):
    done = subprocess.run([sys.executable, "-m", "penpal", *arguments], input=stdin, capture_output=True, text=True)
    return done.returncode, json.loads(done.stdout)


def finished():
    for _ in range(100):
        code, status = penpal("status")
        assert code == 0
        if status["last_run"] and status["last_run"]["finished"] and not status["running"]:
            return status
        time.sleep(0.1)
    raise AssertionError("the run never finished")


def test_run_is_detached_and_guarded(data):
    code, started = penpal("run")
    assert code == 0 and started["started"]
    assert finished()["last_run"]["run"] == started["run"]
    assert penpal("run") == (0, {"started": False, "reason": "a run finished under 12 hours ago"})
    code, forced = penpal("run", "--force")
    assert forced["started"] and finished()["last_run"]["run"] == forced["run"] != started["run"]


def test_runs_do_not_overlap(data):
    with store.locked(data / "locks/run"):
        assert penpal("run", "--force") == (0, {"started": False, "reason": "a run is already going"})
        assert penpal("status")[1]["running"]
    assert not penpal("status")[1]["running"]


def test_settings(data):
    address = ["Sam", "Kerkstraat 12", "1234 AB Town"]
    change = {
        "owner": {"email": "sam@example.org", "postal_address": address},
        "pingen": {"client_id": "abc", "client_secret": "hush"},
    }
    code, shown = penpal("settings", "set", stdin=json.dumps(change))
    assert code == 0 and shown["owner"]["postal_address"] == address and shown["pingen"]["client_secret"] == store.MASK
    assert penpal("settings", "set", stdin=json.dumps(shown))[0] == 0  # what get shows can be put back
    assert store.setting("pingen.client_secret") == "hush"
    path = data / "config/settings.json"
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    penpal("settings", "set", stdin='{"owner": {"email": null}}')
    assert store.setting("owner.email") is None


@pytest.mark.parametrize("bad", [
    "[]", '{"owner": 1}', '{"nobody": {"x": 1}}', '{"owner": {"email": "a b@c"}}', '{"paper": {"monthly_cap": "8"}}',
    '{"provider": {"name": "antigravity"}}', '{"provider": {"base_url": "https://elsewhere.example/"}}', "not json",
    '{"owner": {"postal_address": "one line"}}',
])
def test_bad_settings_are_refused(data, bad):
    before = store.settings()
    code, answer = penpal("settings", "set", stdin=bad)
    assert code == 1 and "error" in answer and store.settings() == before


def test_errors_are_json():
    for arguments in (["pal", "archive", "nobody"], ["pal", "pause", "nobody"], ["pal", "create", "--lat", "95", "--lon", "0"],
                      ["unsorted", "assign", "x", "y"], ["place"]):
        code, answer = penpal(*arguments)
        assert code == 1 and answer["error"]


def test_status_after_a_birth(data, margriet):
    code, status = penpal("status")
    assert status["pals"][0]["pal"] == "margriet" and status["pals"][0]["letters"]["sent"] == 0
    assert status["births"][0]["pal"] == "margriet" and status["births"][0]["step"] == "done"
    assert penpal("pal", "pause", "margriet") == (0, {"pal": "margriet", "paused": True})
    assert penpal("status")[1]["pals"][0]["paused"]
    assert penpal("pal", "archive", "margriet")[0] == 0 and penpal("status")[1]["pals"] == []


def test_provider_test(data):
    assert penpal("provider", "test") == (0, {"ok": True, "provider": "fake"})
    store.change_settings({"provider": {"name": "openrouter"}})
    code, answer = penpal("provider", "test")
    assert code == 1 and "base_url" in answer["error"]


@pytest.mark.parametrize("backend, script, expected", [
    ("claude", """#!/bin/sh
cat >/dev/null; echo '{"type":"system"}'; echo '{"type":"result","subtype":"success","is_error":false,"result":"hello"}'""", "hello"),
    ("claude", """#!/bin/sh
cat >/dev/null; echo '{"type":"result","subtype":"success","is_error":true,"result":"Please run /login"}'""", "login"),
    ("codex", """#!/bin/sh
cat >/dev/null; while [ "$1" != --output-last-message ]; do shift; done; echo hello > "$2" """, "hello"),
    ("codex", "#!/bin/sh\ncat >/dev/null; echo not signed in >&2; exit 1", "not signed in"),
])
def test_command_line_backends(data, tmp_path, monkeypatch, backend, script, expected):
    program = tmp_path / "bin" / backend
    program.parent.mkdir()
    program.write_text(script)
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{program.parent}:/usr/bin:/bin")
    store.change_settings({"provider": {"name": backend}})
    if expected == "hello":
        assert models.think("x", "hi", images=[b"jpeg"]) == "hello"
    else:
        with pytest.raises(models.ModelError, match=expected):
            models.think("x", "hi")
