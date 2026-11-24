"""The public diary: static pages in /data/public, made only from what is named here.

A pen pal's page reads: from setup.json the name, place and birthday; the weather; gossip.md; the diary blocks marked
published, one line of them for card.json; the intro letter's pages and their strokes if it passed the privacy check;
portrait, signature and its strokes, and map; and two counts from the ledger. Nothing else is opened.
"""

import io
import json
import re
from datetime import date, datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

from . import hand, pal as pals, store, world

HOME = "https://letterborn.elephanthand.com"


def build():
    """Rebuild everything. A pen pal whose page cannot be built keeps the one they had, and the error is raised at the end."""
    failed = None
    with store.locked(store.data() / "locks" / "pages", wait=60):
        files = {"style.css": CSS.encode(), "paper.png": (Path(hand.__file__).parent / "texture.png").read_bytes()}
        living, stuck = pals.pals(), []
        root = store.data() / "public"
        for pal in living:
            try:
                files |= _pen_pal(pal)
            except Exception as error:
                failed = error
                stuck.append(pal.slug)
        files["index.html"] = _index(living).encode()
        cards = [content for name, content in files.items() if name.endswith("/card.json")]
        if cards:
            files["card.json"] = max(cards, key=lambda card: json.loads(card)["date"])
        for name, content in files.items():
            store.write(root / name, content)
        for path in sorted(root.rglob("*"), reverse=True):
            if path.is_dir():
                if not any(path.iterdir()):
                    path.rmdir()
            elif str(path.relative_to(root)) not in files and path.relative_to(root).parts[0] not in stuck:
                path.unlink()
    if failed:
        raise failed


def _page(title, body):
    return (
        f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<link rel="stylesheet" href="/style.css"></head>\n<body>\n'
        f'{body}\n<footer><a href="{HOME}">Run your own pen pal</a></footer>\n{CLOCK}</body></html>\n'
    )


def _webp(path, width):
    with Image.open(path) as image:
        image = image.convert("RGBA" if image.mode == "RGBA" else "RGB")
        image.thumbnail((width, width * 2))
        out = io.BytesIO()
        image.save(out, "WEBP", quality=82)
        return out.getvalue(), image.size


def _strokes(path):
    """The pen's movements in a stroke file and nothing else it may hold, or None: the page then shows the picture."""
    try:
        drawn = json.loads(path.read_text())
        kept = {key: drawn[key] for key in ("size", "pen_width", "ink", "strokes")}
        width, height = kept["size"]
        if width > 0 and height > 0 and kept["strokes"] and all(kept["strokes"]):
            return json.dumps(kept, separators=(",", ":")).encode()
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _index(living):
    cards = "\n".join(
        f'<li><a href="/{p.slug}/"><img src="/{p.slug}/signature.webp" alt="{escape(p.setup["name"])}">'
        f'<span>{escape(p.place["name"])}, {escape(p.place["country"])}</span></a></li>' for p in living
    )
    body = f'<ul class="pals">{cards}</ul>' if living else "<p>Nobody lives here yet.</p>"
    return _page("Pen pals", f'<main class="index"><h1>Pen pals</h1>{body}</main>')


def _clock(place):
    now = world.local_now(place)
    return f'<time data-zone="{escape(place["timezone"])}">{now:%H:%M}</time>'


def _card(pal):
    """One sentence from their latest published entry, for the public site. None if there is none yet."""
    for day in reversed(pal.diary_dates()):
        for block in reversed(pal.diary(day, published_only=True)):
            said = [s for s in re.split(r"(?<=[.?!])\s+", " ".join(block.split())) if '"' not in s]
            if said:
                line = next((s for s in said if 30 <= len(s) <= 200), said[0][:200])
                return {"name": pal.setup["name"], "town": pal.place["name"], "date": day, "line": line}


