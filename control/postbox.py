"""The open postbox: anyone who reads a diary may hand in a short postcard and gets a handwritten one back.

The cap for the day and whether the postbox is open are the Sprite's to decide: this Machine forgets when it stops.
"""

import ipaddress
import threading
import time
from urllib.parse import urlsplit

from .home import CommandFailed, NotInstalled
from .sprites import SpritesError

FROM, TEXT = 40, 500
AN_HOUR = 5  # postcards from one address
RETRY = 60  # a call that hangs ends by then
WAIT = 55  # Fly's proxy waits 60 seconds

BUSY = "Someone else is at the postbox. Try again in a minute."
SHUT = "This postbox is closed."
ASLEEP = "The postbox cannot be opened just now. Try again in a few minutes."


class Postbox:
    def __init__(self, home):
        self.home = home
        self.one = threading.Lock()  # at a time, whoever they are from, so that a burst cannot overload the Sprite
        self.lately = {}  # sender: when they last wrote
        self.diary = None
        self.asked = float("-inf")

    def origin(self):
        """Where the public diaries are, the one place postcards may come from."""
        # Anybody can make us ask, so one at a time and not again at once.
        if self.diary is None and time.monotonic() - self.asked >= RETRY:
            self.asked = time.monotonic()
            found = urlsplit(self.home.url() or "")
            self.diary = f"{found.scheme}://{found.netloc}" if found.netloc else None
        return self.diary

    def take(self, slug, card, address):
        """(status, answer)"""
        if not isinstance(card, dict):
            card = {}
        who, text = (value.strip() if isinstance(value := card.get(name), str) else "" for name in ("from", "text"))
        if not who or len(who) > FROM:
            return 400, {"error": f"Say who it is from, in at most {FROM} characters."}
        if not text or len(text) > TEXT:
            return 400, {"error": f"Write something, in at most {TEXT} characters."}
        if not self.one.acquire(blocking=False):
            return 503, {"error": BUSY}
        try:
            if not self.count(sender(address)):
                return 429, {"error": f"That is {AN_HOUR} postcards in an hour. Try again later."}
            return self.answer(slug, {"from": who, "text": text})
        finally:
            self.one.release()

    def count(self, who, now=None):
        now = time.monotonic() if now is None else now
        self.lately = {one: kept for one, times in self.lately.items() if (kept := [at for at in times if now - at < 3600])}
        mine = self.lately.setdefault(who, [])
        if len(mine) >= AN_HOUR:
            return False
        mine.append(now)
        return True

    def answer(self, slug, card):
        try:
            found = self.home.postcard(slug, card, timeout=WAIT)
        except NotInstalled:
            return 404, {"error": SHUT}
        except (CommandFailed, SpritesError) as error:  # what they say is for the owner
            print(f"postbox: {error}", flush=True)
            return 503, {"error": ASLEEP}
        if found.get("refused") == "full":
            return 429, {}  # the page says so, by the pen pal's name
        if found.get("refused") == "busy":
            return 503, {"error": BUSY}
        if found.get("refused"):
            return 404, {"error": SHUT}
        return 200, {name: found.get(name) for name in ("text", "image", "strokes")}


def sender(address):
    """One home has many IPv6 addresses, so the network counts."""
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return address
    return str(ipaddress.ip_network(f"{found}/64", strict=False)) if found.version == 6 else str(found)
