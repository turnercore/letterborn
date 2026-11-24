"""The pen pals' home: one Sprite with the sprite/ code on it."""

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
[ -z "$app" ] || [ "$app" = "$0" ] || {{ printf %s "$app"; exit {NOT_OURS}; }}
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

ANOTHER_NAME = "To give this app a Sprite of its own, run: fly secrets set SPRITE_NAME=letterborn-2 -a {}"


class NotInstalled(Exception):
    """There is no Sprite yet, or no code on it."""


class CommandFailed(Exception):
    pass


class Home:
    def __init__(self, app, sprites, name=None):
        self.app = app
        self.name = name or "letterborn"
        self.chosen = bool(name)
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

    def build(self):
        """Create, repair or update the home. Returns while the code is still being installed."""
        run = self.sprites
        if not run.create(self.name):
            self.refuse_others()
        run.write(self.name, f"{BASE}/app", self.app.encode())
        run.write(self.name, f"{BASE}/upload.tar.gz", tarball())
        run.write(self.name, f"{BASE}/install.sh", (ROOT / "control/install-home.sh").read_bytes())
        self.check(
            "sudo mkdir -p /data/public && sudo chown sprite: /data /data/public"
            f" && {{ setsid nohup timeout -k 30 1h bash {BASE}/install.sh </dev/null >/dev/null 2>&1 & }}",
        )
        # The system's Python and a fixed folder, so this never depends on the installed version.
        run.service(
            self.name,
            "diary",
            *("/usr/bin/python3", "-m", "http.server", "8080", "--directory", "/data/public"),
            http_port=8080,
        )
        run.make_public(self.name)

    def refuse_others(self):
        """Someone's own Sprite, or another app's home, must not be changed, let alone made public."""
        found = self.exec(f"{OURS} [ -d {BASE} ] && echo \"${{app:-unmarked}}\"").stdout.strip()
        if found != self.app and not (found == "unmarked" and self.chosen):
            raise CommandFailed(
                f"There is already a Sprite called {self.name}, and this app did not make it."
                f" If you are sure nothing on it is needed, delete it on sprites.dev and try again. {ANOTHER_NAME.format(self.app)}"
            )

    def exec(self, script, *args):
        result = self.sprites.exec(self.name, "bash", "-c", script, self.app, *args)
        if result.code == NOT_OURS:
            raise CommandFailed(
                f"The Sprite {self.name} is the home of another Letterborn app, {result.stdout}."
                f" {ANOTHER_NAME.format(self.app)}"
            )
        return result

    def penpal(self, *args):
        """Run `python -m penpal <args>` on the Sprite and return the JSON it prints."""
        try:
            output = self.check(PENPAL, *args)
        except SpritesError as error:
            if error.status == 404:
                raise NotInstalled from None
            raise
        try:
            return json.loads(output)
        except ValueError:
            raise CommandFailed(f"penpal {args[0]} did not print JSON: {output[-500:]}") from None

    def check(self, script, *args):
        result = self.exec(script, *args)
        if result.code == NOT_INSTALLED:
            raise NotInstalled
        if result.code:
            raise CommandFailed((result.stderr.strip() or result.stdout.strip())[-1000:])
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
