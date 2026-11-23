"""What a run did, step by step. Errors are scrubbed of the owner's private settings."""

import time
import traceback
from contextlib import contextmanager

from . import store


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
        begun = time.monotonic()
        try:
            yield
        finally:
            self.record["steps"].append({"step": name, "seconds": round(time.monotonic() - begun, 1)})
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