def _pen_pal(pal):
    name, place, slug = pal.setup["name"], pal.place, pal.slug
    where = f"{place['name']}, {place['country']}"
    files = {}

    def picture(source, target, width, alt, kind):
        path = pal.dir / source
        if not path.exists():
            return ""
        files[f"{slug}/{target}"], (w, h) = _webp(path, width)
        written = ""
        if kind.startswith(("signature", "sheet")) and (drawn := _strokes(path.with_suffix(".json"))):
            strokes = f"{slug}/{target}".replace(".webp", ".json")
            files[strokes] = drawn
            written = f' data-strokes="/{strokes}"'
        return f'<img class="{kind}" src="/{slug}/{target}" width="{w}" height="{h}" alt="{escape(alt)}"{written}>'

    card = _card(pal)
    if card:
        files[f"{slug}/card.json"] = json.dumps(card).encode()
    portrait = picture("portrait.png", "portrait.webp", 640, f"Portrait of {name}", "portrait")
    signature = picture("signature.png", "signature.webp", 900, name, "signature signed" if portrait else "signature")
    town = picture("map.png", "map.webp", 480, f"Map of {place['name']}", "map")
    weather = store.read_json(pal.dir / "weather.json")
    sky = ""
    if weather:
        day = datetime.fromisoformat(weather["at"]).astimezone(ZoneInfo(place["timezone"])).date()
        age = (date.fromisoformat(pal.today()) - day).days
        sky = f"<p>{escape(weather['day'].capitalize())}, {weather['low']} to {weather['high']} °C" + (
            "</p>" if not age else f" on {day}</p>"
        )
    ledger = pal.ledger()["letters"]
    received = sum(entry["kind"] != "intro" for entry in ledger.values())
    sent = sum(entry["state"] == "sent" for entry in ledger.values())
    counts = f"{_count(received, 'letter')} received, {_count(sent, 'letter')} sent, {_count(pal.days_lived(), 'day')} lived"

    entries = []
    for day in reversed(pal.diary_dates()):
        blocks = pal.diary(day, published_only=True)
        if blocks:
            paragraphs = "".join(f"<p>{escape(p)}</p>" for b in blocks for p in b.split("\n\n") if p.strip())
            words = date.fromisoformat(day)
            entries.append(
                f'<article><h3><time datetime="{day}">{words.day} {words:%b}</time></h3><div>{paragraphs}</div></article>'
            )
    diary = "\n".join(entries) or "<article><h3></h3><div><p>The diary is still empty.</p></div></article>"

    gossip = "".join(
        f'<li>{escape(text)} <a href="{escape(url)}" rel="nofollow noopener">Source</a></li>' for text, _, url in pal.gossip()
    )
    heard = f"<section><h2>Heard in town</h2><ul>{gossip}</ul></section>" if gossip else ""

    intro = ledger.get("0000", {})
    letter = ""
    if intro.get("public") and not intro["reply"].get("unfit"):
        for i, page in enumerate(intro["reply"]["payload"]["pages"], 1):
            words = f"It reads: {pal.read('letters/0000-out.md')}" if i == 1 else f"page {i}"
            shown = picture(page, f"first-letter-{i}.webp", 1200, f"{name}'s first letter. {words}", "sheet")
            letter += f'<a href="/{slug}/first-letter-{i}.webp">{shown}</a>'
        letter = f'<section class="first"><h2>Their first letter</h2>{letter}</section>'

    files[f"{slug}/index.html"] = _page(
        f"{name}, {where}",
        f"""<header>
<div class="who">{portrait}<h1>{signature}</h1></div>
<div class="place">{town}<p class="where">{escape(where)}</p><p>{_clock(place)} there now</p>{sky}
{'<p class="credit">Map © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors</p>' if town else ''}</div>
</header>
<main><section class="diary"><h2>Diary</h2>{diary}</section>
<aside><p class="counts">{counts}</p>{heard}{letter}</aside></main>
{WRITING}""",
    ).encode()
    return files


def _count(n, thing):
    return f"{n} {thing}{'' if n == 1 else 's'}"


CLOCK = """<script>
for (const t of document.querySelectorAll("time[data-zone]"))
  t.textContent = new Date().toLocaleTimeString("en-GB", {timeZone: t.dataset.zone, hour: "2-digit", minute: "2-digit"});
</script>"""

