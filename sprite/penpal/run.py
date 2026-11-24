"""The daily run: a fixed script. The model only ever writes words; sending, spending and publishing are decided here."""

from datetime import datetime, timedelta

from . import day, letters, memory, pages, pal as pals, shoebox, store, town, world
from .log import Log

REST = timedelta(hours=12)


class Skip(Exception):
    """There is no reason to run now."""


def lock_path():
    return store.data() / "locks" / "run"


def last_finished():
    records = sorted((store.data() / "runs").glob("*.json"), reverse=True)
    return next((r for r in map(store.read_json, records) if r["finished"]), None)


def guard(force):
    """The run lock, held, if a run may start."""
    try:
        lock = store.lock(lock_path())
    except store.Locked:
        raise Skip("a run is already going") from None
    last = last_finished()
    if last and not force and store.now() - datetime.fromisoformat(last["finished"]) < REST:
        lock.close()
        raise Skip("a run finished under 12 hours ago")
    return lock


def run(run_id):
    """Everything below the guard. The caller holds the lock and keeps the Sprite awake."""
    log = Log(store.data() / "runs" / f"{run_id}.json", run_id)
    log.record["pals"] = {}
    living = pals.pals()

    for one in living:
        with log.step("lost post"):
            with store.locked(one.lock_path):
                letters.recover(one)
    with log.step("fetch post"):
        letters.fetch()
    for folder in letters.unsorted():
        with log.step("route post"):
            letters.route(folder, living)
    for one in living:
        with log.step(f"pen pal {one.slug}"):
            with store.locked(one.lock_path):
                log.record["pals"][one.slug] = live(one, run_id)
    with log.step("public pages"):
        pages.build()
    log.finish()
    return log.record


def live(pal, run_id):
    log = Log(pal.dir / "log" / f"{run_id}.json", run_id)
    try:
        if not pal.setup["paused"]:
            _day(pal, run_id, log)
    except Exception as error:
        log.error("day", error)
    log.finish()
    return "ok" if not log.record["errors"] else f"{log.record['errors']} errors"


def _day(pal, run_id, log):
    pal.date = pal.today()
    # Replies an earlier run left unsent.
    for number, entry in letters.unsent(pal):
        with log.step(f"send {number}"):
            letters.send(pal, number, entry)

    if not pal.read("town.md"):
        with log.step("town"):
            store.write(pal.dir / "town.md", town.dossier(pal.place))
    weather = store.read_json(pal.dir / "weather.json")
    with log.step("weather"):
        last, weather = weather, world.weather(pal.place)
        with log.step("how unusual the weather is"):
            weather["notable"] = day.notable(pal, weather, last)
        store.write_json(pal.dir / "weather.json", weather)
    new_gossip = day.hear(pal, log) or []
    sources = day.sources(pal, weather, day.worth_telling(pal, log))
    feeling, bias = "calm", pal.setup["hand"]["bias"]
    with log.step("mood"):
        feeling, bias = day.mood(pal, weather)
    with log.timed("their day"):
        account = day.live(pal, day.remember(pal, sources), feeling)

    for number, entry in sorted(pal.ledger()["letters"].items()):
        if entry["state"] == "received":
            with log.step(f"read {number}"):
                _tried(pal, number, entry, lambda: letters.transcribe(pal, number, entry))

    context = f"{day.remember(pal, sources)}\n\n## what happened today\n{account}\n\nYou feel {feeling}."
    date = world.date_words(world.local_now(pal.place))
    for number in letters.to_answer(pal):
        entry = pal.ledger()["letters"][number]
        with log.step(f"answer {number}"):
            _tried(pal, number, entry, lambda: letters.answer(
                pal, number, entry, context, date, sources, feeling, bias
            ))
        if entry["state"] == "answered":
            with log.step(f"send {number}"):
                letters.send(pal, number, entry)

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
    with log.timed("diary"):
        entry_text, published, problem = day.keep_diary(pal, context, account, correspondence, run_id)
    if problem:
        log.error("privacy check", problem)
    log.record["diary_published"] = published
    with log.timed("notes"):
        day.keep_notes(pal, context, account, correspondence, fresh)
    for number in fresh:
        entry = pal.ledger()["letters"][number]
        entry["noted"] = True
        pal.save_letter(number, entry)
    with log.step("diary summary"):
        day.summarise(pal)

    with log.step("memory"):
        for number in fresh:
            memory.store(pal, "letter in", number, pal.read(f"letters/{number}-in.md"))
            memory.store(pal, "letter out", number, pal.read(f"letters/{number}-out.md"))
        memory.store(pal, "diary", f"{pal.today()}-{run_id}", entry_text)
        for text, _, url in new_gossip:
            memory.store(pal, "gossip", url, text)
    with log.step("shoebox"):
        shoebox.keep(pal)
    with log.step("deliveries"):
        letters.check_deliveries(pal)


def _tried(pal, number, entry, work):
    try:
        work()
    except Exception as error:
        entry["tries"] = entry.get("tries", 0) + 1
        entry["error"] = store.scrub(f"{type(error).__name__}: {error}")[:300]
        pal.save_letter(number, entry)
        raise
