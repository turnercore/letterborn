"""What has happened, for the control panel. Only numbers, times and names: no soul, no letter text, no address."""

from . import between, letters, store
from .pal import BLOCK

RECENT = 30
FAILED = "This did not work."  # what went wrong can quote a model's answer, so the panel is not told
STEPS = {
    "lost post": "Checked for replies that did not finish sending", "fetch post": "Looked for new post", "route post": "Worked out who a letter is for",
    "public pages": "Updated the public pages", "town": "Got to know the town", "weather": "Looked at the weather",
    "how unusual the weather is": "Wondered at the weather", "what to pass on": "Chose what to pass on", "news": "Read the news",
    "mood": "Settled on a mood", "their day": "Lived their day", "read": "Read letter", "answer": "Answered letter",
    "send": "Tried to send the reply to letter",
    "send own letter": "Tried to send a letter of their own accord", "whether to write": "Wondered whether to write of their own accord",
    "letter of their own accord": "Wrote a letter of their own accord", "diary": "Wrote their diary",
    "privacy check": "Checked the diary for anything private", "notes": "Kept notes",
    "diary summary": "Summed up the diary", "memory": "Put things in memory", "shoebox": "Filed letters in the shoebox",
    "note from another pen pal": "Read a note from another pen pal",
    "note to another pen pal": "Thought of writing to another pen pal", "deliveries": "Asked what became of posted letters", "day": "Lived the day through",
}


def totals(pal, entries):
    real = {number: entry for number, entry in entries.items() if not letters.unasked(entry)}
    sent = [entry["reply"] for entry in real.values() if entry["state"] == "sent"]
    channels = [reply["payload"]["channel"] for reply in sent]
    return {
        "received": len(real), "replied": len(sent), "waiting": sum(entry["state"] not in ("sent", "discarded") for entry in real.values()),
        "by_email": channels.count("email"), "by_paper": channels.count("paper"),
        "diary_entries": len(pal.diary_dates()),
        "last_in": max((entry["received"] for entry in real.values()), default=None),
        "last_out": max((reply["sent_at"] for reply in sent), default=None),
    }


def avatar(slug):
    names = (f"{slug}/{name}.webp" for name in ("portrait", "signature"))
    return next((f"/{name}" for name in names if (store.data() / "public" / name).exists()), None)


def show(pal):
    """Everything their page in the panel needs. The letters' text and pages, but never the soul, an address or a PDF."""
    entries = pal.ledger()["letters"]
    return {
        "pal": pal.slug, "name": pal.setup["name"], "place": pal.place, "country": pal.place["country"],
        "born": pal.setup["born"], "days_lived": pal.days_lived(), "paused": pal.setup["paused"], "page": f"/{pal.slug}/",
        "avatar": avatar(pal.slug), "portrait": "portrait.png" if (pal.dir / "portrait.png").exists() else None,
        "weather": store.read_json(pal.dir / "weather.json"), "totals": totals(pal, entries),
        "letters": [_letter(pal, number, entry) for number, entry in sorted(entries.items())],
        "diary": [
            {"date": date, "text": text.strip(), "published": published == "yes"}
            for date in reversed(pal.diary_dates()) for published, _, text in reversed(BLOCK.findall(pal.read(f"diary/{date}.md")))
        ],
        "between": between.shown(pal), "activity": activity([pal]),
    }


def _letter(pal, number, entry):
    reply = entry.get("reply")
    return {
        "letter": number, "state": entry["state"], "error": entry.get("error"),
        "in": None if letters.unasked(entry) else {
            "channel": entry["kind"], "received": entry["received"], "read": entry.get("read_at"),
            "text": pal.read(f"letters/{number}-in.md").strip() or None, "files": entry.get("files", []),
        },
        "out": reply and {
            "channel": reply["payload"]["channel"], "status": reply["status"], "reason": reply.get("reason"),
            "choices": letters.choices(entry), "proactive": "next_proactive_after" in entry,
            "answered": reply.get("written_at"), "sent": reply.get("sent_at"), "handed": reply.get("handed_at"),
            "delivery": reply.get("delivery"), "text": pal.read(f"letters/{number}-out.md").strip() or None,
            "pages": reply["payload"]["pages"],
        },
    }


