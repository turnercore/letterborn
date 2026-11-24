"""Letters in handwriting: text and a pen pal's hand in, finished pages out."""

from pathlib import Path
from typing import NamedTuple

import numpy as np

from . import layout
from .model import LineUnfinished, WeightsMissing, draw_lines
from .text import normalise, split
from .weights import N_STYLES

__all__ = [
    "Letter", "LetterTooLong", "LineUnfinished", "RELIABLE_STYLES", "WORDS_PER_PAGE", "WeightsMissing",
    "render_letter",
]

MOST_PAGES = 4
# What surely fits, for a letter of ordinary paragraphs.
WORDS_PER_PAGE = {"plain": 130, "paper": 150}
# Style 2 is the one joined-up hand, and it garbles far more lines than the others.
RELIABLE_STYLES = tuple(i for i in range(N_STYLES) if i != 2)


class Letter(NamedTuple):
    pages: list[Path]
    pdf: Path
    lines: list[str]  # as written, in the order they are drawn: the place first, if there is one


class LetterTooLong(ValueError):
    """The text needs more than `max_pages`. Nothing was drawn or written."""


def render_letter(
    text, out_dir, *, style, bias, variant="plain", recipient=None, name=None, place=None, portrait=None, colour=False,
    max_pages=2, seed=None, line_seeds={}, texture=True,
):
    """Write `text` by hand into page-1.png, ... and letter.pdf in `out_dir`, with each page's strokes in page-1.json, ...

    A newline starts a new line and a blank line a new paragraph. The last short line
    before any P.S. is the signature, and is written larger.

    style: 0 to 12. bias: 0.6 (loose) to 0.95 (tidy).
    variant: "plain" for email, or "paper" for Pingen, which needs `recipient`, the postal
    address as a list of lines, and `name`, who the letter is from. Its PDF is a cover sheet,
    the cover's blank back and then the letter. The page images are of the letter only.
    place: where a paper letter was written, put at its top right and on the cover.
    portrait: an image file for the cover, which the letter's own signature goes on.
    colour: a paper letter in blue ink with the portrait in colour, not black and grey.
    max_pages: 1 to 4, not counting the cover. Lines are spaced to fill the pages used, as far as looks natural.
    seed: the same seed, text and hand give the same pages; None is different every time.
    line_seeds: {index in Letter.lines: seed} draws those lines anew. With the same seed, text and
    hand, every other line keeps its shape; the size of the whole letter may change a little.

    texture: paper behind the ink on the page images, which are only for screens. The PDF never has it.

    Raises LetterTooLong, before drawing anything, if the text needs more than max_pages
    pages; it never shortens a letter. Raises LineUnfinished, before writing anything,
    if the model cannot draw some line to its end.
    """
    if style not in range(N_STYLES):
        raise ValueError(f"style must be 0 to {N_STYLES - 1}, not {style!r}")
    if not 0.6 <= bias <= 0.95:
        raise ValueError(f"bias must be 0.6 to 0.95, not {bias!r}")
    if variant not in layout.TOP:
        raise ValueError(f"variant must be 'plain' or 'paper', not {variant!r}")
    if max_pages not in range(1, MOST_PAGES + 1):
        raise ValueError(f"max_pages must be 1 to {MOST_PAGES}, not {max_pages!r}")
    if isinstance(recipient, str):
        raise ValueError("recipient must be a list of address lines, not one string")
    if (variant == "paper") != bool(recipient):
        raise ValueError("a paper letter needs a recipient, and a plain one must not have one")
    if (variant == "paper") != bool(name):
        raise ValueError("a paper letter needs a name, and a plain one must not have one")
    if variant != "paper" and (place or portrait or colour):
        raise ValueError("only a paper letter takes a place, a portrait or colour")
    if name and not layout.printable(name, layout.BESLEY):
        raise ValueError("the name cannot be printed")
    picture = layout.open_portrait(portrait, colour) if portrait else None
    address = layout.lay_out_address(recipient) if recipient else None

    text = normalise(text)
    if not text.strip():
        raise ValueError("there is nothing to write")
    spots = layout.lay_out(*split(text), variant, normalise(place or "").replace("\n", " "))
    n_pages = layout.count_pages(spots)
    if n_pages > max_pages:
        raise LetterTooLong(f"the letter would run to {n_pages} pages; the limit is {max_pages}")

    lines = [spot.text for spot in spots]
    if not set(line_seeds) <= set(range(len(lines))):
        raise ValueError(f"line_seeds must be for lines 0 to {len(lines) - 1}, not {list(line_seeds)}")
    drawn = draw_lines(lines, style, bias, seed, line_seeds)
    pages = layout.arrange(drawn, spots, np.random.default_rng(seed))

    ink = layout.BLUE if variant == "plain" or colour else layout.BLACK
    cover = address and layout.Cover(
        address, name, place or "", picture,
        next((layout.trace(moves) for moves, spot in zip(drawn, spots) if spot.size > 1), []),
    )

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for number in range(1, MOST_PAGES + 1):  # pages of an earlier, longer render
        for kind in ("png", "json"):
            (out_dir / f"page-{number}.{kind}").unlink(missing_ok=True)
    paths = [out_dir / f"page-{i + 1}.png" for i in range(n_pages)]
    for path, strokes in zip(paths, pages):
        layout.draw_png(path, strokes, ink, layout.TEXTURE if texture else layout.PLAIN)
        layout.save_strokes(path.with_suffix(".json"), strokes, ink)
    pdf = out_dir / "letter.pdf"
    layout.draw_pdf(pdf, pages, ink, cover)
    return Letter(paths, pdf, lines)
