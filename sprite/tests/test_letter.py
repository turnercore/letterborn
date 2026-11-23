import base64
import pickle
import re
import subprocess
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from penpal import hand
from penpal.hand import LetterTooLong, LineUnfinished, layout, model, render_letter
from penpal.hand.weights import WEIGHTS

SAMPLE = (Path(__file__).parent / "sample-letter.txt").read_text("utf-8")
ADDRESS = ["Erika Mustermann", "c/o Łukasz", "Große Straße 12a", "10245 Berlin", "Germany"]
MM = 300 / 25.4
# Pingen's numbers, written out again so that a slip in layout.py shows.
WINDOW, POSTAGE, EDGE, CORNER = (22, 60, 85.5, 25.5), (20, 40, 89.5, 47.5), 5, (0, 282, 15, 15)
needs_weights = pytest.mark.skipif(not WEIGHTS.exists(), reason="handwriting weights not built")


def scribble(lines, style, bias, seed):
    """Stands in for the model: zigzags, some of them far too wide or tall."""
    rng = np.random.default_rng(seed)
    drawn = []
    for i, line in enumerate(lines):
        n = 20 * len(line)
        moves = np.zeros((n, 3))
        moves[:, 0] = 0.4 * rng.uniform(0.7, 1.6)
        moves[:, 1] = np.where(np.arange(n) % 2, 1, -1) * (80 if i % 7 == 0 else 20)
        moves[9::10, 2] = 1
        drawn.append(moves)
    return drawn


@pytest.fixture
def fake_hand(monkeypatch):
    monkeypatch.setattr(hand, "draw_lines", scribble)


@pytest.fixture
def no_hand(monkeypatch):
    def draw(*_):
        raise AssertionError("should not draw")

    monkeypatch.setattr(hand, "draw_lines", draw)


def test_a_line_never_finished_is_an_error(monkeypatch, tmp_path):
    def run(args, input, **_):
        lines = pickle.loads(input)[0]
        output = pickle.dumps([(np.ones((9, 3)), np.inf)] * len(lines))
        return subprocess.CompletedProcess(args, 0, output, b"")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(model, "WEIGHTS", Path(__file__))
    with pytest.raises(LineUnfinished):
        render_letter("Hello.", tmp_path, style=0, bias=0.8)
    assert not any(tmp_path.iterdir())


def ink(path):
    image = Image.open(path)
    assert image.size == (2480, 3508)
    assert image.info["dpi"] == pytest.approx((300, 300), abs=0.1)
    return np.array(image.convert("L")) < 250


def box(x, y, width, height):
    return slice(round(y * MM), round((y + height) * MM)), slice(round(x * MM), round((x + width) * MM))


def check_paper(letter):
    for path in letter.pages:
        dark = ink(path)
        edge = round(EDGE * MM)
        inner = dark[edge:-edge, edge:-edge]
        assert inner.any() and inner.sum() == dark.sum(), "ink within 5 mm of an edge"
        assert not dark[box(*CORNER)].any(), "ink in the bottom left corner"
    first = ink(letter.pages[0])
    assert not first[: round(sum(POSTAGE[1::2]) * MM)].any(), "the address is for the PDF only"
    assert first.any(), "no handwriting on page 1"

    content = pdf_pages(letter.pdf)
    assert len(content) == len(letter.pages)
    x, y, width, height = (v * 72 / 25.4 for v in WINDOW)
    zone_x, zone_y, zone_w, zone_h = (v * 72 / 25.4 for v in POSTAGE)
    page_h = layout.PAGE_H * 72 / 25.4
    texts = re.findall(r"1 0 0 1 (\S+) (\S+) Tm .*?/F\S+ (\S+) Tf", content[0])
    assert len(texts) == len(ADDRESS)
    for tx, ty, size in texts:
        assert 10 <= float(size) <= 12
        assert x <= float(tx) <= x + width
        assert y + float(size) * 0.7 <= page_h - float(ty) <= y + height - float(size) * 0.2
    assert not any(" Tj" in page for page in content[1:])
    for number, page in enumerate(content):
        points = np.array(re.findall(r"(\S+) (\S+) [ml]\b", page), float)
        points[:, 1] = page_h - points[:, 1]
        edge = EDGE * 72 / 25.4
        assert len(points) and points.min() > edge
        assert points[:, 0].max() < 210 * 72 / 25.4 - edge and points[:, 1].max() < page_h - edge
        _, corner_y, corner_w, _ = (v * 72 / 25.4 for v in CORNER)
        assert not ((points[:, 0] < corner_w) & (points[:, 1] > corner_y)).any()
        if number == 0:
            px, py = points.T
            assert not ((px < zone_x + zone_w) & (py > zone_y) & (py < zone_y + zone_h)).any()


