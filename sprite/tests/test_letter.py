import json
import pickle
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pypdfium2
import pytest
from PIL import Image

from penpal import hand
from penpal.hand import LetterTooLong, LineUnfinished, layout, model, render_letter
from penpal.hand.text import normalise, split
from penpal.hand.weights import WEIGHTS

SAMPLE = (Path(__file__).parent / "sample-letter.txt").read_text("utf-8")
ADDRESS = ["Erika Mustermann", "c/o Łukasz", "Große Straße 12a", "10245 Berlin", "Germany"]
LONGEST = "\n\n".join([SAMPLE.strip(), *SAMPLE.strip().split("\n\n")[1:5]])
MM = 300 / 25.4
# Pingen's numbers, written out again so that a slip in layout.py shows.
WINDOW, POSTAGE, EDGE, CORNER = (22, 60, 85.5, 25.5), (20, 40, 89.5, 47.5), 5, (0, 282, 15, 15)
needs_weights = pytest.mark.skipif(not WEIGHTS.exists(), reason="handwriting weights not built")


def scribble(lines, style, bias, seed, line_seeds={}):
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
    return np.array(image.convert("L")) < 215  # the paper's darkest shade is far lighter


def box(x, y, width, height):
    return slice(round(y * MM), round((y + height) * MM)), slice(round(x * MM), round((x + width) * MM))


def check_paper(letter):
    for path in letter.pages:
        assert ink(path).any()
    pages = pdf_pages(letter.pdf)
    (cover, words), (back, blank), *written = pages
    assert len(written) == len(letter.pages)
    for dark, _ in pages:
        dark = dark.copy()
        assert not dark[box(*CORNER)].any(), "ink in the bottom left corner"
        edge = round(EDGE * MM)
        dark[edge:-edge, edge:-edge] = False
        assert not dark.any(), "ink within 5 mm of an edge"
    assert not back.any() and not blank, "the back of the cover is not blank"
    assert all(line in words for line in [*ADDRESS, "From Łucja"])
    assert cover[box(*WINDOW)].any()
    assert cover[box(85, 272, 40, 8)].any() and not cover[box(0, 250, 210, 22)].any(), "no wordmark at the foot"
    cover[box(*WINDOW)] = False
    assert not cover[box(*POSTAGE)].any(), "ink beside the address, inside the zone kept for it"
    assert not any(text for _, text in written), "something typed on the letter itself"


def pdf_pages(path):
    """(where there is ink at 300 dpi, the typed text) of each page, all proven A4."""
    with pypdfium2.PdfDocument(path) as document:
        assert all(page.get_size() == pytest.approx((595.28, 841.89), abs=0.1) for page in document)
        return [
            (page.render(scale=300 / 72, grayscale=True).to_numpy().reshape(3508, -1)[:, :2480] < 250,
             page.get_textpage().get_text_bounded())
            for page in document
        ]


def test_paper_variant_obeys_pingen(fake_hand, tmp_path):
    letter = render_letter(
        SAMPLE, tmp_path, style=0, bias=0.8, variant="paper", recipient=ADDRESS, name="Łucja",
        place="Jiangyou, Sichuan", max_pages=3, seed=1,
    )
    assert len(letter.pages) == 2
    check_paper(letter)
    first = ink(letter.pages[0])
    assert first[: round(30 * MM), : round(110 * MM)].any(), "the letter does not start at the top"
    assert first[box(128, 6, 75, 25)].any(), "no place at the top right"


