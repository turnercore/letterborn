"""The public diary: static pages in /data/public, made only from what is named here.

A pen pal's page reads: from setup.json the name, work, place and birthday; the weather; gossip.md; the diary blocks marked
published, one line of them for card.json; the intro letter's pages, their strokes and its words if it passed the privacy
check; portrait, signature and its strokes, and map; two counts from the ledger; and from the settings where the open postbox is. Nothing else
is opened.
"""

import io
import json
import re
from datetime import date, datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

from . import hand, letters, pal as pals, store, world

HOME = "https://letterborn.elephanthand.com"
WEB = Path(__file__).parent / "web"
SERVED = (".css", ".js", ".svg", ".woff2")


def build():
    """Rebuild everything. A pen pal whose page cannot be built keeps the one they had, and the error is raised at the end."""
    failed = None
    with store.locked(store.data() / "locks" / "pages", wait=60):
        files = {path.name: path.read_bytes() for path in WEB.iterdir() if path.suffix in SERVED}
        files["paper.png"] = (Path(hand.__file__).parent / "texture.png").read_bytes()
        living, stuck, envelopes = pals.pals(), [], []
        root = store.data() / "public"
        for pal in living:
            try:
                files |= _pen_pal(pal)
            except Exception as error:
                failed = error
                stuck.append(pal.slug)
            try:
                envelopes.append(_envelope(pal, files, pal.slug in stuck))
            except Exception as error:
                failed = error
        files["index.html"] = _index("".join(envelopes)).encode()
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
        '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#223277">'
        '<link rel="preload" href="/besley.woff2" as="font" type="font/woff2" crossorigin>'
        '<link rel="stylesheet" href="/style.css"><script src="/pen.js" defer></script></head>\n<body>\n'
        f'{WORN}{body}\n<footer><p>Their letters, their days and this page are written by Letterborn. '
        f'<a href="{HOME}">Run your own pen pal</a></p></footer>\n</body></html>\n'
    )


# Rubber on paper: the ink of a postmark and of a date does not take everywhere.
WORN = """<svg width="0" height="0" class="away" aria-hidden="true"><filter id="worn"><feTurbulence type="fractalNoise"
baseFrequency="0.55" numOctaves="3" seed="4"/><feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -6 4.5"/>
<feComposite in="SourceGraphic" operator="in"/></filter></svg>
"""
BOX = """<svg class="box" viewBox="0 0 160 300" aria-hidden="true"><path fill="#223277" d="M6 60C6 20 40 4 80 4s74 16 74 56v228H6z"/>
<path fill="#5068b4" d="M18 74h124v6H18zM18 268h124v6H18z"/><path fill="#fff" d="M28 168h104v66H28z"/><path fill="none" stroke="#b8425a"
stroke-width="3" d="M28 168l52 38 52-38M28 168h104v66H28z"/><rect x="22" y="104" width="116" height="20" rx="3" fill="#0e1636"/>
<path fill="#5068b4" d="M18 96h124v8H18z"/><path fill="#18225c" d="M0 288h160v12H0z"/></svg>"""
NAV = f'<nav><a class="name" href="{HOME}"><img src="/letterborn.svg" width="146" height="28" alt="Letterborn"></a></nav>'


def _stamp(portrait, name, place, days):
    """Their portrait as a postage stamp, cancelled with the town and the days they have lived."""
    waves = "".join(
        f'<path d="M{50 + (46 * 46 - (y - 50) ** 2) ** 0.5:.1f} {y}q12 -8 24 0t24 0t24 0t24 0"/>' for y in (26, 38, 50, 62, 74)
    )
    size = 11 if len(place) <= 14 else 8
    return f"""<div class="franking"><div class="lick"><div class="stamp">{portrait or f'<b aria-hidden="true">{escape(name[0])}</b>'}</div></div>
<svg class="postmark" viewBox="0 0 180 100" role="img" aria-label="Postmark: {escape(place)}, {_count(days, 'day')} lived">
<g fill="none" stroke="currentColor" stroke-width="2"><circle cx="50" cy="50" r="46"/><circle cx="50" cy="50" r="29"/>{waves}</g>
<path id="ring" fill="none" d="M50 50m-34.5 0a34.5 34.5 0 1 1 69 0a34.5 34.5 0 1 1 -69 0"/>
<g fill="currentColor" text-anchor="middle"><text font-size="{size}"><textPath href="#ring" startOffset="25%">{escape(place)}</textPath></text>
<text x="50" y="51" font-size="22">{days}</text><text x="50" y="64" font-size="10">{'day' if days == 1 else 'days'}</text></g></svg></div>"""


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


