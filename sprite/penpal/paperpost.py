"""Paper, between the post and the owner's Dropscan and Pingen accounts: `paper/` with their settings filled in."""

import shutil
import urllib.error

from . import letters, post, store
from .paper import dropscan, pingen


class Unscanned(Exception):
    """A letter came and we cannot have its scan. Says so in words for the owner."""


# In: Dropscan


def ready():
    return bool(store.setting("dropscan.connector") and store.setting("dropscan.scanbox"))


def _scanbox():
    """The API's id for it: the number in the address, without the zeros in front (checked on our account, 24 Nov)."""
    number = store.setting("dropscan.scanbox").strip().lstrip("#")
    if not (number.isascii() and number.isdigit()):
        raise ValueError("the scanbox number is not a number")
    return str(int(number))


def _begun():
    return store.data() / "dropscan.json"


class _Seen:
    def __contains__(self, id):
        return letters._seen(f"dropscan:{id}")


def fetch():
    box = _scanbox()
    if box not in store.read_json(_begun(), {}):  # old post would be answered
        raise ValueError("paper post in is not set up yet: `post begin` has not been run for this scanbox")
    problems = []
    folder = store.data() / "cache" / "dropscan"
    shutil.rmtree(folder, ignore_errors=True)  # what a killed run left
    for mailing in dropscan.fetch(store.setting("dropscan.connector"), folder, _Seen(), box):
        if mailing.status == "ready":
            yield post.Item(f"dropscan:{mailing.id}", "paper", [mailing.pdf], mailing.pdf.unlink)
        elif mailing.status == "no-scan":  # say so once
            letters.mark_seen(f"dropscan:{mailing.id}")
        if mailing.detail and mailing.status != "not-scanned":
            problems.append(f"{mailing.detail} (dropscan:{mailing.id})")
    if problems:
        raise Unscanned("a letter at Dropscan needs you. " + " ".join(problems))


def begin():
    """What is in the scanbox now is dealt with. Only the first time, or it would swallow a letter that is on its way in."""
    if not ready():
        raise ValueError("Dropscan is not set up yet: it needs a connector and a scanbox number")
    box = _scanbox()
    with store.locked(store.data() / "locks" / "begin", wait=60):
        begun = store.read_json(_begun(), {})
        if box in begun:
            return {"begun": begun[box], "seen": 0}
        old = dropscan.list_mailings(store.setting("dropscan.connector"), box)
        for mailing in old:
            try:
                letters.mark_seen(f"dropscan:{mailing['uuid']}")
            except ValueError:  # a pen pal has it already
                pass
        begun[box] = store.stamp()
        store.write_json(_begun(), begun)
        return {"begun": begun[box], "seen": len(old)}


# Out: Pingen


def _account():
    return store.setting("pingen.client_id"), store.setting("pingen.client_secret")


def can_send():
    return all(_account())


def send(payload, folder):
    try:
        return "pingen:" + pingen.send(*_account(), folder / payload["pdf"], payload["key"], colour=payload["colour"])
    except pingen.NotSent as error:
        raise post.SendFailed(str(error)) from error


def find(payload):
    found = pingen.find(*_account(), payload["key"])
    return found and f"pingen:{found}"


def delivery(provider_id):
    """In our own words: Pingen's could hold the address."""
    letter = pingen.status(*_account(), provider_id.removeprefix("pingen:"))
    if letter.state == "delivered":
        return "delivered"
    if letter.detail == "awaiting_credits":
        return "The letter waits at Pingen: the account has no credit left."
    if letter.state == "rejected":
        return "Pingen did not post the letter. Its own pages say why."
    if letter.state == "unknown":
        return "Pingen does not say what became of the letter. It may have been deleted there."
    return None


# For the wizard


def test():
    """Do both accounts answer? Reads only: nothing is sent, opened or changed."""
    found = {"pingen": _pingen_works(), "dropscan": _dropscan_works()}
    return {"ok": all(one["ok"] for one in found.values())} | found


def _result(ok, message, **more):
    return {"ok": ok, "message": store.scrub(message), **more}


def _pingen_works():
    if not can_send():
        return _result(False, "Pingen is not set up yet: it needs a client id and a client secret.")
    try:
        pingen.check(*_account())
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403):
            return _result(False, f"Pingen refused (it answered {error.code}). Check the client id and the client secret.")
        return _result(False, f"Pingen is having trouble: it answered {error.code}. Try again later.")
    except (OSError, ValueError, LookupError) as error:
        return _result(False, f"Pingen did not work: {error}")
    return _result(True, "Pingen works.")


def _dropscan_works():
    if not ready():
        return _result(False, "Dropscan is not set up yet: it needs a connector and a scanbox number.", begun=None)
    begun = None
    try:
        box = _scanbox()
        begun = store.read_json(_begun(), {}).get(box)
        mailings = dropscan.check(store.setting("dropscan.connector"), box)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return _result(False, "Dropscan has no scanbox with this number, or the connector is gone.", begun=begun)
        if error.code in (400, 401, 403):
            return _result(
                False, f"Dropscan could not be read (the answer was {error.code}). Check the connector and its Dropscan token.",
                begun=begun,
            )
        return _result(False, f"Dropscan is having trouble: it answered {error.code}. Try again later.", begun=begun)
    except (OSError, ValueError, LookupError) as error:
        return _result(False, f"Dropscan did not work: {error}", begun=begun)
    unscanned = sum(not mailing.get("scanned_at") for mailing in mailings)
    return _result(
        True, f"Dropscan works. There {'is 1 letter' if len(mailings) == 1 else f'are {len(mailings)} letters'} in the "
        f"scanbox, {unscanned} of them not scanned.", begun=begun,
    )
