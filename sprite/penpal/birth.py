"""A pen pal is born: a soul, a hand, a first day, an avatar, a map and an intro letter."""

import random
import re
import shutil
import tempfile
import uuid

from PIL import Image, ImageOps

from . import day, hand, letters, models, pages, pal as pals, privacy, store, world
from .hand.text import normalise
from .log import Log

GENDERS = (("a woman", 48), ("a man", 48), ("a non-binary person", 4))
WORK = (
    "with their hands", "outdoors", "with food or drink", "caring for people", "with animals", "in a school", "in an office",
    "in a shop", "moving people or goods", "with machines", "for the town", "with paper, books or records", "on the water or land",
    "at night", "for themselves, barely", "retired, or never quite employed", "studying, or between things",
)
TEMPERAMENT = (
    ("curious", "set in their ways"), ("outgoing", "shy"), ("patient", "quick to flare"), ("hopeful", "gloomy"),
    ("dry and teasing", "earnest"), ("tidy", "scatterbrained"), ("generous", "guarded"), ("superstitious", "a sceptic"),
)
SMALL_THINGS = (
    "keeps count of something nobody else would", "has been feuding quietly with a neighbour", "collects something unhelpful",
    "is bad at something they love", "left once and came back", "is keeping a small secret", "is building something too slowly",
    "talks to a particular animal", "never learned something everyone else can do", "has a theory about the town",
    "is owed an apology", "sings, but only alone", "reads other people's shopping lists", "is afraid of something ordinary",
)


class Full(Exception):
    pass


def check_room():
    if len(pals.pals()) >= pals.MAX_PALS:
        raise Full(f"there are already {pals.MAX_PALS} pen pals")


def roll():
    """The seeds. Neatness comes from temperament."""
    traits = [random.choice(pair) for pair in TEMPERAMENT]
    neat = random.uniform(0.6, 0.95)
    neat = max(neat, 0.8) if "tidy" in traits else min(neat, 0.8)
    return {
        "gender": random.choices(*zip(*GENDERS))[0], "age": random.randint(19, 88), "work": random.choice(WORK),
        "temperament": traits, "small thing": random.choice(SMALL_THINGS), "neatness": round(neat, 2),
    }


SOUL = """\
Invent a fictional person who lives in {place}, {country} (latitude {lat:.2f}, longitude {lon:.2f}, about {people} people), \
from these seeds:
{seeds}

Keep to what {place} is really like: its landscape, climate, work, food, language and size. Be particular and unsentimental; \
no clichés, no quaintness, nobody famous or real. They write good plain English; say in a word or two how they came by it.

Give:
- "name": a given name that people from there really have, plain A to Z letters, not starting with Q, X or Z, not the most \
obvious one for the country
- "soul": 350 to 500 words in the second person ("You are ..."): their family and home, work and money, what a usual week holds, \
two or three invented people around them by name, what they want, what they are ashamed of, what makes them laugh, how they talk \
on paper, why they would want a pen pal
- "looks": one sentence for a portrait painter, with no name in it"""


def name_fits(name):
    return bool(re.fullmatch(r"[A-PR-WY][a-z]{1,14}", name)) and normalise(name) == name