@pytest.mark.parametrize("size", [(600, 1800), (1800, 600), (40, 40)])
@pytest.mark.parametrize("shade", [20, 240])
def test_cover_portrait(fake_hand, tmp_path, size, shade):
    Image.new("RGB", size, (shade, shade, 255)).save(tmp_path / "portrait.png")
    letter = render_letter(
        "Dear friend,\n\nHello.\n\nLove,\nJan", tmp_path, style=0, bias=0.8, variant="paper", recipient=ADDRESS,
        name="Łucja", place="Łódź, " + "a very long country " * 8, portrait=tmp_path / "portrait.png", colour=True,
    )
    check_paper(letter)
    with pypdfium2.PdfDocument(letter.pdf) as document:
        cover = document[0].render(scale=4).to_numpy()[: round(250 / 25.4 * 72 * 4), :, 2::-1].astype(int)
        assert "Łódź" in document[0].get_textpage().get_text_bounded()
    blue = (cover[:, :, 2] - cover[:, :, 0] > 10).nonzero() if shade == 240 else (np.ptp(cover, axis=2) > 200).nonzero()
    top, bottom, left, right = (f(axis) / 4 * 25.4 / 72 for axis in blue for f in (np.min, np.max))
    assert abs(top - 122) < 0.5 and abs(left + right - 210) < 1
    assert bottom - top < 101.5 and right - left < 110.5 and (bottom - top > 100.5 or right - left > 109.5)
    inside = cover[blue[0].min() : blue[0].max(), blue[1].min() : blue[1].max()]
    signature = (inside.min(axis=2) > 250) if shade == 20 else (inside.max(axis=2) < 120)
    assert signature.any() and not signature[: len(signature) // 2].any(), "not signed at the bottom"
    assert not signature[:, : round(signature.shape[1] * 0.5)].any(), "the signature is too wide"


def test_cover_without_a_portrait(fake_hand, tmp_path):
    text = "Dear friend,\n\nHello.\n\nLove,\nJan"
    how = dict(style=0, bias=0.8, variant="paper", recipient=ADDRESS, name="Łucja", place="Łódź, Poland")
    check_paper(render_letter(text, tmp_path, **how))
    grey = render_letter(text, tmp_path, **how, seed=1)
    assert pdf_pages(grey.pdf)[0][0][round(127 * MM) : round(150 * MM)].any(), "no signature"
    assert np.ptp(np.array(Image.open(grey.pages[0]).convert("RGB")), axis=2).max() < 20
    blue = render_letter(text, tmp_path, **how, seed=1, colour=True)
    assert np.ptp(np.array(Image.open(blue.pages[0]).convert("RGB")), axis=2).max() > 50
    check_paper(render_letter("One long line that nobody signs at its end.", tmp_path, **how))


def test_plain_variant_starts_at_the_top(fake_hand, tmp_path):
    letter = render_letter("Dear friend,\n\nHello.\n\nLove,\nJan", tmp_path, style=0, bias=0.8)
    assert [p.name for p in letter.pages] == ["page-1.png"]
    assert letter.pdf.exists()
    assert ink(letter.pages[0])[: round(60 * MM)].any()
    assert [text for _, text in pdf_pages(letter.pdf)] == [""], "no cover, nothing typed"
    assert b"Helvetica" not in letter.pdf.read_bytes()


def test_the_paper_is_textured_on_screen_only(fake_hand, tmp_path):
    text = "Dear friend,\n\nHello.\n\nLove,\nJan"
    for variant, how in (("plain", {}), ("paper", {"recipient": ADDRESS, "name": "Jan"})):
        letter = render_letter(text, tmp_path / "a", style=0, bias=0.8, seed=1, variant=variant, **how)
        bare = render_letter(text, tmp_path / "b", style=0, bias=0.8, seed=1, variant=variant, texture=False, **how)
        assert letter.pdf.read_bytes() == bare.pdf.read_bytes()
        with pypdfium2.PdfDocument(letter.pdf) as document:
            assert all((page.render().to_numpy() == 255).mean() > 0.95 for page in document), "the PDF is not white"
        foot = [np.array(Image.open(of.pages[0]).convert("RGB"))[-300:].astype(int) for of in (letter, bare)]
        assert (foot[1] == 255).all() and len(np.unique(foot[0].reshape(-1, 3), axis=0)) > 1
        assert (foot[0].min(axis=(0, 1)) > 220).all() and (foot[0][..., 0] > foot[0][..., 2]).all(), "not light and warm"
        assert (ink(letter.pages[0]) == ink(bare.pages[0])).mean() > 0.999


def test_the_texture_has_no_seams():
    tile = np.array(layout.TEXTURE.convert("L")).astype(int)
    for turned in (tile, tile.T):
        steps = np.abs(np.diff(turned, axis=0)).mean(axis=1)
        assert np.abs(turned[0] - turned[-1]).mean() <= steps.max()


def test_the_texture_is_read_before_threads_share_it():
    read = "from penpal.hand import layout; assert layout.TEXTURE.fp is None"
    subprocess.run([sys.executable, "-c", read], check=True)


def rounded(points):
    """The curve through the points, as the README says."""
    if len(points) < 4:
        return points
    p0, p1, p2, p3 = np.vstack([points[:1], points[:-2]]), points[:-1], points[1:], np.vstack([points[2:], points[-1:]])
    steps = [p1 + t / 2 * (p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0))) for t in (0, 0.25, 0.5, 0.75)]
    return np.vstack([np.stack(steps, axis=1).reshape(-1, 2), points[-1:]])


