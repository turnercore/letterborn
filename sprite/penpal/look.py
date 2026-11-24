"""Is a drawn letter fit to send? Its pages are measured. A word that came out oddly is part of a handwritten letter."""

import numpy as np
from PIL import Image

MM = 300 / 25.4  # pixels in a page image
EDGE = 5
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
