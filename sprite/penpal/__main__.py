"""python -m penpal <command>. Prints one JSON object; on failure {"error": ...} and exit code 1. See sprite/README.md."""

import argparse
import json
import os
import subprocess
import sys

from . import (
    agentmail, awake, birth, letters, models, overview, owner, pages, pal as pals, paperpost, postcard, run, store,
    usage, world,
)


def detach(*arguments, pass_fds=()):
    """Run the rest of the work in a process that outlives this one."""
    log = store.data() / "cache" / "background.log"
    with open(log, "a") as out:
        subprocess.Popen(
            [sys.executable, "-m", "penpal", *arguments], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
            start_new_session=True, pass_fds=pass_fds,
        )


def setup(args):
    from .hand.weights import WEIGHTS, build

    store.make_tree()
    if not WEIGHTS.exists():
        build()
    world.fetch_towns()
    pages.build()
    return {"ok": True, "data": str(store.data())}


def start_run(args):
    if os.environ.pop("PENPAL_PING", None) == "1":  # the daily ping, and not the owner
        overview.pinged()
    try:
        lock = run.guard(args.force, args.only)
    except run.Skip as reason:
        return {"started": False, "reason": str(reason)}
    run_id = store.new_id()
    if args.wait:
        with awake.awake(f"penpal-{run_id}"):
            return {"started": True, "run": run_id, "result": run.run(run_id, args.only, args.force)}
    # The child inherits the lock, so nothing can start in between.
    half = [*(["--only", args.only] if args.only else []), *(["--force"] if args.force else [])]
    detach("_run", run_id, str(lock.fileno()), *half, pass_fds=(lock.fileno(),))
    return {"started": True, "run": run_id}


def _run(args):
    os.set_inheritable(args.lock, False)
    with awake.awake(f"penpal-{args.id}"):
        run.run(args.id, args.only, args.force)
    return {"run": args.id}


def _place(args):
    if args.random:
        return world.random_town()
    if args.place is not None:
        return world.town(args.place)
    if args.lat is None or args.lon is None:
        raise ValueError("say where: --random, --place ID, or --lat and --lon")
    name = args.name and " ".join(args.name.split())
    if name is not None and not (0 < len(name) <= 80 and name.isprintable()):
        raise ValueError("--name is not a place name")
    return world.place_at(args.lat, args.lon, name)


def place(args):
    if args.search is not None:
        return {"places": world.search(args.search)}
    return _seen(_place(args))


def _seen(found):
    """A place as it is right now."""
    found = dict(found)
    found["local_time"] = world.local_now(found).isoformat(timespec="minutes")
    try:
        found["weather"] = world.weather_words(world.weather(found))
    except Exception:
        found["weather"] = None
    return found


def pal_create(args):
    birth.check_room()
    if args.candidate:
        record, picked = birth.pick(args.candidate)
        found = {key: value for key, value in record["place"].items() if key not in ("local_time", "weather")}
    else:
        found, picked = _place(args), None
    birth_id = store.new_id()
    if args.wait:
        with awake.awake(f"penpal-{birth_id}"):
            return {"birth": birth_id, "place": found, "result": birth.birth(birth_id, found, args.candidate, picked)}
    if picked:  # the child inherits the lock, so nobody else can pick them in between
        detach("_birth", birth_id, json.dumps(found), args.candidate, str(picked.fileno()), pass_fds=(picked.fileno(),))
    else:
        detach("_birth", birth_id, json.dumps(found))
    return {"birth": birth_id, "place": found}


def _birth(args):
    picked = None
    if args.candidate:
        os.set_inheritable(args.lock, False)
        picked = os.fdopen(args.lock, "a")
    with awake.awake(f"penpal-{args.id}"):
        return birth.birth(args.id, json.loads(args.place), args.candidate, picked)


def pal_candidate(args):
    if args.id:
        return birth.shown(args.id)
    candidate_id, lock = birth.new_candidate(_seen(_place(args)), not args.no_portrait)
    detach("_candidate", candidate_id, str(lock.fileno()), pass_fds=(lock.fileno(),))
    return birth.shown(candidate_id)


