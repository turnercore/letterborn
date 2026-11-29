"""Place lines on A4 pages and write them out. All lengths are millimetres from the top left."""

import json
from pathlib import Path
from typing import NamedTuple

import numpy as np
import reportlab
from anyascii import anyascii
from PIL import Image, ImageDraw, ImageOps
from reportlab import rl_config
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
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
BLUE, BLACK = (24, 34, 92), (0, 0, 0)

# Pingen's rules for a letter with the address on the left, as x, y, width, height:
# https://help.pingen.com/en/templates-and-postal-requirements/layout-requirements
# An organisation whose default country is France has its own layout for letters to France; that is not done here.
WINDOW = (22, 60, 85.5, 25.5)  # the address area
POSTAGE = (20, 40, 89.5, 47.5)  # holds nothing but the address, on the cover sheet
# Also blank, on every page: 5 mm along each edge and 15 mm in the bottom left corner. The margins see to it.
ADDRESS_INSET = 2

# Where a line may go, as x, width and most letters.
ACROSS = {"plain": (LEFT, 170, 45), "paper": (LEFT, 171, 49)}
GREETING = (LEFT, 90, 24)  # the first line, when the place is at the top right
PLACE = (128, 74)

# The cover sheet, for every pen pal: the address, then below the window who the letter is from.
TEXTURE = Image.open(Path(__file__).parent / "texture.png")  # repeats without seams, in a few colours
TEXTURE.load()  # here, because threads that draw share it
PLAIN = Image.new("P", (1, 1))
PLAIN.putpalette((255, 255, 255))
WORDMARK = json.loads((Path(__file__).parent / "letterborn.json").read_text("utf-8"))  # the service's name, drawn
WORDMARK_AT = 85, 279
PORTRAIT_TOP, PORTRAIT_MOST = 122, (110, 101)
SIGNED = 0.46, 0.25  # the most of the portrait's width and height that the signature takes
SIGNATURE_MOST = 90, 40  # its size without a portrait
COVER_PEN = 0.75

