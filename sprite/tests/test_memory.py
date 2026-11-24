"""Pinecone with made-up answers: no keys, no network."""

import io
import json
import sqlite3
import urllib.error
import urllib.parse

import pytest

from penpal import birth, memory, pal as pals, paper, store

from conftest import PLACE

GATEWAY = "https://api.sprites.dev/v1/gateway/pinecone/made-up"


class Index:
    def __init__(self, monkeypatch):
        self.kept, self.down, self.asked = {}, False, []
        monkeypatch.setattr(paper, "_open", self.open)

    def open(self, request, timeout):
        assert request.full_url.startswith(GATEWAY) and "/indexes/letterborn/records/namespaces/" in request.full_url and not request.has_header("Authorization")
        if self.down:
            raise urllib.error.HTTPError(request.full_url, 503, "Down", {}, io.BytesIO(b""))
        namespace, do = request.full_url.split("/namespaces/")[1].split("/")
        kept = self.kept.setdefault(urllib.parse.unquote(namespace), {})
        if do == "upsert":
            for line in request.data.decode().splitlines():
                record = json.loads(line)
                kept[record["_id"]] = record
            return io.BytesIO(b"")
        self.asked.append(json.loads(request.data)["query"])
        hits = [{"fields": {"name": r["name"], "text": r["text"]}} for r in kept.values()][: self.asked[-1]["top_k"]]
        return io.BytesIO(json.dumps({"result": {"hits": hits}}).encode())


@pytest.fixture
def index(margriet, monkeypatch):
    store.change_settings({"pinecone": {"connector": GATEWAY}})
    return Index(monkeypatch)


def test_everything_written_so_far_is_kept_and_found(index, margriet):
    store.write(margriet.dir / "letters" / "0001-in.md", "Dear Margriet,\n\nMy sister Anna marries in May.\n")
    memory.store(margriet, "letter in", "0001", "the file has it")
    kept = index.kept[margriet.setup["id"]]
    assert kept["0001-in#0"]["text"] == "Dear Margriet,\n\nMy sister Anna marries in May."
    assert any(name.startswith("0000-out#") for name in kept)  # the intro letter, from before
    assert not any("<!--" in record["text"] or "SOUL" in record["name"] for record in kept.values())
    assert any("Anna" in passage for passage in memory.search(margriet, "a wedding", 99))
    assert index.asked[-1]["inputs"] == {"text": "a wedding"}


def test_only_what_changed_goes_again(index, margriet):
    memory.store(margriet, "diary", "today", "")
    index.kept.clear()
    memory.store(margriet, "diary", "today", "")
    assert not index.kept
    margriet.save_gossip([("The bridge is open.", margriet.today(), "https://news.test/1")])
    memory.store(margriet, "gossip", "https://news.test/1", "The bridge is open.")
    memory.store(margriet, "gossip", "https://news.test/1", "The bridge is open.")
    [record] = index.kept[margriet.setup["id"]].values()
    assert record["text"] == "The bridge is open." and record["name"].startswith("heard in town on ")


def test_another_account_gets_everything(index, margriet):
    memory.store(margriet, "diary", "today", "")
    index.kept.clear()
    store.change_settings({"pinecone": {"connector": f"{GATEWAY}-2"}})
    memory.store(margriet, "diary", "today", "")
    assert index.kept[margriet.setup["id"]]


def test_a_day_it_was_down_is_made_good(index, margriet):
    store.write(margriet.dir / "letters" / "0001-in.md", "My sister Anna marries in May.\n")
    index.down = True
    with pytest.raises(OSError):
        memory.store(margriet, "letter in", "0001", "")
    assert memory.search(margriet, "Will the sister marry?") == ["0001-in: My sister Anna marries in May."]  # rereads its files
    index.down = False
    memory.store(margriet, "diary", "tomorrow", "")
    assert "0001-in#0" in index.kept[margriet.setup["id"]]


def test_what_pinecone_lacks_is_reread(index, margriet):
    memory.store(margriet, "diary", "today", "")
    store.write(margriet.dir / "letters" / "0001-in.md", "My sister Anna marries in May.\n")
    found = memory.search(margriet, "Will the sister marry?", 1)
    assert found[0].startswith("0000-out: ") and found[1:] == ["0001-in: My sister Anna marries in May."]
    memory.store(margriet, "letter in", "0001", "")
    assert len(memory.search(margriet, "Will the sister marry?", 1)) == 1, "not what Pinecone has"


