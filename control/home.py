"""The pen pals' home: one Sprite with the sprite/ code on it."""

import base64
import io
import json
import os
import tarfile
from pathlib import Path

from .sprites import Sprites, SpritesError

ROOT = Path(__file__).parent.parent
VERSION = (ROOT / "VERSION").read_text().strip() if (ROOT / "VERSION").exists() else "dev"

BASE = "/home/sprite/penpal"
NOT_INSTALLED = 75
NOT_OURS = 76

# Every app's home has the same name, so it says whose it is. $0 is this app.
OURS = f"""
app=$(cat {BASE}/app 2>/dev/null)
[ "$app" = "$0" ] || {{ printf %s "$app"; exit {NOT_OURS}; }}
"""

# The real path, so that a run keeps its own version when an update switches `current`.
PENPAL = f"""{OURS}[ -e {BASE}/current ] || exit {NOT_INSTALLED}
exec "$(readlink -f {BASE}/current)/venv/bin/python" -m penpal "$@"
"""

STATE = f"""{OURS}cat {BASE}/current/VERSION 2>/dev/null || echo
exec 9>>{BASE}/lock
if flock -n 9; then echo idle; else echo installing; fi
cat {BASE}/result 2>/dev/null || echo
tail -n 15 {BASE}/install.log 2>/dev/null
"""


# Text, because exec marks the streams in its reply with control bytes.
# A piece of a file, after the size of the whole.
FILE = f"""{OURS}stat -c %s -- "$1" && tail -c +"$2" -- "$1" | head -c "$3" | base64 -w0
"""
PIECE = 2_000_000  # a scan may have 50 MB, and the control app's machine has 256 MB in all


class NotInstalled(Exception):
    """There is no Sprite yet, or no code on it."""


class CommandFailed(Exception):
    pass


class Home:
    def __init__(self, app, sprites, name=None):
        self.app = app
        self.name = name or "letterborn"
        self.sprites = sprites

    def state(self):
        """None if there is no Sprite, else its URL and what is installed on it."""
        sprite = self.sprites.get(self.name)
        if sprite is None:
            return None
        result = self.exec(STATE)
        # A Sprite that was created but never set up has no folder to look in.
        lines = result.stdout.split("\n", 3) + [""] * 4
        version, installing, log = lines[0], lines[1] == "installing", lines[3].strip()
        return {
            "url": sprite["url"],
            "public": (sprite.get("url_settings") or {}).get("auth") == "public",
            "version": version,
            "installing": installing,
            "failed": not installing and bool(log) and lines[2] != "0",
            "log": log,
        }

    def url(self):
        """Where its public pages are. Does not wake it."""
        return (self.sprites.get(self.name) or {}).get("url")

    def build(self):
        """Create, repair or update the home. Returns while the code is still being installed."""
        run = self.sprites
        if run.create(self.name):
            run.write(self.name, f"{BASE}/app", self.app.encode())
        else:
            self.exec(OURS)
        run.write(self.name, f"{BASE}/upload.tar.gz", tarball())
        run.write(self.name, f"{BASE}/install.sh", (ROOT / "control/install-home.sh").read_bytes())
        self.check(
            "sudo mkdir -p /data/public && sudo chown sprite: /data /data/public"
            f" && {{ setsid nohup timeout -k 30 1h bash {BASE}/install.sh </dev/null >/dev/null 2>&1 & }}"
            # Until it has the lock, state() would say that nothing is being installed.
            f" && for i in {{1..20}}; do flock -n {BASE}/lock true || break; sleep 0.1; done",
        )
        # The system's Python and a fixed folder, so this never depends on the installed version.
        run.service(
            self.name,
            "diary",
            *("/usr/bin/python3", "-m", "http.server", "8080", "--directory", "/data/public"),
            http_port=8080,
        )
        run.make_public(self.name)

    def exec(self, script, *args, stdin=b"", timeout=60):
        """Run a script on the Sprite, if this app made it. Another must not be read, changed or made public."""
        result = self.sprites.exec(self.name, "bash", "-c", script, self.app, *args, stdin=stdin, timeout=timeout)
        if result.code == NOT_OURS:
            whose = (
                f"It is the home of another Letterborn app, {result.stdout}."
                if result.stdout
                else "If you are sure nothing on it is needed, delete it on sprites.dev and try again."
            )
            raise CommandFailed(
                f"There is already a Sprite called {self.name}, and this app did not make it. {whose}"
                " To give this app a Sprite of its own, run the next line with a name you do not use yet:"
                f" fly secrets set SPRITE_NAME=... -a {self.app}"
            )
        return result

    def penpal(self, *args, stdin=b"", scheduled=False, timeout=60):
        """Run `python -m penpal <args>` on the Sprite and return the JSON it prints.

        `scheduled` marks the daily ping, as against the owner's "run now".
        """
        ping = "export PENPAL_PING=1\n" if scheduled else ""
        try:
            output = self.check(ping + PENPAL, *args, stdin=stdin, timeout=timeout)
        except SpritesError as error:
            if error.status == 404:
                raise NotInstalled from None
            raise
        try:
            return json.loads(output)
        except ValueError:
            raise CommandFailed(f"penpal {args[0]} did not print JSON: {output[-500:]}") from None

    def postcard(self, slug, card, timeout):
        return self.penpal("pal", "postcard", slug, stdin=json.dumps(card).encode(), timeout=timeout)

    def file(self, path):
        """Its size, and its bytes in pieces."""

        def piece(start):
            size, _, data = self.check(FILE, path, str(start + 1), str(PIECE)).partition("\n")
            return int(size), base64.b64decode(data)

        size, first = piece(0)

        def pieces():
            at, data = 0, first
            while data:
                yield data
                at += len(data)
                if at >= size:
                    return
                now, data = piece(at)
                if now != size:
                    raise CommandFailed("The file changed while it was read.")

        return size, pieces()

    def check(self, script, *args, stdin=b"", timeout=60):
        result = self.exec(script, *args, stdin=stdin, timeout=timeout)
        if result.code == NOT_INSTALLED:
            raise NotInstalled
        if result.code:
            try:
                message = json.loads(result.stdout)["error"].removeprefix("ValueError: ")  # written for people
            except (ValueError, TypeError, KeyError):
                message = result.stderr.strip() or result.stdout.strip()
            raise CommandFailed(message[-1000:])
        return result.stdout


def tarball():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.add(ROOT / "sprite", "sprite", filter=lambda f: None if "__pycache__" in f.name else f)
        version = f"{VERSION}\n".encode()
        info = tarfile.TarInfo("VERSION")
        info.size = len(version)
        tar.addfile(info, io.BytesIO(version))
    return buffer.getvalue()


def from_environment():
    # SPRITE_NAME is a Fly secret to set by hand: for a second app, or a Sprite that is beyond repair.
    sprites = Sprites(os.environ["SPRITES_TOKEN"])
    return Home(os.environ["FLY_APP_NAME"], sprites, os.environ.get("SPRITE_NAME"))