def _candidate(args):
    os.set_inheritable(args.lock, False)
    with awake.awake(f"penpal-{args.id}"):
        birth.make_candidate(args.id)
    return {"candidate": args.id}


def pal_pause(args):
    with store.locked(store.data() / "locks" / "pals", wait=5):  # not while they are being archived
        pals.named(args.slug).set_paused(not args.off)
    if store.setting("house.open_letters"):  # their postbox comes and goes
        _build_pages()
    return {"pal": args.slug, "paused": not args.off}


def pal_show(args):
    return overview.show(pals.named(args.slug))


def pal_postcard(args):
    card = json.load(sys.stdin)
    try:
        return postcard.answer(args.slug, card.get("from"), card.get("text"))
    except ValueError:  # what is wrong with the card
        raise
    except Exception as error:
        print(store.scrub(f"postcard: {error!r}"), file=sys.stderr)
        raise RuntimeError("the postcard was not answered") from None  # a stranger may be told this


def pal_soul(args):
    if not args.set:
        return {"pal": args.slug, "soul": pals.named(args.slug).read("SOUL.md")}
    soul = sys.stdin.read().strip()
    if not soul:
        raise ValueError("a soul cannot be empty")
    if len(soul) > 20_000 or "\0" in soul:  # it goes on a command line
        raise ValueError("a soul must be plain text of at most 20000 characters")
    with store.locked(store.data() / "locks" / "pals", wait=5):  # not while they are being archived
        store.write(pals.named(args.slug).dir / "SOUL.md", soul + "\n")
    return {"pal": args.slug, "ok": True}


def pal_archive(args):
    try:
        kept = pals.archive(args.slug)
    except store.Locked:
        raise ValueError(f"{args.slug} is in the middle of a run; try again when it is done") from None
    pages.build()
    return {"pal": args.slug, "kept": str(kept)}


def post_seen(args):
    letters.mark_seen(args.source)
    return {"seen": args.source}


def post_begin(args):
    return paperpost.begin()


def paper_test(args):
    return paperpost.test()


def letter_choose(args):
    try:
        entry = letters.choose(args.slug, args.number, args.choice)
    except store.Locked:
        raise ValueError(f"{args.slug} is in the middle of a run; try again when it is done") from None
    status = entry["reply"]["status"]
    if status == "release" and not entry["reply"].get("unfit") and not pals.named(args.slug).setup["paused"]:
        try:
            lock = store.lock(run.lock_path())  # no run looks at what is left of the month's letters meanwhile
        except store.Locked:
            pass  # the next run sends it
        else:
            detach("_send", args.slug, args.number, str(lock.fileno()), pass_fds=(lock.fileno(),))
            status = "sending"
    return {"pal": args.slug, "letter": args.number, "status": status}


def _send(args):
    os.set_inheritable(args.lock, False)
    with awake.awake(f"penpal-{store.new_id()}"):
        letters.send_now(args.slug, args.number)
    return {"pal": args.slug, "letter": args.number}


def letter_pages(args):
    pal = pals.named(args.slug)
    entry = pal.ledger()["letters"].get(args.number)
    if not entry:
        raise ValueError(f"{args.slug} has no letter {args.number!r}")
    files = [pal.dir / name for name in entry.get("files", [])]
    return {"pages": letters.shown(f"{pal.slug}-{args.number}", files)}


def unsorted_pages(args):
    folder = next((f for f in letters.unsorted() if f.name == args.id), None)
    if not folder:
        raise ValueError(f"there is no unsorted letter {args.id!r}")
    return {"pages": letters.shown(folder.name, letters._scans(folder))}


def unsorted_assign(args):
    try:
        letters.assign(args.id, args.slug)
    except store.Locked:
        raise ValueError(f"{args.slug} is in the middle of a run; try again when it is done") from None
    return {"unsorted": args.id, "pal": args.slug}