def make_soul(place, seeds):
    prompt = SOUL.format(
        place=place["name"], country=place["country"], lat=place["lat"], lon=place["lon"], people=place["population"],
        seeds="\n".join(f"- {k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in seeds.items() if k != "neatness"),
    )
    taken = pals.names()
    if taken:
        prompt += f"\n\nThe name must not be any of: {', '.join(sorted(taken))}."
    for _ in range(3):
        made = models.think_json("soul", prompt, ["name", "soul", "looks"])
        if name_fits(str(made["name"])) and made["name"] not in taken and len(str(made["soul"])) > 100:
            return made
    raise models.ModelError("soul: no usable name came back")


def signature(name, setup):
    """Their name in their own hand, as a small transparent PNG."""
    with tempfile.TemporaryDirectory() as folder:
        letter = letters.draw(name, folder, style=setup["hand"]["style"], bias=setup["hand"]["bias"])
        page = ImageOps.invert(Image.open(letter.pages[0]).convert("L"))
    page = page.crop(page.getbbox())
    ink = Image.new("RGBA", page.size, (24, 34, 92, 0))
    ink.putalpha(page)
    return models.png(ink)


INTRO = """\
{context}

You have asked to be given a pen pal, somewhere else in the world. This is your first letter to them. You know nothing about \
them, not even their name, so greet them "Dear friend". Say who you are and where you live, why you want a pen pal, one small \
thing from today, and ask one question."""


def birth(birth_id, place):
    """Everything under "Born at creation". The folder appears in /data/penpals only once it is whole."""
    root = store.data() / "penpals"
    folder = root / f".birth-{birth_id}"
    with store.locked(store.data() / "locks" / "births", wait=60):
        for left in root.glob(".birth-*"):  # births that were killed
            if not store.is_locked(left / ".lock"):
                shutil.rmtree(left)
        folder.mkdir()
        lock = store.lock(folder / ".lock")
    log = Log(store.data() / "births" / f"{birth_id}.json", birth_id)
    log.record |= {"place": place["name"], "country": place["country"], "pal": None, "name": None, "error": None, "step": None}

    def step(name):
        log.record["step"] = name
        log.save()
        return log.timed(name)

    try:
        check_room()
        with step("soul"):
            seeds = roll()
            soul = make_soul(place, seeds)
        setup = {
            "id": uuid.uuid4().hex, "name": soul["name"], "place": place,
            "born": world.local_now(place).date().isoformat(), "paused": False,
            "hand": {"style": random.choice(hand.RELIABLE_STYLES), "bias": seeds["neatness"]},
            "work": seeds["work"], "caps": {"replies_per_run": 2},
        }
        log.record["name"] = soul["name"]
        store.write(folder / "SOUL.md", soul["soul"].strip() + "\n")
        for name in ("gossip.md", "notes.md", "correspondent.md"):
            store.write(folder / name, "")
        store.write_json(folder / "setup.json", setup)
        store.write_json(folder / "ledger.json", {"letters": {}})
        pal = pals.Pal(folder)
        with step("weather"):
            weather = None
            with log.step("weather"):
                weather = world.weather(place)
                store.write_json(folder / "weather.json", weather)
        with step("gossip"):
            day.hear(pal, log)
        with step("map"):
            with log.step("map"):
                store.write(folder / "map.png", world.town_map(place))
        with step("avatar"):
            store.write(folder / "signature.png", signature(soul["name"], setup))
            with log.step("portrait"):
                portrait = models.portrait(
                    f"A quiet painted portrait, head and shoulders, of a fictional person: {soul['looks']} Natural light, "
                    "muted colours, no text."
                )
                if portrait:
                    store.write(folder / "portrait.png", portrait)
        with step("first day"):
            context = day.remember(pal, weather)
            account = day.live(pal, context, "hopeful")
        with step("intro letter"):
            entry = {"kind": "intro", "received": store.stamp(), "state": "transcribed"}
            text = letters.write(
                pal, "0000", entry, "intro", INTRO.format(context=f"{context}\n\n## what happened today\n{account}"),
                date=world.date_words(world.local_now(place)), sources=day.sources(pal, weather), owner_words="",
                bias=setup["hand"]["bias"],
            )
            with log.step("privacy check"):
                entry["public"] = privacy.publishable(text)
                pal.save_letter("0000", entry)
        with step("first diary entry"):
            _, _, problem = day.keep_diary(
                pal, context, account, f"Your first letter, to a pen pal you have not met:\n{text}", birth_id
            )
            if problem:
                log.error("privacy check", problem)

        with store.locked(store.data() / "locks" / "births", wait=60):
            check_room()
            slug = soul["name"].lower()
            if (root / slug).exists() or any((store.data() / "archive").glob(f"{slug}-*")):
                raise Full(f"someone called {soul['name']} was born a moment ago")
            entry["reply"]["payload"]["key"] = f"{slug}-0000-{setup['id'][:8]}"
            pal.save_letter("0000", entry)
            log.record["pal"] = slug
            log.save()
            folder.rename(root / slug)
        # The lock came along with the folder, so no run touches them until the letter is on its way.
        pal = pals.Pal(root / slug)
        with step("send"):
            with log.step("send"):
                letters.send(pal, "0000", pal.ledger()["letters"]["0000"])
        with step("public pages"):
            with log.step("public pages"):
                pages.build()
        log.record["step"] = "done"
    except Exception as error:
        log.error(log.record["step"], error)
        log.record["error"] = store.scrub(f"{type(error).__name__}: {error}")[:500]
        shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        log.finish()
        lock.close()
    return log.record
