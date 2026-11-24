"""python -m control web | ping | update | state"""

import json
import os
import re
import sys
import time

from .home import VERSION, CommandFailed, NotInstalled, from_environment
from .sprites import SpritesError


RUN = 2 * 60 * 60  # at most this long is waited for a run to finish
KEPT = 5
OURS = "Letterborn, after the run of "  # a checkpoint whose comment starts otherwise is not ours to delete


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


def daily(home):
    """The run, and a checkpoint when it has finished. The checkpoint is extra: whatever goes wrong with it is only printed."""
    started = ping(home)
    if started.get("started"):
        try:
            started["checkpoint"] = checkpoint(home, started["run"])
        except Exception as error:
            print(f"no checkpoint: {error}", flush=True)
    return started


def checkpoint(home, run):
    """Wait for the run, keep the Sprite's disk as it then is, and let go of our oldest. None if the run did not finish."""
    give_up = time.monotonic() + RUN
    while time.monotonic() < give_up:
        time.sleep(60)
        try:
            status = home.penpal("status")
        except (SpritesError, CommandFailed) as error:
            print(f"{error}; looking again in 60 s", flush=True)
            continue
        if status["running"]:
            continue
        last = status["last_run"]
        if not last or last["run"] != run or not last["finished"]:
            return None
        made = home.sprites.checkpoint(home.name, OURS + last["finished"][:10])
        try:
            prune(home)
        except Exception as error:
            print(f"the old checkpoints are still there: {error}", flush=True)
        return made
    return None


def prune(home):
    ours = [one for one in home.sprites.checkpoints(home.name) if (one.get("comment") or "").startswith(OURS)]
    for old in sorted(ours, key=lambda one: one["create_time"])[:-KEPT]:
        home.sprites.drop_checkpoint(home.name, old["id"])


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
    action = {"ping": daily, "update": update, "state": lambda home: report(home.state())}[command]
    try:
        print(json.dumps({"control": VERSION, command: action(home)}), flush=True)
    except (SpritesError, CommandFailed) as error:
        sys.exit(f"control {VERSION}: {command} failed: {error}")


if __name__ == "__main__":
    main()