def test_no_attachments_no_summary_and_no_reply_the_owner_may_stop(index, margriet):
    (margriet.dir / "letters" / "0001-in-notes.md").write_bytes(b"caf\xe9")
    store.write(margriet.dir / "letters" / "0001-out.md", "The king came to tea.\n")
    store.write(margriet.dir / "diary" / "summary.md", "A quiet year.\n")
    entry = {"state": "answered", "reply": {"unfit": "no source for the king"}}
    margriet.save_letter("0001", entry)
    memory.store(margriet, "diary", "today", "")
    kept = index.kept[margriet.setup["id"]]
    assert "0000-out#0" in kept and not any(key.startswith(("0001", "summary")) for key in kept)
    margriet.save_letter("0001", entry | {"state": "sent"})
    memory.store(margriet, "diary", "today", "")
    assert "0001-out#0" in kept


def test_a_malformed_hit_is_not_a_memory(index, margriet, monkeypatch):
    hit = {"fields": {"name": None, "text": []}}
    monkeypatch.setattr(paper, "_open", lambda *a, **k: io.BytesIO(json.dumps({"result": {"hits": [hit]}}).encode()))
    store.write(margriet.dir / "letters" / "0001-in.md", "My sister Anna marries in May.\n")
    assert memory.search(margriet, "Will the sister marry?") == ["0001-in: My sister Anna marries in May."]


def test_an_empty_memory_is_made_from_the_files(index, margriet):
    store.write(margriet.dir / "letters" / "0001-in.md", "My sister Anna marries in May.\n")
    assert memory.search(margriet, "Will the sister marry?") == ["0001-in: My sister Anna marries in May."]


@pytest.fixture
def local(index, margriet):
    store.change_settings({"pinecone": {"connector": None}})
    return lambda query, limit=4: memory.search(margriet, query, limit)


def test_without_the_connector_it_is_in_sqlite(index, local, margriet, data):
    store.write(margriet.dir / "letters" / "0001-in.md", "Dear Margriet,\n\nMy sister Anna marries in May.\n")
    margriet.save_gossip([("The bridge is open.", margriet.today(), "https://news.test/1")])
    memory.store(margriet, "gossip", "x", "The bridge is open.")
    assert not index.kept and not index.asked and not (margriet.dir / "memory.json").exists()
    assert local("marrying, sisters") == ["0001-in: Dear Margriet,\n\nMy sister Anna marries in May."]
    margriet.save_gossip([])
    assert local("bridges") == [f"heard in town on {margriet.today()}: The bridge is open."], "talk is remembered when it is over"
    assert local('" OR NEAR( sis*') == [] and local("a b c") == []
    whole = (data / "memory.db").read_bytes()
    for broken in (b"not a database " * 99, whole[:4096] + b"?" * (len(whole) - 4096)):
        (data / "memory.db").write_bytes(broken)
        (data / "memory.db-journal").write_bytes(b"of the old one")
        assert local("sister Anna"), "a broken one is made again"
        memory.store(margriet, "diary", "x", "")


def test_what_is_changed_or_stopped_is_so_in_sqlite(local, margriet):
    path = margriet.dir / "letters" / "0001-out.md"
    store.write(path, "The walrus came to supper.\n")
    assert len(local("walrus")) == 1
    store.write(path, "The heron came to supper.\n")
    assert not local("walrus") and len(local("heron")) == 1
    margriet.save_letter("0001", {"kind": "email", "state": "discarded", "reply": {}})
    assert not local("heron")


def test_nobody_remembers_for_another(local, margriet, answers, data):
    fenna = pals.named(birth.birth(store.new_id(), PLACE)["pal"])
    store.write(margriet.dir / "letters" / "0001-in.md", "The walrus came to supper.\n")
    store.write(fenna.dir / "letters" / "0001-in.md", "The heron came to supper.\n")
    assert local("walrus") and not memory.search(fenna, "walrus") and len(memory.search(fenna, "heron")) == 1
    store.write(margriet.dir / "letters" / "0001-in.md", "The otter came to supper.\n")
    assert local("otter") and not local("walrus")
    with sqlite3.connect(data / "memory.db") as db:
        assert db.execute("SELECT count(*) FROM passages WHERE passages MATCH 'heron'").fetchone() == (1,)


def test_a_busy_memory_costs_no_letter(local, margriet, monkeypatch):
    def busy(*_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(memory, "_index", busy)
    assert local("walrus") == []


def test_passages_fit_and_lose_nothing():
    text = "\n\n".join(["word " * 50] * 30 + ["x" * 2500])
    parts = memory._passages(text)
    assert max(map(len, parts)) <= memory.PASSAGE
    assert "".join("".join(parts).split()) == "".join(text.split())