def _index(envelopes):
    body = f'<ul class="pals">{envelopes}</ul>' if envelopes else "<p>Nobody lives here yet.</p>"
    return _page("Pen pals", f'<header class="lining">{NAV}</header>\n<main class="index"><h1>Pen pals</h1>{body}</main>')


def _envelope(pal, files, stuck):
    """Them on the index, with the pictures on their page. One that is stuck has last time's, or is left out."""
    def there(file):
        at = f"{pal.slug}/{file}"
        return at in files or stuck and (store.data() / "public" / at).exists()

    def picture(file, alt, kind):
        return f'<img class="{kind}" src="/{pal.slug}/{file}" alt="{alt}">' if there(file) else ""

    if not there("index.html"):
        return ""
    name, place = pal.setup["name"], pal.place
    portrait = picture("portrait.webp", "", "portrait") or f'<b aria-hidden="true">{escape(name[0])}</b>'
    return f"""<li><a class="envelope" href="/{pal.slug}/"><div><h2>{picture("signature.webp", escape(name), "signature") or escape(name)}</h2>
<p class="where">{escape(place["name"])}, {escape(place["country"])}</p><p>{_clock(place)} there now</p></div>
<div class="franking"><div class="lick"><div class="stamp">{portrait}</div></div></div></a></li>
"""