def test_the_strokes_are_those_drawn(fake_hand, tmp_path, monkeypatch):
    drawn, arrange = [], layout.arrange
    monkeypatch.setattr(layout, "arrange", lambda *args: drawn.append(arrange(*args)) or drawn[-1])
    for variant, how in (("plain", {}), ("paper", {"recipient": ADDRESS, "name": "Jan", "place": "Delft, Netherlands"})):
        letter = render_letter(SAMPLE, tmp_path, style=0, bias=0.8, seed=1, variant=variant, max_pages=4, **how)
        assert len(letter.pages) == len(drawn[-1]) > 1
        for path, strokes in zip(letter.pages, drawn[-1]):
            page = json.loads(path.with_suffix(".json").read_text())
            assert (page["size"], page["pen_width"], tuple(page["ink"])) == (
                [210, 297], layout.PEN_WIDTH, layout.BLUE if variant == "plain" else layout.BLACK)
            assert len(page["strokes"]) == len(strokes)
            for kept, stroke in zip(page["strokes"], strokes):
                assert np.allclose(rounded(np.array(kept)), stroke, atol=0.01)


def test_short_strokes_are_kept_whole(tmp_path):
    raw = [np.array([[3, 1], [3, 5], [7, 5], [8, 2], [9, 4]][:n], float) for n in (1, 2, 3, 4, 5)]
    layout.save_strokes(tmp_path / "page-1.json", [layout.smooth(stroke) for stroke in raw], layout.BLUE)
    kept = json.loads((tmp_path / "page-1.json").read_text())["strokes"]
    assert [len(stroke) for stroke in kept] == [1, 2, 3, 4, 5]
    for points, stroke in zip(kept, raw):
        assert np.allclose(rounded(np.array(points)), layout.smooth(stroke), atol=0.01)


def check_email(letter):
    """Four pages and the PDF, base64-encoded, fit in AgentMail's 6 MB with room for the text."""
    assert len(letter.pages) == 4
    assert sum(path.stat().st_size for path in [*letter.pages, letter.pdf]) * 4 / 3 < 5_500_000


def test_full_letter_fits_in_an_email(fake_hand, tmp_path):
    check_email(render_letter(LONGEST, tmp_path, style=0, bias=0.8, max_pages=4, seed=1))


def test_rerender_removes_stale_pages(fake_hand, tmp_path):
    render_letter(SAMPLE, tmp_path, style=0, bias=0.8, max_pages=3)
    render_letter("Hello.", tmp_path, style=0, bias=0.8)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["letter.pdf", "page-1.json", "page-1.png"]


@pytest.mark.parametrize("max_pages, pages", [(1, 2), (2, 3), (3, 4), (4, 5)])
def test_too_many_pages(no_hand, tmp_path, max_pages, pages):
    text = "hello\n" * (27 * max_pages + 5)
    for how in ({}, {"variant": "paper", "recipient": ADDRESS, "name": "Jan"}):
        with pytest.raises(LetterTooLong, match=f"{pages} pages; the limit is {max_pages}"):
            render_letter(text, tmp_path, style=0, bias=0.8, max_pages=max_pages, **how)
    assert not any(tmp_path.iterdir())


def prose(words):
    """A letter of that many words, in ordinary paragraphs."""
    body = (SAMPLE.split("\n\n", 1)[1].rsplit("\n\n", 2)[0].split() * 3)[: words - 5]
    paragraphs = [" ".join(body[i : i + 45]) for i in range(0, len(body), 45)]
    return "\n\n".join(["Dear friend,", *paragraphs, "With love,", "Margriet"])


@pytest.mark.parametrize("variant", hand.WORDS_PER_PAGE)
@pytest.mark.parametrize("max_pages", [1, 2, 3, 4])
@pytest.mark.parametrize("longer", ["", "s"])  # the sample's words are short, at 4 letters
def test_words_per_page_fit(variant, max_pages, longer):
    text = normalise(re.sub(r"\w+", rf"\g<0>{longer}", prose(max_pages * hand.WORDS_PER_PAGE[variant])))
    spots = layout.lay_out(*split(text), variant, "Jiangyou, Sichuan" if variant == "paper" else None)
    assert layout.count_pages(spots) <= max_pages
    assert spots[-1].baseline > 0.5 * layout.PAGE_H, "most of the last page is blank"
    written = " ".join(spot.text for spot in spots[variant == "paper" :]).split()
    assert written == text.split(), "words lost or reordered"


