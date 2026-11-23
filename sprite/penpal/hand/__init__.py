"""Letters in handwriting: text and a pen pal's hand in, finished pages out."""

from pathlib import Path
from typing import NamedTuple

import numpy as np

from . import layout
from .layout import MAX_PAGES
from .model import LineUnfinished, WeightsMissing, draw_lines
from .text import normalise, wrap
from .weights import N_STYLES

__all__ = [
    "Letter", "LetterTooLong", "LineUnfinished", "MAX_PAGES", "MAX_WORDS", "RELIABLE_STYLES",
    "WeightsMissing", "render_letter",
]

MAX_WORDS = 450
# Style 2 is the one joined-up hand, and it garbles far more lines than the others.
RELIABLE_STYLES = tuple(i for i in range(N_STYLES) if i != 2)


class Letter(NamedTuple):
    pages: list[Path]
    pdf: Path


class LetterTooLong(ValueError):
    """The text is over the word or page limit. Nothing was drawn or written."""


def render_letter(text, out_dir, *, style, bias, variant="plain", recipient=None, seed=None):
    """Write `text` by hand into page-1.png, ... and letter.pdf in `out_dir`.

    A newline starts a new line and a blank line a new paragraph. The last short line
    before any P.S. is the signature, and is written larger.

    style: 0 to 12. bias: 0.6 (loose) to 0.95 (tidy).
    variant: "plain" for email, or "paper" for Pingen, which needs `recipient`, the postal
    address as a list of lines. The address is typed on the PDF only, never on the page images.
    seed: the same seed, text and hand give the same pages; None is different every time.

    Raises LetterTooLong, before drawing anything, if the text is over MAX_WORDS words or
    MAX_PAGES pages; it never shortens a letter. Raises LineUnfinished, before writing anything,
    if the model cannot draw some line to its end.
    """
    if style not in range(N_STYLES):
        raise ValueError(f"style must be 0 to {N_STYLES - 1}, not {style!r}")
    if not 0.6 <= bias <= 0.95:
        raise ValueError(f"bias must be 0.6 to 0.95, not {bias!r}")
    if variant not in layout.INK:
        raise ValueError(f"variant must be 'plain' or 'paper', not {variant!r}")
    if isinstance(recipient, str):
        raise ValueError("recipient must be a list of address lines, not one string")
    if (variant == "paper") != bool(recipient):
        raise ValueError("a paper letter needs a recipient, and a plain one must not have one")
    address = layout.lay_out_address(recipient) if recipient else None

    text = normalise(text)
    words = len(text.split())
    if not words:
        raise ValueError("there is nothing to write")
    if words > MAX_WORDS:
        raise LetterTooLong(f"the letter is {words} words; the limit is {MAX_WORDS}")
    lines, signature = wrap(text)
    spots = layout.place(lines, signature, variant)
    n_pages = max(spot.page for spot in spots if spot) + 1
    if n_pages > MAX_PAGES:
        raise LetterTooLong(f"the letter would run to {n_pages} pages; the limit is {MAX_PAGES}")

    drawn = draw_lines([line for line in lines if line], style, bias, seed)
    pages = layout.arrange(drawn, [spot for spot in spots if spot], np.random.default_rng(seed))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for number in range(1, MAX_PAGES + 1):  # pages of an earlier, longer render
        (out_dir / f"page-{number}.png").unlink(missing_ok=True)
    paths = [out_dir / f"page-{i + 1}.png" for i in range(n_pages)]
    for path, strokes in zip(paths, pages):
        layout.draw_png(path, strokes, layout.INK[variant])
    pdf = out_dir / "letter.pdf"
    layout.draw_pdf(pdf, pages, address, layout.INK[variant])
    return Letter(paths, pdf)
