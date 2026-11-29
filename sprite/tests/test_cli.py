"""The commands the control app drives."""

import io
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

from penpal import birth, letters, models, overview, pages, post, run, store

from conftest import PLACE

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
    code, half = penpal("run", "--force", "--only", "post")
    assert half["started"] and finished()["last_run"]["run"] == half["run"] and finished()["last_run"]["only"] == "post"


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


def made(candidate):
    for _ in range(100):
        code, seen = penpal("pal", "candidate", "--id", candidate)
        assert code == 0
        if seen["state"] != "working":
            return seen
        time.sleep(0.1)
    raise AssertionError("nobody came")


def test_the_candidate_picked_is_the_one_born(data, monkeypatch):
    here = Path(__file__).parent  # the commands start processes of their own, which need the stand-ins too
    monkeypatch.setenv("PYTHONPATH", f"{here / 'stand-ins'}:{here}")
    code, begun = penpal("pal", "candidate", "--place", "1")
    assert code == 0 and begun["state"] == "working" and begun["person"] is None and begun["place"]["name"] == "Leeuwarden"
    seen = made(begun["candidate"])
    person = seen["person"]
    assert seen["state"] == "ready" and person["name"] == "Margriet" and person["work"] == "mends sails"
    assert len(seen["lines"]) == 6 and seen["portrait"] is None and person["signature"].startswith("data:image/png;base64,")
    assert "by the canal" not in json.dumps(seen), "the soul was shown"

    other = made(penpal("pal", "candidate", "--place", "1")[1]["candidate"])
    assert other["person"]["name"] == "Fenna", "a reroll is somebody else"
    code, born = penpal("pal", "create", "--candidate", begun["candidate"], "--wait")
    assert code == 0 and born["place"] == {k: v for k, v in begun["place"].items() if k not in ("local_time", "weather")}
    setup = store.read_json(data / "penpals/margriet/setup.json")
    assert (setup["name"], setup["age"], setup["work"]) == (person["name"], person["age"], person["work"])
    assert (data / "penpals/margriet/signature.json").exists()
    assert not list((data / "candidates").iterdir())
    for wrong in (begun["candidate"], "../penpals", "x"):
        assert penpal("pal", "candidate", "--id", wrong)[0] == 1
        assert penpal("pal", "create", "--candidate", wrong)[0] == 1


def test_a_candidate_whose_maker_died_has_failed(data):
    candidate, lock = birth.new_candidate(PLACE, True)
    assert birth.shown(candidate)["state"] == "working"
    lock.close()
    assert birth.shown(candidate)["state"] == "failed" and birth.shown(candidate)["error"]
    with pytest.raises(ValueError):
        birth.pick(candidate)
    birth.drop_candidates(3600)
    assert (data / "candidates" / candidate).exists()
    birth.drop_candidates()
    assert not (data / "candidates" / candidate).exists()


def test_a_candidate_picked_cannot_be_picked_again_or_dropped(data):
    candidate, lock = birth.new_candidate(PLACE, False)
    birth.make_candidate(candidate)
    lock.close()
    _, picked = birth.pick(candidate)
    birth.drop_candidates()
    assert penpal("pal", "create", "--candidate", candidate) == (1, {"error": "ValueError: that person is already being born"})
    picked.close()
    birth.drop_candidates()
    with pytest.raises(ValueError, match="no longer here"):
        birth.pick(candidate)


def test_a_portrait_comes_with_the_person_or_not_at_all(data, monkeypatch):
    out = io.BytesIO()
    Image.effect_noise((800, 733), 20).convert("RGB").save(out, "PNG")
    asked = []
    monkeypatch.setattr(models, "portrait", lambda words: asked.append(words) or out.getvalue())
    ids = []
    for wanted in (True, False):
        candidate, lock = birth.new_candidate(PLACE, wanted)
        birth.make_candidate(candidate)
        lock.close()
        ids.append(candidate)
    portrait = birth.shown(ids[0])["portrait"]
    assert portrait.startswith("data:image/jpeg") and len(portrait) < 400_000 and birth.shown(ids[1])["portrait"] is None
    (words,) = asked
    assert all(part in words for part in ("Margriet", "mends sails", "Leeuwarden", "124481", "by the canal", "grey plait"))
    birth.birth("b1", PLACE, ids[0], birth.pick(ids[0])[1])
    assert (data / "penpals/margriet/portrait.png").exists() and (data / "public/margriet/portrait.webp").exists()
    assert len(asked) == 1


