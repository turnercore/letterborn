"""Place lines on A4 pages and write them out. All lengths are millimetres from the top left."""

from pathlib import Path
from typing import NamedTuple

import numpy as np
import reportlab
from anyascii import anyascii
from PIL import Image, ImageDraw, ImageOps
from reportlab import rl_config
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .text import take_line

PAGE_W, PAGE_H = 210, 297
DPI = 300
LEFT = 22
TOP, BOTTOM = {"plain": 18, "paper": 12}, {"plain": 18, "paper": 10}
PITCH = 10  # from one baseline to the next
PARAGRAPH = 5
# Both give or take this much, to leave neither a few words on a last page nor much of it blank.
TIGHTEST, LOOSEST = 0.95, 1.15
ASCENT, DESCENT = 0.9 * PITCH, 0.6 * PITCH  # no line reaches further than this from its baseline
LAST_PAGE = 5  # fewest lines on a last page
SIGNATURE = 1.8  # times the size of the writing
PEN_WIDTH = 0.45
INK = {"plain": (24, 34, 92), "paper": (0, 0, 0)}

# Pingen's rules for a letter with the address on the left, as x, y, width, height:
# https://help.pingen.com/en/templates-and-postal-requirements/layout-requirements
# An organisation whose default country is France has its own layout for letters to France; that is not done here.
WINDOW = (22, 60, 85.5, 25.5)  # the address area
POSTAGE = (20, 40, 89.5, 47.5)  # holds nothing but the address
# Also blank, on every page: 5 mm along each edge and 15 mm in the bottom left corner. The margins see to it.
ADDRESS_INSET = 2

# Where a line may go, as x, width and most letters. The writing on a paper letter's first page runs
# across the top, down beside the address, then on below it.
ACROSS = {"plain": (LEFT, 170, 45), "paper": (LEFT, 171, 49)}
BESIDE = (112, 90, 24)
GREETING = (LEFT, 90, 24)  # the first line, when the place is at the top right
PLACE = (128, 74)
STRIP_TOP, STRIP_END = 8, POSTAGE[1] - 3
BELOW = POSTAGE[1] + POSTAGE[3] + 1.3