def _births():
    found = []
    for path in sorted((store.data() / "births").glob("*.json"))[-10:]:
        record = store.read_json(path)
        alive = store.is_locked(store.data() / "penpals" / f".birth-{path.stem}" / ".lock")
        slug = record.get("pal")
        if not record["finished"] and not alive:
            if not slug or not (store.data() / "penpals" / slug).is_dir():
                record["error"] = "it stopped half way"
            elif not store.is_locked(store.data() / "penpals" / slug / ".lock"):
                record["finished"] = record["started"]  # born; the next run sends the first letter
        found.append({"birth": path.stem} | {
            key: record.get(key) for key in ("started", "finished", "place", "country", "step", "name", "pal", "error")
        })
    return found


def status(args):
    living, unsent = [], []
    everyone = pals.pals()
    for one in everyone:
        try:
            entries = one.ledger()["letters"]
        except ValueError:
            living.append({"pal": one.slug, "name": one.setup["name"], "error": "their ledger cannot be read"})
            continue
        states = [entry["state"] for entry in entries.values() if not letters.unasked(entry)]
        living.append({
            "pal": one.slug, "name": one.setup["name"], "place": one.place, "paused": one.setup["paused"],
            "born": one.setup["born"], "days_lived": one.days_lived(), "page": f"/{one.slug}/",
            "avatar": overview.avatar(one.slug), "totals": overview.totals(one, entries),
            "letters": {state: states.count(state) for state in ("received", "transcribed", "answered", "sent")},
            "problems": [
                {"letter": number, "error": entry["error"]} for number, entry in sorted(entries.items()) if "error" in entry
            ],
        })
        for number, entry in letters.unsent(one):
            reply = entry["reply"]
            unsent.append({
                "pal": one.slug, "letter": number, "channel": reply["payload"]["channel"], "status": reply["status"],
                "reason": reply.get("reason"), "pages": [str(one.dir / page) for page in reply["payload"]["pages"]],
                "proactive": "next_proactive_after" in entry,
            })
    waiting = [reply for reply in unsent if reply["status"] == "waiting"]
    unsent = [reply for reply in unsent if reply["status"] != "waiting"]
    pile = []
    for folder in letters.unsorted():
        item = store.read_json(folder / "item.json")
        if not item:  # just assigned
            continue
        pile.append({
            "id": folder.name, "received": item["received"], "state": item["state"], "text": item["text"],
            "files": [str(path) for path in letters._scans(folder)],
        })
    records = sorted((store.data() / "runs").glob("*.json"))
    last = store.read_json(records[-1]) if records else None
    return {
        "pals": living, "running": store.is_locked(run.lock_path()),
        "last_run": last and last | {"lines": overview.lines(last, everyone)}, "births": _births(),
        "last_ping": overview.last_ping(), "paper": overview.paper(), "activity": overview.activity(everyone),
        "waiting": [{key: reply[key] for key in ("pal", "letter", "channel", "proactive", "pages")} for reply in waiting],
        "held_paper": [reply for reply in unsent if reply["channel"] == "paper"],
        "unsent_email": [reply for reply in unsent if reply["channel"] == "email"], "unsorted": pile,
        "owner": {"email_confirmed": bool(owner.confirmed())},
        "usage": usage.summary(last and last["run"]),
    }


def settings_get(args):
    return store.masked_settings()


def settings_set(args):
    changes = json.load(sys.stdin)
    store.change_settings(changes)
    if any(key.startswith("open_letters") for key in changes.get("house", ())):
        _build_pages()
    return store.masked_settings()


def _build_pages():
    try:
        pages.build()
    except Exception as error:
        raise RuntimeError(f"saved, but the public pages could not be built again: {error}") from error


def owner_confirm(args):
    return {"confirmed": owner.confirm(args.code)}


def owner_code(args):
    return {"sent": agentmail.send_code()}


def provider_test(args):
    if args.portrait:
        models.test_portrait()
        return {"ok": True, "provider": models.painter()[0]}
    models.test()
    return {"ok": True, "provider": store.setting("provider.name")}


