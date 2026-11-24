"""The daily run: a fixed script. The model only ever writes words; sending, spending and publishing are decided here."""

from datetime import datetime, timedelta

from . import between, day, letters, memory, pages, pal as pals, shoebox, store, town, world
from .log import Log

REST = timedelta(hours=12)


class Skip(Exception):
    """There is no reason to run now."""


def lock_path():
    return store.data() / "locks" / "run"


def last_finished(only=None):
    """The last whole run, or if later the last that was the same half of one."""
    records = sorted((store.data() / "runs").glob("*.json"), reverse=True)
    return next((r for r in map(store.read_json, records) if r["finished"] and r.get("only") in (None, only)), None)


def guard(force, only=None):
    """The run lock, held, if a run may start."""
    try:
        lock = store.lock(lock_path())
    except store.Locked:
        raise Skip("a run is already going") from None
    last = last_finished(only)
    if last and not force and store.now() - datetime.fromisoformat(last["finished"]) < REST:
        lock.close()
        raise Skip("a run finished under 12 hours ago")
    return lock


def run(run_id, only=None, force=False):
    """Everything below the guard. The caller holds the lock and keeps the Sprite awake. `only` "post" or "diary" is half of it."""
    log = Log(store.data() / "runs" / f"{run_id}.json", run_id)
    log.record |= {"only": only, "pals": {}}
    living = pals.pals()

    if only != "diary":
        for one in living:
            with log.step("lost post"):
                with store.locked(one.lock_path):
                    letters.recover(one)
        with log.step("fetch post"):
            letters.fetch(now=force and only == "post")
        for folder in letters.unsorted():
            with log.step("route post"):
                letters.route(folder, living)
    for one in living:
        with log.step(f"pen pal {one.slug}"):
            with store.locked(one.lock_path):
                log.record["pals"][one.slug] = live(one, run_id, only)
    with log.step("public pages"):
        pages.build()
    log.finish()
    return log.record


def live(pal, run_id, only=None):
    log = Log(pal.dir / "log" / f"{run_id}.json", run_id)
    try:
        if not pal.setup["paused"]:
            _day(pal, run_id, log, only)
    except Exception as error:
        log.error("day", error)
    log.finish()
    return "ok" if not log.record["errors"] else f"{log.record['errors']} errors"


def _day(pal, run_id, log, only):
    pal.date = pal.today()
    waiting = []
    if only != "diary":
        # Replies an earlier run left unsent.
        for number, entry in letters.unsent(pal):
            with log.step(f"send {number}"):
                letters.send(pal, number, entry)
        for number, entry in sorted(pal.ledger()["letters"].items()):
            if entry["state"] == "received":
                with log.step(f"read {number}"):
                    _tried(pal, number, entry, lambda: letters.transcribe(pal, number, entry))
        waiting = letters.to_answer(pal)
    if waiting or only != "post":
        _live(pal, run_id, log, waiting, only)
    if only != "diary":
        with log.step("shoebox"):
            shoebox.keep(pal)
        with log.step("deliveries"):
            letters.check_deliveries(pal)


def _live(pal, run_id, log, waiting, only):
    """Their day, the letters they answer in it, and their diary. With "post" nothing new is heard in town, and the next
    diary entry has the letters, and the day that was in them."""
    if only != "post" and not pal.read("town.md"):
        with log.step("town"):
            town.keep(pal)
    weather = None  # yesterday's is not today's
    with log.step("weather"):
        last, weather = store.read_json(pal.dir / "weather.json"), world.weather(pal.place)
        with log.step("how unusual the weather is"):
            weather["notable"] = day.notable(pal, weather, last)
        if only != "post":
            store.write_json(pal.dir / "weather.json", weather)
    new_gossip = day.hear(pal, log) or [] if only != "post" else []
    sources = day.sources(pal, weather, day.worth_telling(pal, log))
    feeling, bias = "calm", pal.setup["hand"]["bias"]
    with log.step("mood"):
        feeling, bias = day.mood(pal, weather)
    context = day.remember(pal, sources)
    lived = pal.dir / "day.md"
    written, _, account = pal.read("day.md").partition("\n")
    if written != pal.date:
        with log.timed("their day"):
            account = day.live(pal, context, feeling)

    context = f"{context}\n\n## what happened today\n{account}\n\nYou feel {feeling}."
    date = world.date_words(world.local_now(pal.place))
    for number in waiting:
        entry = pal.ledger()["letters"][number]
        with log.step(f"answer {number}"):
            _tried(pal, number, entry, lambda: letters.answer(pal, number, entry, context, date, sources, feeling, bias))
        if entry["state"] == "answered":
            with log.step(f"send {number}"):
                letters.send(pal, number, entry)
    if only == "post":
        store.write(lived, f"{pal.date}\n{account}")
        return

    if store.setting("house.penpals_write_each_other"):
        background = f"## what is real\n{sources}\n\n## what happened today\n{account}"  # not what the owner wrote
        between.read_and_answer(pal, log, run_id, background, feeling, bias)
        between.perhaps_write(pal, log, account, background, feeling, bias)

    # Letters read and answered whose news is not in the diary yet, including any a killed run left.
    fresh = [
        number for number, entry in sorted(pal.ledger()["letters"].items())
        if entry["state"] in ("answered", "sent") and not entry.get("noted") and entry["kind"] != "intro"
        and not entry["reply"].get("unfit")  # its text may not be right, and the diary is public
    ]
    correspondence = "\n\n".join(
        f"Letter {n} from your pen pal:\n{pal.read(f'letters/{n}-in.md')}\nYour answer:\n{pal.read(f'letters/{n}-out.md')}"
        for n in fresh
    )
    folders, told = between.fresh(pal)
    correspondence = "\n\n".join(filter(None, [correspondence, *told]))
    with log.timed("diary"):
        entry_text, published, problem = day.keep_diary(pal, context, account, correspondence, run_id)
    if problem:
        log.error("privacy check", problem)
    lived.unlink(missing_ok=True)
    log.record["diary_published"] = published
    with log.timed("notes"):
        day.keep_notes(pal, context, account, correspondence, fresh)
    for number in fresh:
        entry = pal.ledger()["letters"][number]
        entry["noted"] = True
        pal.save_letter(number, entry)
    between.noted(folders)
    with log.step("diary summary"):
        day.summarise(pal)

    with log.step("memory"):
        for number in fresh:
            memory.store(pal, "letter in", number, pal.read(f"letters/{number}-in.md"))
            memory.store(pal, "letter out", number, pal.read(f"letters/{number}-out.md"))
        memory.store(pal, "diary", f"{pal.today()}-{run_id}", entry_text)
        for text, _, url in new_gossip:
            memory.store(pal, "gossip", url, text)


def _tried(pal, number, entry, work):
    try:
        work()
    except Exception as error:
        entry["tries"] = entry.get("tries", 0) + 1
        entry["error"] = store.scrub(f"{type(error).__name__}: {error}")[:300]
        pal.save_letter(number, entry)
        raise
