"""Signing in to ChatGPT on the Sprite. OpenAI shows the code's page; we only pass on the link and the code."""

import re

from .home import BASE, OURS

# One sign-in at a time: it holds the lock until it is done, or the code has run out.
START = f"""{OURS}cd {BASE}
exec 9>>codex.lock
flock -n 9 || exit 0
setsid nohup timeout 16m codex login --device-auth >codex.log 2>&1 </dev/null &
"""
# Asking again and again also keeps the Sprite awake until they have signed in.
STATE = f"""{OURS}cd {BASE}
if codex login status >/dev/null 2>&1; then echo yes; else echo no; fi
if flock -n codex.lock true; then echo over; else echo waiting; fi
cat codex.log 2>/dev/null || true
"""


def start(home):
    home.check(START)


def state(home):
    signed_in, waiting, log = (home.check(STATE).split("\n", 2) + ["", ""])[:3]
    log = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", log)
    link = re.search(r"https://(?:auth\.openai\.com|chatgpt\.com)/[\w./?=&%-]+", log)
    code = re.search(r"\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b", log)
    pending = waiting == "waiting"
    return {
        "signed_in": signed_in == "yes",
        "waiting": pending,
        "link": link[0] if link and pending else None,
        "code": code[0] if code and pending else None,
        "problem": "" if pending or not log else log.strip()[-500:],
    }
