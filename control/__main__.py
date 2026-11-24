"""python -m control web | ping | update | state"""

import json
import os
import re
import sys
import time

from .home import VERSION, CommandFailed, NotInstalled, from_environment
from .sprites import SpritesError


def is_scheduled():
    """False for the start the installer makes, right after it has built the image this runs from."""
    built = re.search(r":penpal-(\d+)", os.environ.get("FLY_IMAGE_REF", ""))
    return not built or time.time() - int(built[1]) > 1800


def ping(home):
    """Start the daily run. Tried three times, because a run that has started is not started twice."""
    scheduled = is_scheduled()  # decided once, or a late retry of the installer's start would count as the daily one
    for wait in (15, 60, None):
        try:
            return home.penpal("run", scheduled=scheduled)
        except NotInstalled:
            return {"skipped": "no pen pal home yet"}
        except (SpritesError, CommandFailed) as error:
            if wait is None:
                raise
            print(f"{error}; trying again in {wait} s", flush=True)
            time.sleep(wait)


def update(home):
    """Put this version on the Sprite, if there is a Sprite and it has another version."""
    state = home.state()
    if state is None:
        return {"home": "none"}
    if state["version"] != VERSION and not state["installing"]:
        home.build()
        return {"home": "installing"}
    return report(state)


def report(state):
    if state is None:
        return {"home": "none"}
    ready = state["version"] == VERSION and not state["failed"]
    step = "installing" if state["installing"] else "ready" if ready else "failed"
    return {"home": step, "version": state["version"], "log": state["log"]}


def main():
    command = sys.argv[1]
    if command == "web":
        from waitress import serve

        from .web import create_app

        return serve(create_app(), listen="*:8080", threads=8)
    home = from_environment()
    action = {"ping": ping, "update": update, "state": lambda home: report(home.state())}[command]
    try:
        print(json.dumps({"control": VERSION, command: action(home)}), flush=True)
    except (SpritesError, CommandFailed) as error:
        sys.exit(f"control {VERSION}: {command} failed: {error}")


if __name__ == "__main__":
    main()