FONT = TTFont("Vera", Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")
pdfmetrics.registerFont(FONT)
rl_config.useA85 = 0  # text-safe streams are a quarter larger, and an email only takes 6 MB


class Spot(NamedTuple):
    text: str
    page: int
    x: float
    baseline: float
    width: float
    size: float


def flow(sources, signature, variant, place, stretch, turn=None):
    """Wrap source lines into the room there is. Returns a Spot for every written line.

    turn: the line that starts a new page even if the last one has room.
    """
    top, bottom = TOP[variant], PAGE_H - BOTTOM[variant]
    pitch, gap = PITCH * stretch, PARAGRAPH * stretch
    spots, page = [], 0
    y = least = STRIP_TOP if variant == "paper" else top  # the top of the next line, and how far up it may be moved
    if place:
        spots.append(Spot(place, 0, PLACE[0], STRIP_TOP + ASCENT - 0.5, PLACE[1], 1))
    for i, rest in enumerate(sources):
        if not rest:
            y += gap
        size = SIGNATURE if i == signature else 1
        if size > 1:
            y += gap / 2
        while rest:
            height = (ASCENT + DESCENT) * size
            x, width, chars = ACROSS[variant]
            if variant == "paper" and page == 0:
                if least + height <= STRIP_END:
                    y = min(y, STRIP_END - height)  # a full gap would waste the strip's second line
                elif y < BELOW:
                    if y + height > BELOW + 1:
                        y = BELOW
                    else:
                        x, width, chars = BESIDE
            if y + height > bottom or len(spots) == turn:
                page, y = page + 1, top
                x, width, chars = ACROSS[variant]
            if place and len(spots) == 1:
                x, width, chars = GREETING
            if size > 1:
                line, rest = rest, ""
            else:
                line, rest = take_line(rest, chars)
            spots.append(Spot(line, page, x, y + ASCENT * size, width, size))
            y += pitch * size
            least = y
    return spots


def count_pages(spots):
    return max(spot.page for spot in spots) + 1


def lay_out(sources, signature, variant, place=None):
    """The fewest pages the text fits on, spaced out as far as that allows."""
    fewest = flow(sources, signature, variant, place, TIGHTEST)
    for stretch in np.arange(LOOSEST, TIGHTEST, -0.01):
        spots = flow(sources, signature, variant, place, stretch)
        if count_pages(spots) == count_pages(fewest):
            break
    else:
        spots, stretch = fewest, TIGHTEST
    if count_pages(spots) > 1 and sum(spot.page == spots[-1].page for spot in spots) < LAST_PAGE:
        # Never the sign-off alone on a page.
        return flow(sources, signature, variant, place, stretch, turn=len(spots) - LAST_PAGE)
    return spots


def smooth(stroke):
    """Iron out sampling jitter (Savitzky-Golay, 7 points, cubic), then round the corners."""
    if len(stroke) < 4:
        return stroke
    padded = np.pad(stroke, ((3, 3), (0, 0)), mode="edge")
    kernel = np.array([-2, 3, 6, 7, 6, 3, -2]) / 21
    p = np.stack([np.convolve(padded[:, k], kernel, "valid") for k in (0, 1)], axis=1)
    p0, p1, p2, p3 = np.vstack([p[:1], p[:-2]]), p[:-1], p[1:], np.vstack([p[2:], p[-1:]])
    curve = [
        p1 + t / 2 * (p2 - p0 + t * (2 * p0 - 5 * p1 + 4 * p2 - p3 + t * (3 * (p1 - p2) + p3 - p0)))
        for t in (0, 0.25, 0.5, 0.75)
    ]
    return np.vstack([np.stack(curve, axis=1).reshape(-1, 2), p[-1:]])


def trace(moves):
    """Pen movements to levelled strokes, with x from 0 and y measured down from the baseline."""
    if not len(moves):
        return []
    points = np.cumsum(moves[:, :2], axis=0) * (1, -1)
    if np.ptp(points[:, 0]) > 120:  # shorter lines say too little about their slope
        slope = np.clip(np.polyfit(points[:, 0], points[:, 1], 1)[0], -0.1, 0.1)
        points[:, 1] -= slope * points[:, 0]
    y = points[:, 1]
    feet = y[1:-1][(y[1:-1] >= y[:-2]) & (y[1:-1] > y[2:])]
    points[:, 1] -= np.median(feet) if len(feet) else y.max()
    lifts = np.flatnonzero(moves[:-1, 2]) + 1
    strokes = [smooth(s) for s in np.split(points, lifts)]
    left = min(stroke[:, 0].min() for stroke in strokes)  # smoothing can reach past the points
    return [stroke - (left, 0) for stroke in strokes]


def arrange(drawn, spots, rng):
    """Scale and place drawn lines. Returns a list of strokes in page millimetres for each page."""
    traced = [trace(moves) for moves in drawn]
    boxes = []
    for strokes in traced:
        points = np.vstack(strokes) if strokes else np.zeros((1, 2))
        boxes.append((np.ptp(points[:, 0]), max(-points[:, 1].min(), 1), max(points[:, 1].max(), 1)))
    # The place keeps to its own small room, and says nothing about the size of the rest.
    body = [(box, spot) for box, spot in zip(boxes, spots) if spot.x != PLACE[0]]
    long = [(box, spot) for box, spot in body if box[0] > 120] or body
    tall = np.median([up + down for (_, up, down), _ in long])
    wide = np.percentile([width / spot.width for (width, _, _), spot in long], 80)
    scale = min(1 / max(wide, 1.3), 1.05 * PITCH / tall)

    pages = [[] for _ in range(count_pages(spots))]
    for strokes, (width, up, down), spot in zip(traced, boxes, spots):
        indent = rng.uniform(0, 1)
        fit = min(
            scale * spot.size,
            (spot.width - indent) / max(width, 1),
            ASCENT * spot.size / up,
            DESCENT * spot.size / down,
        )
        origin = (spot.x + indent, spot.baseline)
        pages[spot.page] += [stroke * fit + origin for stroke in strokes]
    return pages


def lay_out_address(recipient):
    """Returns (point size, [(text, x, baseline)]) inside the address window, or raises ValueError."""
    glyphs = FONT.face.charToGlyph
    lines = [" ".join(line.split()) for line in recipient]
    lines = ["".join(c if ord(c) in glyphs else anyascii(c) for c in line) for line in lines if line]
    lines = ["".join(c for c in line if c.isprintable()).strip() for line in lines]
    if not lines or not all(lines):
        raise ValueError("the address is empty, or has a line that cannot be printed")
    x, y, width, height = WINDOW
    for size in (12, 11, 10):
        leading = size * 1.2 / mm
        widest = max(pdfmetrics.stringWidth(line, "Vera", size) / mm for line in lines)
        if widest <= width - 2 * ADDRESS_INSET and len(lines) * leading <= height - 1:
            return size, [
                (line, x + ADDRESS_INSET, y + 0.5 + leading * (i + 0.8)) for i, line in enumerate(lines)
            ]
    raise ValueError(f"the address does not fit its window ({width} x {height} mm) at 10 pt: {len(lines)} lines")


def draw_png(path, strokes, ink):
    zoom = 2
    px = DPI / 25.4 * zoom
    mask = Image.new("L", (2480 * zoom, 3508 * zoom), 255)
    draw = ImageDraw.Draw(mask)
    pen = PEN_WIDTH * px
    for stroke in strokes:
        points = [tuple(p) for p in stroke * px]
        if len(points) > 1:
            draw.line(points, fill=0, width=round(pen), joint="curve")
        for x, y in (points[0], points[-1]):
            draw.ellipse((x - pen / 2, y - pen / 2, x + pen / 2, y + pen / 2), fill=0)
    page = ImageOps.colorize(mask.reduce(zoom), ink, "white").quantize(16)
    page.save(path, dpi=(DPI, DPI), optimize=True)


def draw_pdf(path, pages, address, ink):
    # Naming the font here keeps reportlab from adding one that isn't embedded.
    canvas = Canvas(
        str(path), pagesize=(PAGE_W * mm, PAGE_H * mm), invariant=1, pageCompression=1, initialFontName="Vera"
    )
    canvas.setTitle("Letter")
    for number, strokes in enumerate(pages):
        if address and number == 0:
            size, lines = address
            canvas.setFont("Vera", size)
            for text, x, y in lines:
                canvas.drawString(x * mm, (PAGE_H - y) * mm, text)
        canvas.setStrokeColorRGB(*(c / 255 for c in ink))
        canvas.setLineWidth(PEN_WIDTH * mm)
        canvas.setLineCap(1)
        canvas.setLineJoin(1)
        for stroke in strokes:
            outline = canvas.beginPath()
            points = np.round((stroke * (1, -1) + (0, PAGE_H)) * mm, 2).tolist()
            outline.moveTo(*points[0])
            for point in points[1:] if len(points) > 1 else points:
                outline.lineTo(*point)
            canvas.drawPath(outline)
        canvas.showPage()
    canvas.save()
