"""Pinecone with made-up answers: no keys, no network."""

import io
import json
import urllib.error
import urllib.parse

import pytest

from penpal import memory, paper, store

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


def test_an_empty_memory_rereads_the_files(index, margriet):
    store.write(margriet.dir / "letters" / "0001-in.md", "My sister Anna marries in May.\n")
    assert memory.search(margriet, "Will the sister marry?") == ["0001-in: My sister Anna marries in May."]


def test_without_the_connector_the_files_are_reread(index, margriet):
    store.change_settings({"pinecone": {"connector": None}})
    memory.store(margriet, "gossip", "x", "The bridge is open.")
    assert not index.kept and not (margriet.dir / "memory.json").exists()


def test_passages_fit_and_lose_nothing():
    text = "\n\n".join(["word " * 50] * 30 + ["x" * 2500])
    parts = memory._passages(text)
    assert max(map(len, parts)) <= memory.PASSAGE
    assert "".join("".join(parts).split()) == "".join(text.split())