def pdf_pages(path):
    """The drawing commands of each page, and proof the pages are A4."""
    data = path.read_bytes()
    boxes = re.findall(rb"/MediaBox \[ 0 0 (\S+) (\S+) \]", data)
    assert boxes and all((float(w), float(h)) == pytest.approx((595.28, 841.89), abs=0.1) for w, h in boxes)
    streams = re.findall(rb"/ASCII85Decode /FlateDecode \].*?stream\r?\n(.*?~>)endstream", data, re.S)
    decoded = [zlib.decompress(base64.a85decode(b"<~" + s, adobe=True)) for s in streams]
    return [d.decode("latin-1") for d in decoded if b"RG" in d]


def test_paper_variant_obeys_pingen(fake_hand, tmp_path):
    letter = render_letter(SAMPLE, tmp_path, style=0, bias=0.8, variant="paper", recipient=ADDRESS, seed=1)
    assert len(letter.pages) == 3
    check_paper(letter)


def test_plain_variant_starts_at_the_top(fake_hand, tmp_path):
    letter = render_letter("Dear friend,\n\nHello.\n\nLove,\nJan", tmp_path, style=0, bias=0.8)
    assert [p.name for p in letter.pages] == ["page-1.png"]
    assert letter.pdf.exists()
    assert ink(letter.pages[0])[: round(60 * MM)].any()
    assert not any("Tj" in page for page in pdf_pages(letter.pdf))
    assert b"Helvetica" not in letter.pdf.read_bytes()


def check_email(letter):
    """Three pages and the PDF, base64-encoded, leave a third of AgentMail's 6 MB free."""
    assert len(letter.pages) == 3
    assert sum(path.stat().st_size for path in [*letter.pages, letter.pdf]) * 4 / 3 < 4_000_000


def test_full_letter_fits_in_an_email(fake_hand, tmp_path):
    check_email(render_letter(SAMPLE, tmp_path, style=0, bias=0.8, seed=1))


def test_rerender_removes_stale_pages(fake_hand, tmp_path):
    render_letter(SAMPLE, tmp_path, style=0, bias=0.8)
    render_letter("Hello.", tmp_path, style=0, bias=0.8)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["letter.pdf", "page-1.png"]


def test_too_many_words(no_hand, tmp_path):
    with pytest.raises(LetterTooLong, match="451 words; the limit is 450"):
        render_letter("hello " * 451, tmp_path, style=0, bias=0.8)
    assert not any(tmp_path.iterdir())


def test_a_split_word_counts_once(fake_hand, tmp_path):
    render_letter("Hi " * 449 + "a" * 46, tmp_path, style=0, bias=0.8)


def test_too_many_pages(no_hand, tmp_path):
    with pytest.raises(LetterTooLong, match="4 pages; the limit is 3"):
        render_letter("hello\n" * 75, tmp_path, style=0, bias=0.8, variant="paper", recipient=ADDRESS)
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize(
    "change",
    [
        {"style": 13}, {"bias": 0.5}, {"bias": float("nan")}, {"variant": "fax"}, {"variant": "paper"}, {"text": " 😀 "},
        {"recipient": ADDRESS}, {"variant": "paper", "recipient": "Erika, Berlin"},
        {"variant": "paper", "recipient": ["  "]}, {"variant": "paper", "recipient": ["Erika", "\u0378"]},
        {"variant": "paper", "recipient": ["line"] * 7}, {"variant": "paper", "recipient": ["W" * 60]},
    ],
)
def test_bad_requests(no_hand, tmp_path, change):
    request = {"text": "Hello.", "style": 0, "bias": 0.8} | change
    with pytest.raises(ValueError):
        render_letter(request.pop("text"), tmp_path, **request)


def test_address_letters_missing_from_the_font():
    _, lines = layout.lay_out_address(["Große Straße", "Иван"])
    assert [text for text, _, _ in lines] == ["Große Straße", "Ivan"]


@needs_weights
def test_real_letter(tmp_path):
    text = "Dear friend,\n\nIt rained all night.\n\nLove,\nMargriet"
    draw = lambda name, seed: render_letter(
        text, tmp_path / name, style=0, bias=0.9, variant="paper", recipient=ADDRESS, seed=seed
    )
    one, two, three = draw("a", 1), draw("b", 1), draw("c", None)
    check_paper(one)
    assert one.pages[0].read_bytes() == two.pages[0].read_bytes()
    assert one.pdf.read_bytes() == two.pdf.read_bytes()
    assert one.pages[0].read_bytes() != three.pages[0].read_bytes()


@needs_weights
@pytest.mark.parametrize("style", [7, 8])
def test_real_full_letter_fits_in_an_email(tmp_path, style):
    check_email(render_letter(SAMPLE, tmp_path, style=style, bias=0.6, seed=1))