FONT = TTFont("Vera", Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")
BESLEY = TTFont("Besley", Path(__file__).parent / "fonts" / "Besley-Regular.ttf")
pdfmetrics.registerFont(FONT)
pdfmetrics.registerFont(BESLEY)
rl_config.useA85 = 0  # text-safe streams are a quarter larger, and an email only takes 6 MB


class Cover(NamedTuple):
    address: tuple  # from lay_out_address
    name: str
    place: str
    portrait: Image.Image | None
    signature: list  # strokes, of any size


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
    y = top  # of the next line
    if place:
        spots.append(Spot(place, 0, PLACE[0], top + ASCENT - 0.5, PLACE[1], 1))
    for i, rest in enumerate(sources):
        if not rest:
            y += gap
        size = SIGNATURE if i == signature else 1
        if size > 1:
            y += gap / 2
        while rest:
            height = (ASCENT + DESCENT) * size
            if y + height > bottom or len(spots) == turn:
                page, y = page + 1, top
            x, width, chars = GREETING if place and len(spots) == 1 else ACROSS[variant]
            if size > 1:
                line, rest = rest, ""
            else:
                line, rest = take_line(rest, chars)
            spots.append(Spot(line, page, x, y + ASCENT * size, width, size))
            y += pitch * size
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


def printable(text, font):
    glyphs = font.face.charToGlyph
    text = "".join(c if ord(c) in glyphs else anyascii(c) for c in " ".join(text.split()))
    return "".join(c for c in text if c.isprintable()).strip()


def lay_out_address(recipient):
    """Returns (point size, [(text, x, baseline)]) inside the address window, or raises ValueError."""
    lines = [printable(line, FONT) for line in recipient if line.split()]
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


def save_strokes(path, strokes, ink):
    """For drawing a page on a screen as it was written. Of a smoothed stroke only the pen's own points, every fourth, are kept."""
    points = [np.round(s[::4] if len(s) > 3 else s, 2).tolist() for s in strokes]
    page = {"size": (PAGE_W, PAGE_H), "pen_width": PEN_WIDTH, "ink": ink, "strokes": points}
    path.write_text(json.dumps(page, separators=(",", ":")), "utf-8")


def draw_png(path, strokes, ink, paper):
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
    # Every shade of the paper under every step of ink. A palette and repeating rows keep a page small.
    steps = zoom * zoom + 1
    shades = np.array(paper.getpalette()).reshape(-1, 3)
    inked = np.round((1 - np.asarray(mask.reduce(zoom)) / 255) * (steps - 1)).astype(int)
    height, width = inked.shape
    under = np.asarray(paper)[np.arange(height)[:, None] % paper.height, np.arange(width) % paper.width]
    page = Image.fromarray((inked * len(shades) + under).astype(np.uint8), "P")
    part = np.arange(steps)[:, None, None] / (steps - 1)
    page.putpalette(np.round(shades * (1 - part) + np.array(ink) * part).astype(np.uint8).tobytes())
    page.save(path, dpi=(DPI, DPI), optimize=True)


def open_portrait(path, colour):
    with Image.open(path) as image:
        portrait = image.convert("RGB") if colour else ImageOps.autocontrast(image.convert("L"), cutoff=0.5)
    portrait.thumbnail([side / 25.4 * DPI for side in PORTRAIT_MOST])
    gamma = 0.88 if colour else 0.85  # print is darker than a screen
    return portrait.point([round(255 * (value / 255) ** gamma) for value in range(256)] * len(portrait.getbands()))


def draw_strokes(canvas, strokes, ink, width):
    canvas.setStrokeColorRGB(*(c / 255 for c in ink))
    canvas.setLineWidth(width * mm)
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    for stroke in strokes:
        outline = canvas.beginPath()
        points = np.round((stroke * (1, -1) + (0, PAGE_H)) * mm, 2).tolist()
        outline.moveTo(*points[0])
        for point in points[1:] if len(points) > 1 else points:
            outline.lineTo(*point)
        canvas.drawPath(outline)


def draw_cover(canvas, cover, ink):
    def type_centred(text, size, baseline):
        text = printable(text, BESLEY)
        size = min(size, size * 170 * mm / max(pdfmetrics.stringWidth(text, "Besley", size), 1))
        canvas.setFont("Besley", size)
        canvas.drawCentredString(PAGE_W / 2 * mm, (PAGE_H - baseline) * mm, text)

    size, lines = cover.address
    canvas.setFont("Vera", size)
    for text, x, y in lines:
        canvas.drawString(x * mm, (PAGE_H - y) * mm, text)

    bottom = PORTRAIT_TOP
    if cover.portrait:
        image = cover.portrait
        width, height = np.array(image.size) * min(np.divide(PORTRAIT_MOST, image.size))
        left, bottom = (PAGE_W - width) / 2, PORTRAIT_TOP + height
        canvas.drawImage(ImageReader(image), left * mm, (PAGE_H - bottom) * mm, width * mm, height * mm)
    if cover.signature:
        points = np.vstack(cover.signature)
        start, extent = points.min(axis=0), np.maximum(np.ptp(points, axis=0), 1)
        most = (SIGNED[0] * width, SIGNED[1] * height) if cover.portrait else SIGNATURE_MOST
        scale = min((np.array(most) - COVER_PEN) / extent)
        if cover.portrait:  # in its bottom right corner
            corner = np.array([left + 0.97 * width, bottom - 4]) - extent * scale
            px = image.width / width
            start_px = np.floor((corner - (left, PORTRAIT_TOP)) * px)
            end_px = np.ceil((corner + extent * scale - (left, PORTRAIT_TOP)) * px)
            dark = np.mean(image.convert("L").crop((*start_px, *end_px))) < 160
            signed = (255, 255, 255) if dark else ink
        else:
            signed = ink
            corner = np.array([(PAGE_W - extent[0] * scale) / 2, PORTRAIT_TOP])
            bottom = PORTRAIT_TOP + extent[1] * scale
        draw_strokes(canvas, [(s - start) * scale + corner for s in cover.signature], signed, COVER_PEN)
    type_centred(f"From {cover.name}", 17, bottom + 13)
    type_centred(cover.place, 12.5, bottom + 20.5)
    draw_strokes(canvas, [s + np.array(WORDMARK_AT) for s in WORDMARK["strokes"]], ink, WORDMARK["pen_width"])


def draw_pdf(path, pages, ink, cover=None):
    # Naming the font here keeps reportlab from adding one that isn't embedded.
    canvas = Canvas(
        str(path), pagesize=(PAGE_W * mm, PAGE_H * mm), invariant=1, pageCompression=1, initialFontName="Vera"
    )
    canvas.setTitle("Letter")
    if cover:
        draw_cover(canvas, cover, ink)
        canvas.showPage()
        canvas.showPage()  # its back
    for strokes in pages:
        draw_strokes(canvas, strokes, ink, PEN_WIDTH)
        canvas.showPage()
    canvas.save()