def test_codex_paints_with_only_its_picture_tool_and_leaves_nothing(data, tmp_path, monkeypatch):
    fake = tmp_path / "codex"
    fake.write_text(f"""#!{sys.executable}
import json, os, pathlib, sys
from PIL import Image
pathlib.Path({str(tmp_path / 'asked')!r}).write_text(json.dumps([sys.argv, sys.stdin.read()]))
folder = pathlib.Path(os.environ["CODEX_HOME"], "generated_images", "019a-aa00-11")
folder.mkdir(parents=True)
Image.new("RGB", (1310, 1201), "red").save(folder / "exec-1.png")
print(json.dumps({{"type": "thread.started", "thread_id": "019a-aa00-11"}}))
""")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "home"))
    store.change_settings({"provider": {"name": "codex"}})
    with Image.open(io.BytesIO(models.portrait("Somebody."))) as picture:
        assert max(picture.size) == 800
    arguments, words = json.loads((tmp_path / "asked").read_text())
    assert words == "Somebody." and "features.shell_tool=false" in arguments and "read-only" in arguments
    assert "features.image_generation=false" not in arguments
    assert not list((tmp_path / "home/generated_images").iterdir())
    assert penpal("status")[1]["usage"]["total"] == {"calls": 1, "input": 0, "output": 0, "cache_read": 0, "reasoning": 0, "images": 1}


def test_post_marked_seen_is_never_fetched(data, margriet):
    path = data / "inbox/a.txt"
    path.write_text("Dear Margriet")
    (item,) = post.fetch()
    assert penpal("post", "seen", item.source) == (0, {"seen": item.source})
    letters.fetch()
    assert not letters.unsorted() and not path.exists()
    path.write_text("Dear Margriet, again")
    (item,) = post.fetch()
    letters.fetch()
    code, answer = penpal("post", "seen", item.source)
    assert code == 1 and "too late" in answer["error"]


def test_the_card_is_a_published_line(data, margriet):
    margriet.add_to_diary("2099-01-01", "It rained. The sails were wet until the evening came.", True, "r")
    margriet.add_to_diary("2099-01-02", "Kept to myself, and quite long enough to be a line.", False, "r")
    pages.build()
    card = json.loads((data / "public/card.json").read_text())
    assert card == json.loads((data / "public/margriet/card.json").read_text()) == {
        "name": "Margriet", "town": "Leeuwarden", "date": "2099-01-01", "line": "The sails were wet until the evening came.",
    }