# Their signature and first letter are written as you watch. Any trouble, and the picture is simply there.
# The drawing is as letterborn.elephanthand.com does it (public/site.js in letterborn-site).
WRITING = """<script>
const still = matchMedia("(prefers-reduced-motion: reduce)");
let enough = false;
let asked, written;  // one hand writes: each waits for the one before, in the order of the page
for (const img of document.querySelectorAll("img[data-strokes]")) still.matches ? show(img) : wait(img);

addEventListener("enough", () => enough = true);

function show(img) { img.removeAttribute("data-strokes"); }  // the style sheet hides it while it has this

function wait(img) {
  const strokes = fetch(img.dataset.strokes).then((answer) => answer.json());
  const here = asked = Promise.allSettled([asked]).then(() => strokes);
  here.catch(() => show(img));
  const seen = new IntersectionObserver(async (changes) => {
    if (!changes[changes.length - 1].isIntersecting) return;
    seen.disconnect();
    const begun = performance.now();
    try {
      const page = await here;
      if (!enough && !still.matches && performance.now() - begun < 3000) write(img, page);
    } catch {}
    show(img);
  });
  seen.observe(img);
}

function write(img, {size, pen_width, ink: colour, strokes}) {
  const canvas = document.createElement("canvas");
  canvas.className = img.className;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", img.alt);
  const width = img.clientWidth, scale = (width * Math.min(devicePixelRatio, 2)) / size[0];
  canvas.width = size[0] * scale;
  canvas.height = size[1] * scale;
  canvas.style.width = `${width}px`;
  const ink = canvas.getContext("2d");
  ink.scale(scale, scale);
  Object.assign(ink, {strokeStyle: `rgb(${colour})`, lineWidth: pen_width, lineCap: "round"});
  const turn = written;
  let finish;
  written = new Promise((resolve) => finish = resolve);
  const button = Object.assign(document.createElement("button"), {type: "button", textContent: "Show it all"});
  let done = false, stroke = 0, point = 0, budget = 0, time = 0, before;
  const end = () => {
    done = true;
    away.disconnect();
    if (document.activeElement === button) canvas.closest("a").focus({preventScroll: true});
    button.remove();
    finish();
  };
  const stop = () => {
    end();
    canvas.replaceWith(img);
  };
  const away = new IntersectionObserver((changes) => changes[changes.length - 1].isIntersecting || stop());  // do not keep the next waiting
  const tick = () => {
    if (done) return;
    try {
      const now = performance.now();
      const step = Math.min((now - (before ?? now)) / 1000, 0.25);  // a hidden tab picks up where it left off
      before = now;
      time += step;
      budget += 150 * Math.exp(0.3 * time) * step;  // points: a hand's pace at first, then ever faster
      ink.beginPath();
      while (budget > 0 && stroke < strokes.length) {
        const p = strokes[stroke];
        const b = p[point], a = p[point - 1] ?? b, c = p[point + 1] ?? b, d = p[point + 2] ?? c;
        ink.moveTo(...b);  // Catmull-Rom, as the hand draws it; 0.01 because a canvas skips a dot of no length
        ink.bezierCurveTo(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0] + 0.01, c[1]);
        budget--;
        if (++point > p.length - 2) {
          const next = strokes[++stroke]?.[(point = 0)];
          budget -= next ? 4 + Math.min(Math.hypot(next[0] - c[0], next[1] - c[1]), 60) / 2 : 0;  // the pen in the air
        }
      }
      ink.stroke();
      if (stroke < strokes.length) return requestAnimationFrame(tick);
    } catch {
      return stop();
    }
    end();  // the drawing stays: it is sharper than the picture
  };
  img.replaceWith(canvas);
  canvas.closest("a")?.after(button);
  away.observe(canvas);
  button.addEventListener("click", () => dispatchEvent(new Event("enough")));
  addEventListener("enough", () => done || stop());
  still.addEventListener("change", stop, {once: true});
  addEventListener("resize", () => canvas.clientWidth === width || stop());  // the drawing has one size
  for (const event of ["beforeprint", "pagehide"]) addEventListener(event, stop, {once: true});
  Promise.resolve(turn).then(() => requestAnimationFrame(tick));
}
</script>"""

