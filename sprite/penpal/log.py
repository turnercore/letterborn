"""What a run did, step by step. Errors are scrubbed of the owner's private settings."""

import time
import traceback
from contextlib import contextmanager
from contextvars import ContextVar

from . import store

_judged = ContextVar("judged", default=None)


def judged(said):
    """Keep what Jev said with the step that is being timed."""
    if _judged.get() is not None:
        _judged.get().append(said)


class Log:
    def __init__(self, path, run_id):
        self.path = path
        self.record = {"run": run_id, "started": store.stamp(), "finished": None, "steps": [], "errors": 0}
        self.save()

    def save(self):
        store.write_json(self.path, self.record)

    @contextmanager
    def step(self, name):
        """Time a step. A failure in it is logged and goes no further."""
        with self.timed(name):
            try:
                yield
            except Exception as error:
                self.error(name, error)

    @contextmanager
    def timed(self, name):
        begun, said = time.monotonic(), []
        before = _judged.set(said)
        try:
            yield
        finally:
            _judged.reset(before)
            self.record["steps"].append({"step": name, "seconds": round(time.monotonic() - begun, 1)} | ({"judged": said} if said else {}))
            self.save()

    def error(self, name, error):
        self.record["errors"] += 1
        where = traceback.extract_tb(error.__traceback__)[-1:]
        self.record["steps"].append({
            "step": name, "error": store.scrub(f"{type(error).__name__}: {error}")[:500],
            "at": "".join(f"{frame.name}:{frame.lineno}" for frame in where),
        })

    def finish(self):
        self.record["finished"] = store.stamp()
        self.save()