def test_status_tells_what_happened(data, margriet, monkeypatch):
    inbox = data / "inbox" / "margriet"
    inbox.mkdir()
    (inbox / "hello.txt").write_text("Dear Margriet,\n\nMy cat is called Pickle.\n\nSam")
    for number in (1, 2):
        run.run(store.new_id())
        if number == 1:
            (inbox / "more.txt").write_text("Dear Margriet,\n\nPickle is well.\n\nSam")
            monkeypatch.setattr(letters, "to_answer", lambda pal: [])
    monkeypatch.setenv("PENPAL_PING", "1")
    assert penpal("run") == (0, {"started": False, "reason": "a run finished under 12 hours ago"})
    monkeypatch.delenv("PENPAL_PING")
    code, status = penpal("status")
    (one,), recent = status["pals"], status["activity"]
    assert one["avatar"] == "/margriet/signature.webp" and status["last_ping"]
    assert one["totals"] | {"last_in": 0, "last_out": 0} == {
        "received": 2, "replied": 1, "waiting": 1, "by_email": 1, "by_paper": 0, "diary_entries": 1, "last_in": 0, "last_out": 0,
    }
    assert status["paper"] == {"enabled": False, "sent_this_month": 0, "cap": 8, "auto_send": False}
    happened = [(one["kind"], one["letter"]) for one in recent]
    assert happened.count(("arrived", "0001")) == happened.count(("sent", "0001")) == happened.count(("answered", "0001")) == 1
    assert ("read", "0002") in happened and ("born", None) in happened and ("arrived", "0000") not in happened
    assert [one["at"] for one in recent] == sorted((one["at"] for one in recent), reverse=True)
    assert all(one["date"] for one in recent if one["kind"] == "diary") and ("sent", "0000") in happened
    said = status["last_run"]["lines"]
    assert {"pal": None, "text": "Looked for new post", "error": None} in said
    assert {"pal": "margriet", "text": "Wrote their diary", "error": None} in said
    words = margriet.read("letters/0001-in.md").strip(), margriet.read("letters/0001-out.md").strip()
    assert not any(part in json.dumps([recent, said, one["totals"]]) for part in words)


def test_paper_counts_once_in_the_totals(data, margriet):
    entry = {"kind": "paper", "received": store.stamp(), "state": "sent", "reply": {
        "status": "sent", "tried_at": store.stamp(), "sent_at": store.stamp(), "payload": {"channel": "paper"},
    }}
    margriet.save_letter("0001", entry)
    totals = overview.totals(margriet, margriet.ledger()["letters"])
    assert totals["received"] == totals["replied"] == totals["by_paper"] == overview.paper()["sent_this_month"] == 1
    assert totals["waiting"] == totals["by_email"] == 0


def test_a_failed_step_is_told_without_what_the_model_said(data, margriet):
    log = {"steps": [
        {"step": "mood", "error": "ModelError: my secret", "at": "x"}, {"step": "mood", "seconds": 1},
        {"step": "privacy check", "error": "Unsafe: my secret", "at": "x"}, {"step": "notes", "seconds": 1},
    ]}
    store.write_json(margriet.dir / "log" / "r.json", log)
    record = {"run": "r", "steps": [{"step": "pen pal margriet", "seconds": 1}]}
    assert overview.lines(record, [margriet]) == [
        {"pal": "margriet", "text": "Settled on a mood", "error": "This did not work."},
        {"pal": "margriet", "text": "Checked the diary for anything private", "error": "This did not work."},
        {"pal": "margriet", "text": "Kept notes", "error": None},
    ]


def test_the_overview_does_without_what_it_cannot_read(data, margriet):
    run_id = store.new_id()
    run.run(run_id)
    for path in (data / "last_ping.json", data / "births/0.json", margriet.dir / "log" / f"{run_id}.json"):
        path.write_text("{")
    margriet.dir.joinpath("ledger.json").write_text("{}")
    assert overview.last_ping() is None and overview.paper()["sent_this_month"] is None
    assert [one["kind"] for one in overview.activity([]) + overview.lines({"run": run_id}, [margriet])] == []


def test_one_pen_pal_for_their_page(data, margriet):
    inbox = data / "inbox" / "margriet"
    inbox.mkdir()
    (inbox / "hello.txt").write_text("Dear Margriet,\n\nMy cat is called Pickle.\n\nSam")
    store.change_settings({"owner": {"postal_address": ["Sam", "Secret Street 1"]}})
    run.run(store.new_id())
    code, shown = penpal("pal", "show", "margriet")
    assert code == 0 and shown["name"] == "Margriet" and shown["totals"]["replied"] == 1 and shown["weather"]["day"]
    intro, letter = shown["letters"]
    assert intro["letter"] == "0000" and intro["in"] is None and intro["out"]["status"] == "sent"
    assert letter["in"]["channel"] == "email" and "Pickle" in letter["in"]["text"] and letter["out"]["text"]
    assert letter["out"]["sent"] and letter["out"]["answered"] and letter["in"]["read"]
    for path in (*letter["in"]["files"], *letter["out"]["pages"], *intro["out"]["pages"]):
        assert (margriet.dir / path).is_file() and not path.endswith(".pdf")
    assert shown["diary"] and shown["diary"][0]["text"] and shown["diary"][0]["published"] is True
    assert {one["pal"] for one in shown["activity"]} == {"margriet"}
    said = json.dumps(shown)
    assert "Secret Street" not in said and "letter.pdf" not in said
    assert margriet.read("SOUL.md").strip() and margriet.read("SOUL.md").strip()[:40] not in said
    assert penpal("pal", "show", "nobody")[0] == 1