# An exercise book in airmail blue: ruled lines, a red margin with the dates in it, and their own hand as the headline.
CSS = """\
:root { --paper: #eaf0f8; --sheet: #fbfdff; --ink: #18225c; --faint: #4f5a86; --rule: #cbd8ec; --margin: #d9808a; --line: 2rem;
  --gutter: 5.5rem; }
* { box-sizing: border-box; }
body { margin: 0 auto; padding: 2.5rem 1.5rem 4rem; max-width: 72rem; background: var(--paper); color: var(--ink);
  font: 1.125rem/1.78 Charter, "Bitstream Charter", "Sitka Text", Cambria, serif; }
a { color: inherit; text-underline-offset: .2em; }
a:focus-visible { outline: 3px solid var(--margin); outline-offset: 3px; }
h1, h2, h3, p, ul { margin: 0; font-weight: 400; }
img, canvas { max-width: 100%; height: auto; display: block; }
@media (scripting: enabled) and (prefers-reduced-motion: no-preference) {
  [data-strokes] { animation: ink .3s 4s both; }  /* if the writing has not begun by then */
  @keyframes ink { from { opacity: 0; } }
}
@media print { [data-strokes] { animation: none; } }
header { display: flex; flex-wrap: wrap; gap: 2rem 3rem; justify-content: space-between; align-items: center; margin-bottom: 3rem; }
.who { display: flex; flex-wrap: wrap; align-items: center; gap: 2rem; flex: 1 1 22rem; }
.signature { width: min(26rem, 100%); max-height: 13rem; object-fit: contain; object-position: left; }
.signed { width: min(15rem, 70%); margin: -5.5rem 0 0 min(7rem, 30%); /* ink runs off the picture; the halo keeps it readable on a dark one */
  filter: drop-shadow(0 0 1px var(--sheet)) drop-shadow(0 0 2px var(--sheet)) drop-shadow(0 0 5px var(--sheet)); }
.who:has(.signed) { display: block; }
.portrait { width: 15rem; border: .5rem solid var(--sheet); rotate: -1.5deg; }
.place { width: 17rem; font-size: 1rem; line-height: 1.5; }
.map { border: .4rem solid var(--sheet); margin-bottom: .75rem; }
.where { font-size: 1.25rem; line-height: 1.3; }
.credit, .credit a { font-size: .8rem; color: var(--faint); }
main { display: grid; grid-template-columns: minmax(0, 1fr) 17rem; gap: 3rem; align-items: start; }
h2 { font-size: 1.25rem; line-height: 1.3; margin-bottom: .75rem; }
.diary { background: var(--sheet); position: relative; padding-bottom: var(--line); }
.diary h2 { padding: 1rem 1.5rem 1rem calc(var(--gutter) + 1.25rem); margin: 0; }
.diary::before { content: ""; position: absolute; inset: 0 auto 0 var(--gutter); width: 1px; background: var(--margin); }
article { display: grid; grid-template-columns: var(--gutter) minmax(0, 1fr); padding-bottom: var(--line); line-height: var(--line);
  background: repeating-linear-gradient(transparent 0 calc(var(--line) - 1px), var(--rule) calc(var(--line) - 1px) var(--line)); }
article h3 { font-size: 1rem; line-height: var(--line); padding-right: .9rem; text-align: right; color: var(--faint); }
article div { padding: 0 1.5rem 0 1.25rem; max-width: 42rem; }
article p + p { text-indent: 1.5rem; }
aside { display: grid; gap: 2.25rem; font-size: 1rem; line-height: 1.5; }
aside ul { padding: 0; list-style: none; display: grid; gap: .75rem; }
aside li a { color: var(--faint); }
.first a { display: block; margin-bottom: 2rem; }
.first button { display: block; height: 2rem; margin-top: -2rem; /* between two pages, so nothing moves when it goes */ border: 0; padding: 0; background: none; color: inherit; font: inherit; text-decoration: underline; cursor: pointer; }
.sheet { background: white url(/paper.png) 0 0 / 20.65%; box-shadow: 0 1px 0 var(--rule), 3px 4px 0 #d5e0f0; }
.index { display: block; }
.index h1 { font-size: 2rem; margin-bottom: 2rem; }
.pals { display: grid; gap: 2.5rem; padding: 0; list-style: none; }
.pals img { max-height: 8rem; max-width: min(24rem, 100%); width: auto; }
footer { margin-top: 4rem; }
@media (max-width: 52rem) {
  :root { --gutter: 3.6rem; }
  body { padding: 1.25rem 1rem 3rem; }
  main { grid-template-columns: minmax(0, 1fr); }
  .place, .map { width: 100%; }
  article div, .diary h2 { padding-left: .9rem; padding-right: .9rem; }
  .diary h2 { padding-left: calc(var(--gutter) + .9rem); }
  article h3 { padding-right: .5rem; font-size: .9rem; }
}
"""
