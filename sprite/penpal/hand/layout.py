"""Place lines on A4 pages and write them out. All lengths are millimetres from the top left."""

from pathlib import Path
from typing import NamedTuple

import numpy as np
import reportlab
from anyascii import anyascii
from PIL import Image, ImageDraw, ImageFont, ImageOps
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

PAGE_W, PAGE_H = 210, 297
DPI = 300
LEFT, RIGHT, TOP, BOTTOM = 22, 18, 18, 18
TEXT_W = PAGE_W - LEFT - RIGHT
PITCH = 10  # from one baseline to the next
PARAGRAPH = 5
ASCENT, DESCENT = 0.9 * PITCH, 0.6 * PITCH  # no line reaches further than this from its baseline
SIGNATURE = 1.8  # times the size of the writing
MAX_PAGES = 3
PEN_WIDTH = 0.45
INK = {"plain": (24, 34, 92), "paper": (0, 0, 0)}

# Pingen's rules for a letter with the address on the left, as x, y, width, height:
# https://help.pingen.com/en/templates-and-postal-requirements/layout-requirements
# An organisation whose default country is France has its own layout for letters to France; that is not done here.
WINDOW = (22, 60, 85.5, 25.5)  # the address area
POSTAGE = (20, 40, 89.5, 47.5)  # holds nothing but the address
EDGE = 5  # blank along every edge
CORNER = (0, 282, 15, 15)  # blank on every page
ADDRESS_INSET = 2
PAPER_TOP = POSTAGE[1] + POSTAGE[3] + 3

FONT_PATH = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
FONT = TTFont("Vera", FONT_PATH)
pdfmetrics.registerFont(FONT)


class Spot(NamedTuple):
    page: int
    baseline: float
    size: float


def place(lines, signature, variant):
    """A Spot for every line; None for the gaps between paragraphs."""
    spots, page, y = [], 0, PAPER_TOP if variant == "paper" else TOP
    for i, line in enumerate(lines):
        if not line:
            y += PARAGRAPH
            spots.append(None)
            continue
        size = 1
        if i == signature:
            size = SIGNATURE
            y += PARAGRAPH / 2
        if y + (ASCENT + DESCENT) * size > PAGE_H - BOTTOM:
            page, y = page + 1, TOP
        spots.append(Spot(page, y + ASCENT * size, size))
        y += PITCH * size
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
    points -= (points[:, 0].min(), np.median(feet) if len(feet) else y.max())
    lifts = np.flatnonzero(moves[:-1, 2]) + 1
    return [smooth(s) for s in np.split(points, lifts)]


def arrange(drawn, spots, rng):
    """Scale and place drawn lines. Returns a list of strokes in page millimetres for each page."""
    traced = [trace(moves) for moves in drawn]
    boxes = []
    for strokes in traced:
        points = np.vstack(strokes) if strokes else np.zeros((1, 2))
        boxes.append((np.ptp(points[:, 0]), max(-points[:, 1].min(), 1), max(points[:, 1].max(), 1)))
    long = [(box, spot) for box, spot in zip(boxes, spots) if box[0] > 120] or list(zip(boxes, spots))
    tall = np.median([up + down for (_, up, down), _ in long])
    wide = np.percentile([width for (width, _, _), _ in long], 80)
    scale = min(TEXT_W / max(wide, 220), 1.05 * PITCH / tall)

    pages = [[] for _ in range(max(spot.page for spot in spots) + 1)]
    for strokes, (width, up, down), spot in zip(traced, boxes, spots):
        indent = rng.uniform(0, 1)
        fit = min(
            scale * spot.size,
            (TEXT_W - indent) / max(width, 1),
            ASCENT * spot.size / up,
            DESCENT * spot.size / down,
        )
        origin = (LEFT + indent, spot.baseline)
        pages[spot.page] += [stroke * fit + origin for stroke in strokes]
    return pages


def lay_out_address(recipient):
    """Returns (point size, [(text, x, baseline)]) inside the address window, or raises ValueError."""
    glyphs = FONT.face.charToGlyph
    lines = [" ".join(line.split()) for line in recipient]
    lines = ["".join(c if ord(c) in glyphs else anyascii(c) for c in line) for line in lines if line]
    if not lines:
        raise ValueError("the address is empty")
    x, y, width, height = WINDOW
    for size in (12, 11, 10):
        leading = size * 1.2 / mm
        widest = max(pdfmetrics.stringWidth(line, "Vera", size) / mm for line in lines)
        if widest <= width - 2 * ADDRESS_INSET and len(lines) * leading <= height - 1:
            return size, [
                (line, x + ADDRESS_INSET, y + 0.5 + leading * (i + 0.8)) for i, line in enumerate(lines)
            ]
    raise ValueError(f"the address does not fit its window ({width} x {height} mm) at 10 pt: {len(lines)} lines")


def draw_png(path, strokes, address, ink):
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
    if address:
        size, lines = address
        font = ImageFont.truetype(str(FONT_PATH), size / 72 * DPI * zoom)
        for text, x, y in lines:
            draw.text((x * px, y * px), text, fill=0, font=font, anchor="ls")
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