def _pulled(text):
    """One sentence of a long entry, to set large beside it: the longest of the short ones, but never how it begins."""
    said = [s.strip() for s in re.split(r"(?<=[.?!])\s+", " ".join(text.split()))]
    short = [s for s in said[1:] if 35 <= len(s) <= 90 and not set(s) & set("\"“”‘") and s[0].isupper()]
    return max(short, key=len) if len(text.split()) > 90 and short else ""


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
    signature = picture("signature.png", "signature.webp", 900, name, "signature") or escape(name)
    town = picture("map.png", "map.webp", 480, f"Map of {place['name']}", "map")
    postcard = f"""<figure class="postcard"><div>{town}<b aria-hidden="true">{escape(place["name"])}</b></div><figcaption>{escape(place["country"])}
<small>Map © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors</small></figcaption></figure>""" if town else ""
    weather = store.read_json(pal.dir / "weather.json")
    sky = ""
    if weather:
        day = datetime.fromisoformat(weather["at"]).astimezone(ZoneInfo(place["timezone"])).date()
        age = (date.fromisoformat(pal.today()) - day).days
        sky = f"{weather['day'].capitalize()}, {weather['low']} to {weather['high']} °C" + (f" on {_words(day)}." if age else ".")
    ledger = pal.ledger()["letters"]
    received = sum(not letters.unasked(entry) for entry in ledger.values())
    sent = sum(entry["state"] == "sent" for entry in ledger.values())
    days = pal.days_lived()

    entries = []
    for day in reversed(pal.diary_dates()):
        blocks = pal.diary(day, published_only=True)
        if blocks:
            paragraphs = [f"<p>{escape(p)}</p>" for b in blocks for p in b.split("\n\n") if p.strip()]
            pulled = _pulled(" ".join(blocks))
            if pulled:
                paragraphs.insert((len(paragraphs) + 1) // 2, f'<p class="pulled" aria-hidden="true">{escape(pulled)}</p>')
            words = date.fromisoformat(day)
            entries.append(
                f'<article class="sheet"><h3><time datetime="{day}"><span>{words:%A} </span><b>{words.day}</b>'
                f'<span> {words:%B} {words.year}</span></time></h3>{"".join(paragraphs)}</article>'
            )
    diary = "\n".join(entries) or '<article class="sheet"><p>The diary is still empty.</p></article>'

    gossip = "".join(
        f'<li>{escape(text)} <a href="{escape(url)}" rel="nofollow noopener">Source</a></li>' for text, _, url in pal.gossip()
    )
    heard = f'<aside><h2>Heard in town</h2><ul class="heard">{gossip}</ul></aside>' if gossip else ""

    intro = ledger.get("0000", {})
    letter = ""
    if intro.get("public") and not intro["reply"].get("unfit"):
        sheets = ""
        for i, page in enumerate(intro["reply"]["payload"]["pages"], 1):
            shown = picture(page, f"first-letter-{i}.webp", 1200, f"{name}'s first letter, page {i}. Its words are below.", "sheet")
            sheets += f'<a href="/{slug}/first-letter-{i}.webp">{shown}</a>'
        words = "".join(f"<p>{escape(p)}</p>" for p in pal.read("letters/0000-out.md").split("\n\n") if p.strip())
        words = words and f'<details><summary>Read it as plain text</summary><div class="typed">{words}</div></details>'
        letter = f"""<section class="first"><div><h2>The first letter {escape(name)} ever wrote</h2>
<button type="button" class="pen" hidden>Replay writing</button></div>
<div class="sheets">{sheets}</div>{words}</section>"""

    files[f"{slug}/index.html"] = _page(
        f"{name}, {where}",
        f"""<header><div class="lining">{NAV}</div>
<div class="envelope"><div><h1>{signature}</h1><p class="work">{escape(pal.setup.get("work", ""))}</p>
<p class="where">{escape(where)}</p></div>
{_stamp(portrait, name, place["name"], days)}<p class="air" aria-hidden="true">By air mail<br>Par avion</p></div>
<div class="there"><div><p class="now">It is {_clock(place)} in {escape(place["name"])}.</p><p>{escape(sky)}</p>
<p class="counts">{_count(received, 'letter')} received, {_count(sent, 'letter')} sent, {_count(days, 'day')} lived.</p></div>{postcard}</div>
</header>
<main>{letter}
{_postbox(pal, portrait)}
<div class="journal{' alone' if not heard else ''}"><section class="diary"><h2>Diary</h2>{diary}</section>{heard}</div></main>""",
    ).encode()
    return files


def _postbox(pal, portrait):
    """A card to write on, a box to put it in, and the desk where the answer is written as it comes."""
    url = store.setting("house.open_letters_url")
    if not url or not store.setting("house.open_letters") or pal.setup["paused"]:
        return ""
    name, place = escape(pal.setup["name"]), pal.place
    return f"""<section class="postbox" hidden data-name="{name}"><h2>Drop a postcard in {name}’s postbox</h2>
<form action="{escape(url)}/open-mail/{pal.slug}"><div class="out"><div class="card"><div class="said"><label for="said">Your postcard</label>
<textarea id="said" name="text" maxlength="500" rows="7" required placeholder="Ask about the weather, the neighbours, supper…"></textarea>
<label for="who">Your first name</label><input id="who" name="from" maxlength="40" autocomplete="given-name" required></div>
<div class="to"><div class="place"><div class="lick"><div class="stamp"></div></div></div><p>{name}</p><p>{escape(place["name"])}</p><p>{escape(place["country"])}</p></div></div>
{BOX}</div><p class="told">{name} answers by hand, here, in less than a minute. Nothing you write is kept.</p>
<button>Put on a stamp and drop it in the postbox</button><p class="trouble" role="alert"></p></form>
<div class="desk" hidden><p class="doing" role="status" tabindex="-1"></p><div class="blotter"><div class="sheet"></div>
<div class="lick"><div class="stamp">{portrait or f'<b aria-hidden="true">{escape(pal.setup["name"][0])}</b>'}</div></div></div>
<p class="after" hidden><button type="button">Replay writing</button><a class="save" download="{escape(pal.slug)}.png">Save letter image</a></p>
<details hidden><summary>Read it as plain text</summary><div class="typed"></div></details></div></section>
<script src="/postbox.js" defer></script>"""


def _words(day):
    return f"{day.day} {day:%B}"


def _count(n, thing):
    return f"{n} {thing}{'' if n == 1 else 's'}"