def test_a_short_last_page_is_avoided():
    """A few words too many are fitted in by spacing, or take some lines of the page before with them."""
    for variant, place in (("plain", None), ("paper", "Jiangyou")):
        for words in range(100, 700, 5):
            text = normalise(prose(words))
            spots = layout.lay_out(*split(text), variant, place)
            pages = [spot.page for spot in spots]
            assert pages[-1] == 0 or pages.count(pages[-1]) >= 5, (variant, words)
            assert " ".join(spot.text for spot in spots[bool(place) :]).split() == text.split()


def test_smoothing_stays_inside_the_line():
    x = np.array([0, 0, 0, 0, 30, 32, 34, 36, 38, 40.0])
    y = np.array([0, 1, 2, 3, 4, 5, 4, 3, 2, 1.0])
    moves = np.stack([np.diff(x, prepend=0), np.diff(y, prepend=0), np.zeros(10)], axis=1)
    assert min(stroke[:, 0].min() for stroke in layout.trace(moves)) == 0


def test_a_long_place_does_not_shrink_the_letter():
    sources = split("Dear friend,\n\nI hope your day went well.\n\nWarmly,\nJan")
    heights = []
    for place in ("Jiangyou", "The hills on the eastern slopes of the mountains " * 4):
        spots = layout.lay_out(*sources, "paper", place)
        drawn = scribble([spot.text for spot in spots], 0, 0.8, 1)
        drawn[0] = np.array([[0, 0, 0], [9.0 * len(place), 1, 0]])
        pages = layout.arrange(drawn, spots, np.random.default_rng(1))
        heights.append(np.ptp(pages[0][-1][:, 1]))
    assert heights[0] == pytest.approx(heights[1], rel=0.05)


@pytest.mark.parametrize(
    "change",
    [
        {"style": 13}, {"bias": 0.5}, {"bias": float("nan")}, {"variant": "fax"}, {"variant": "paper"}, {"text": " 😀 "},
        {"recipient": ADDRESS}, {"place": "Jiangyou"}, {"name": "Jan"}, {"portrait": "x.png"}, {"colour": True},
        {"max_pages": 0}, {"max_pages": 5}, {"line_seeds": {1: 1}}, {"line_seeds": {-1: 1}}, {"line_seeds": {0: 1, "0": 1}},
        {"variant": "paper", "recipient": ADDRESS}, {"variant": "paper", "name": "Jan"},
        *(
            {"variant": "paper", "name": name, "recipient": recipient} for name, recipient in [
                ("\u0378", ADDRESS), ("Jan", "Erika, Berlin"), ("Jan", ["  "]), ("Jan", ["Erika", "\u0378"]),
                ("Jan", ["line"] * 7), ("Jan", ["W" * 60]),
            ]
        ),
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
def test_one_line_drawn_anew():
    lines = ["Your letter came on Thursday, a little bent", "and I read it twice", "standing up in the hall", "Love,", "Jan"]
    before = model.draw_lines(lines, 0, 0.8, 1)
    after = model.draw_lines(lines, 0, 0.8, 1, {1: 5})
    assert [np.array_equal(a, b) for a, b in zip(before, after)] == [True, False, True, True, True]
    alone = model.draw_lines(lines[:1], 0, 0.8, 1)
    assert np.array_equal(before[0], alone[0]), "a line depends on the lines drawn with it"


def test_the_lines_come_back_in_drawing_order(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(hand, "draw_lines", lambda *how: asked.append(how) or scribble(*how))
    letter = render_letter(
        "Dear friend,\n\nHello.\n\nLove,\nJan", tmp_path, style=0, bias=0.8, variant="paper", recipient=ADDRESS, name="Jan", place="Gypsy",
        seed=1, line_seeds={0: 5},
    )
    assert letter.lines == ["Gypsy", "Dear friend,", "Hello.", "Love,", "Jan"]
    assert asked == [(letter.lines, 0, 0.8, 1, {0: 5})]


@needs_weights
def test_real_letter(tmp_path):
    text = "Dear friend,\n\nIt rained all night.\n\nLove,\nMargriet"
    draw = lambda name, seed: render_letter(
        text, tmp_path / name, style=0, bias=0.9, variant="paper", recipient=ADDRESS, name="Łucja", seed=seed
    )
    one, two, three = draw("a", 1), draw("b", 1), draw("c", None)
    check_paper(one)
    assert one.pages[0].read_bytes() == two.pages[0].read_bytes()
    assert one.pdf.read_bytes() == two.pdf.read_bytes()
    assert one.pages[0].read_bytes() != three.pages[0].read_bytes()


@needs_weights
@pytest.mark.parametrize("style", [7, 8])
def test_real_full_letter_fits_in_an_email(tmp_path, style):
    check_email(render_letter(LONGEST, tmp_path, style=style, bias=0.6, max_pages=4, seed=1))