def test_the_owner_may_read_and_change_a_soul(data, margriet):
    public = {path: path.read_bytes() for path in (data / "public").rglob("*") if path.is_file()}
    assert penpal("pal", "soul", "margriet") == (0, {"pal": "margriet", "soul": margriet.read("SOUL.md")})
    before = margriet.read("SOUL.md")
    for bad in ("", " \n", "x" * 20_001, "a\0b"):
        assert penpal("pal", "soul", "margriet", "--set", stdin=bad)[0] == 1
    assert margriet.read("SOUL.md") == before
    assert penpal("pal", "soul", "margriet", "--set", stdin="Afraid of geese.\n{braces}") == (0, {"pal": "margriet", "ok": True})
    assert margriet.read("SOUL.md") == "Afraid of geese.\n{braces}\n" and "{braces}" in margriet.system()
    assert penpal("pal", "soul", "../margriet", "--set", stdin="x")[0] == 1
    assert public == {path: path.read_bytes() for path in (data / "public").rglob("*") if path.is_file()}


def test_what_a_provider_says_is_not_passed_on_when_it_was_told_a_soul(monkeypatch):
    said = subprocess.CompletedProcess(["claude"], 1, '{"type":"item","text":"a bear"}\n{"type":"error","message":"a goat"}', "You are afraid of geese.")
    monkeypatch.setattr(models, "_run", lambda *_: said)
    for system, told in (("You are afraid of geese.", False), ("", True)):
        with pytest.raises(models.ModelError) as error:
            models._claude("plan", "hello", system, (), None)
        assert ("geese" in str(error.value)) is ("goat" in str(error.value)) is told and "bear" not in str(error.value)


def test_a_letter_from_the_owner_as_pages(data, margriet):
    scan, photo, text = data / "scan.pdf", data / "photo.png", data / "words.txt"
    blank = [Image.new("RGB", (80, 120), "white") for _ in range(2)]
    blank[0].save(scan, save_all=True, append_images=blank[1:])
    blank[0].save(photo)
    text.write_text("Hello")
    letters.receive(margriet, "inbox:1", "paper", [scan, photo])
    letters.receive(margriet, "inbox:2", "email", [text], "Hello")
    code, first = penpal("letter", "pages", "margriet", "0001")
    assert code == 0 and len(first["pages"]) == 3 and penpal("letter", "pages", "margriet", "0001") == (0, first)
    for page in first["pages"]:
        with Image.open(page) as image:
            assert image.format == "JPEG"
        assert Path(page).is_relative_to(data / "cache")
    assert not list((data / "cache").glob("tmp*"))
    assert penpal("letter", "pages", "margriet", "0002") == (0, {"pages": []})
    assert penpal("letter", "pages", "margriet", "0000") == (0, {"pages": []})
    assert penpal("letter", "pages", "margriet", "0009")[0] == penpal("letter", "pages", "../x", "0001")[0] == 1
    item = post.Item("inbox:3", "paper", [scan], lambda: None)
    letters._set_down(item)
    pile = letters.unsorted()[0].name
    assert len(penpal("unsorted", "pages", pile)[1]["pages"]) == 2 and penpal("unsorted", "pages", "..")[0] == 1
    assert penpal("unsorted", "assign", pile, "margriet")[0] == 0 and not list((data / "cache").glob(f"pages-{pile}"))
