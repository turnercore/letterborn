"""Is a drawn letter fit to send? Its pages are measured, then a model reads them."""

import numpy as np
from PIL import Image

from . import models, store

MM = 300 / 25.4  # pixels in a page image
EDGE = 5
PAPER = 215  # the paper of a page image is lighter than this
CORNER = (0, 277, 20, 297)
TOP, HOLE, BOTTOM = 40, 25, 45  # the most paper left white at the top, inside and at the bottom of a page
LAST = 0.4  # the last page is written on at least this far down
MOSTLY_BLANK = "is mostly blank"


def _inside(ink, x0, y0, x1, y1):
    return ink[round(y0 * MM):round(y1 * MM), round(x0 * MM):round(x1 * MM)].any()


def measure(pages, paper):
    """What is wrong with the layout, in plain English, or None."""
    for number, path in enumerate(pages, 1):
        with Image.open(path) as image:
            ink = np.asarray(image.convert("L")) < 128
        height, width = (round(size / MM, 1) for size in ink.shape)
        rows = np.flatnonzero(ink.any(axis=1)) / MM
        if not len(rows):
            return f"page {number} is blank"
        edges = ((0, 0, width, EDGE), (0, height - EDGE, width, height), (0, 0, EDGE, height), (width - EDGE, 0, width, height))
        if any(_inside(ink, *edge) for edge in edges):
            return f"the writing on page {number} runs into the edge"
        if paper and _inside(ink, *CORNER):
            return f"the writing on page {number} runs into the space kept for the post office"
        if rows[0] > TOP:
            return f"the top of page {number} is empty"
        if np.diff(rows).max(initial=0) > HOLE:
            return f"there is a hole in the middle of page {number}"
        last = number == len(pages)
        if not last and rows[-1] < height - BOTTOM:
            return f"the bottom of page {number} is empty"
        if last and number > 1 and rows[-1] < height * LAST:
            return f"page {number} {MOSTLY_BLANK}"
    return None


READ = """\
These are the pages of a handwritten letter in order, each in two halves, and below are the lines it should say. Read it the \
way its owner will: at normal speed, knowing handwriting. List only the words where they would stop and be unsure, or laugh at \
the mistake: a word that has turned into another or into no word, a letter too many, a stroke that is no letter, a garbled \
name, two words run into one, or a word or line that is not there. Do not list a word that is only untidy: an undotted i, an a \
like an o, a t without its bar. Use the number of the line.
{{"wrong": [{{"line": 0, "word": "", "looks like": ""}}]}}

{lines}"""


def _halves(path):
    """Cut where nothing is written. A whole page would be made too small to see the letters."""
    with Image.open(path) as image:
        page = image.convert("L").point(lambda shade: shade if shade < PAPER else 255)  # plain, as it is printed
    blank = np.flatnonzero(~(np.asarray(page) < 128).any(axis=1))
    middle = page.height // 2
    cut = int(blank[np.abs(blank - middle).argmin()]) if len(blank) else middle
    return [models.jpeg(page.crop((0, top, page.width, bottom))) for top, bottom in ((0, cut), (cut, page.height))]


def misread(letter):
    """{index of a line: [its words that do not read right]}, as a model sees the pages."""
    if store.setting("provider.name") == "fake":  # it cannot see
        return {}
    ask = READ.format(lines="\n".join(f"{i}: {line}" for i, line in enumerate(letter.lines)))
    images = [half for path in letter.pages for half in _halves(path)]
    wrong = {}
    said = models.think_json("look", ask, ["wrong"], images=images)["wrong"]
    if not isinstance(said, list):
        raise models.ModelError("look: no list")
    for found in said:
        line = found.get("line") if isinstance(found, dict) else None
        if type(line) is not int or not 0 <= line < len(letter.lines):
            raise models.ModelError("look: no such line")
        word = found.get("word")  # the owner is shown only words of the letter, never the model's own
        known = isinstance(word, str) and word and word in letter.lines[line]
        wrong.setdefault(line, []).append(word if known else letter.lines[line])
    return wrong