def paper():
    try:
        sent = letters.paper_this_month()
    except Exception:  # a ledger that cannot be read
        sent = None
    return {"enabled": store.setting("paper.enabled"), "sent_this_month": sent, "cap": store.setting("paper.monthly_cap"), "auto_send": store.setting("paper.auto_send")}


def _record(path):
    try:
        return store.read_json(path) or {}
    except ValueError:  # the panel can do without it
        return {}


def last_ping():
    return _record(_ping_path()) or None


def pinged():
    store.write_json(_ping_path(), store.stamp())


def _ping_path():
    return store.data() / "last_ping.json"


def activity(living):
    """What happened, newest first. Things from before their time was kept are left out."""
    found = []
    births = [_record(path) for path in (store.data() / "births").glob("*.json")]
    for pal in living:
        def add(at, kind, letter=None, channel=None, **more):
            if at:
                found.append({
                    "at": at, "kind": kind, "pal": pal.slug, "name": pal.setup["name"], "letter": letter, "channel": channel,
                } | more)

        for born in births:
            if born.get("pal") == pal.slug:
                add(born["finished"] or born["started"], "born")
        try:
            entries = pal.ledger()["letters"]
        except ValueError:
            continue
        for number, entry in entries.items():
            reply = entry.get("reply", {})
            channel = reply.get("payload", {}).get("channel")
            if not letters.unasked(entry):
                add(entry["received"], "arrived", number, entry["kind"])
                add(entry.get("read_at"), "read", number)
                add(reply.get("written_at"), "answered", number, channel)
            if entry["state"] == "sent":
                add(reply["sent_at"], "sent", number, channel, proactive="next_proactive_after" in entry)
                add(reply.get("handed_at"), "handed", number, channel, proactive="next_proactive_after" in entry)
        for _, note in between.notes(pal):
            if note["from"] == pal.slug:
                add(note["written"], "note", to=note["to"], to_name=note["to_name"])
        for date in pal.diary_dates()[-RECENT:]:
            for _, run_id, _ in BLOCK.findall(pal.read(f"diary/{date}.md")):
                add(_ended(pal, run_id), "diary", date=date)
    return sorted(found, key=lambda one: one["at"])[::-1][:RECENT]  # in one second, what came last is first


def _ended(pal, run_id):
    record = _record(pal.dir / "log" / f"{run_id}.json") or _record(store.data() / "births" / f"{run_id}.json")
    return record and (record["finished"] or record["started"])


def lines(record, living):
    """What a run did, in order, in plain English."""
    done = []
    for name, error, judged in _steps(record):
        if not name.startswith("pen pal "):
            done.append({"pal": None, "text": _words(name), "error": error} | judged)
            continue
        slug = name.removeprefix("pen pal ")
        if error:
            done.append({"pal": slug, "text": STEPS["day"], "error": FAILED})
        log = next((_record(p.dir / "log" / f"{record['run']}.json") for p in living if p.slug == slug), {})
        for name, error, judged in _steps(log):
            done.append({"pal": slug, "text": _words(name), "error": error and FAILED} | judged)
    return done


def _steps(record):
    """(step, its error or None, what Jev judged in it). A step that failed has its error noted right before its time."""
    failed, steps = None, record.get("steps", [])
    for step, after in zip(steps, [*steps[1:], {}]):
        if step["step"] != failed or "error" in step:
            timed = after if "error" in step and after.get("step") == step["step"] else step
            yield step["step"], step.get("error"), {"judged": timed["judged"]} if "judged" in timed else {}
        failed = step["step"] if "error" in step else None


def _words(step):
    if step.startswith("send 0000"):
        return "Tried to send their first letter"
    if step in STEPS:
        return STEPS[step]
    verb, _, number = step.partition(" ")
    return f"{STEPS[verb]} {number}" if verb in STEPS and number.isdigit() else step.capitalize()