def parse():
    parser = argparse.ArgumentParser(prog="python -m penpal")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(words, do, help=None):
        name, _, sub = words.partition(" ")
        if sub:
            group = groups.setdefault(name, None) or commands.add_parser(name).add_subparsers(required=True)
            groups[name] = group
            made = group.add_parser(sub, help=help)
        else:
            made = commands.add_parser(name, **({"help": help} if help else {}))
        made.set_defaults(do=do)
        return made

    groups = {}
    command("setup", setup, "fetch the handwriting model and the towns, and create /data")
    made = command("run", start_run, "start the daily run and return at once")
    made.add_argument("--force", action="store_true", help="even if a run finished under 12 hours ago, and with what was put in Box just now")
    made.add_argument("--only", choices=("post", "diary"), help="answer the post, or live the day and write the diary")
    made.add_argument("--wait", action="store_true", help="run in the foreground")
    command("status", status)
    for words, do in (("place", place), ("pal create", pal_create), ("pal candidate", pal_candidate)):
        made = command(words, do)
        made.add_argument("--random", action="store_true")
        made.add_argument("--place", type=int, metavar="GEONAMES_ID")
        made.add_argument("--lat", type=float)
        made.add_argument("--lon", type=float)
        made.add_argument("--name")
        if do is place:
            made.add_argument("--search")
        elif do is pal_candidate:
            made.add_argument("--id", help="the candidate to look at")
            made.add_argument("--no-portrait", action="store_true", help="faster")
        else:
            made.add_argument("--candidate", help="the one to bring to life")
            made.add_argument("--wait", action="store_true", help="stay until the pen pal is born")
    made = command("pal pause", pal_pause)
    made.add_argument("slug")
    made.add_argument("--off", action="store_true", help="carry on")
    command("pal archive", pal_archive).add_argument("slug")
    command("pal show", pal_show, "everything about one pen pal but their soul").add_argument("slug")
    command("pal postcard", pal_postcard, 'answer {"from", "text"} from standard input, and keep nothing').add_argument("slug")
    made = command("pal soul", pal_soul, "for the owner's eyes only")
    made.add_argument("slug")
    made.add_argument("--set", action="store_true", help="replace it with standard input")
    command("post seen", post_seen, "never fetch this item, for a letter already answered").add_argument("source")
    command("post begin", post_begin, "the letters in the scanbox now are old post, and are never fetched")
    command("paper test", paper_test, "can Dropscan and Pingen be reached? Sends nothing")
    for choice in ("release", "redraw", "discard"):
        made = command(f"letter {choice}", letter_choose)
        made.add_argument("slug")
        made.add_argument("number")
        made.set_defaults(choice=choice)
    made = command("letter pages", letter_pages, "the owner's letter as images")
    made.add_argument("slug")
    made.add_argument("number")
    command("unsorted pages", unsorted_pages).add_argument("id")
    made = command("unsorted assign", unsorted_assign)
    made.add_argument("id")
    made.add_argument("slug")
    command("settings get", settings_get)
    command("settings set", settings_set, 'merge {"section": {"key": value}} from standard input')
    command("provider test", provider_test).add_argument("--portrait", action="store_true", help="paint one small picture")
    command("owner code", owner_code, "send the code to their address again")
    command("owner confirm", owner_confirm, "the code in their first email, so that mail from them is answered").add_argument("code")
    made = command("_run", _run)
    made.add_argument("id")
    made.add_argument("lock", type=int)
    made.add_argument("--only")
    made.add_argument("--force", action="store_true")
    made = command("_send", _send)
    made.add_argument("slug")
    made.add_argument("number")
    made.add_argument("lock", type=int)
    made = command("_birth", _birth)
    made.add_argument("id")
    made.add_argument("place")
    made.add_argument("candidate", nargs="?")
    made.add_argument("lock", nargs="?", type=int)
    made = command("_candidate", _candidate)
    made.add_argument("id")
    made.add_argument("lock", type=int)
    return parser.parse_args()


def main():
    args = parse()
    try:
        if args.do is not setup:
            store.make_tree()
        result = args.do(args)
    except Exception as error:
        print(json.dumps({"error": store.scrub(f"{type(error).__name__}: {error}")}))
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
