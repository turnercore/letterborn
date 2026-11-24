"""The pen pals' home: one Sprite, by default named after the Fly app, with the sprite/ code on it."""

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

# The real path, so that a run keeps its own version when an update switches `current`.
PENPAL = f"""
[ -e {BASE}/current ] || exit {NOT_INSTALLED}
exec "$(readlink -f {BASE}/current)/venv/bin/python" -m penpal "$@"
"""

STATE = f"""
cat {BASE}/current/VERSION 2>/dev/null || echo
exec 9>>{BASE}/lock
if flock -n 9; then echo idle; else echo installing; fi
cat {BASE}/result 2>/dev/null || echo
tail -n 15 {BASE}/install.log 2>/dev/null
"""


class NotInstalled(Exception):
    """There is no Sprite yet, or no code on it."""


class CommandFailed(Exception):
    pass


class Home:
    def __init__(self, name, sprites):
        self.name = name
        self.sprites = sprites

    def state(self):
        """None if there is no Sprite, else its URL and what is installed on it."""
        sprite = self.sprites.get(self.name)
        if sprite is None:
            return None
        result = self.sprites.exec(self.name, "bash", "-c", STATE)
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
        # Someone's own Sprite of this name must not be changed, let alone made public.
        if not run.create(self.name) and run.exec(self.name, "test", "-d", BASE).code:
            raise CommandFailed(
                f"There is already a Sprite called {self.name}, and no pen pals live in it."
                " Delete it on sprites.dev if you do not need it, then try again."
            )
        run.write(self.name, f"{BASE}/upload.tar.gz", tarball())
        run.write(self.name, f"{BASE}/install.sh", (ROOT / "control/install-home.sh").read_bytes())
        self.check(
            "bash",
            "-c",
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

    def penpal(self, *args):
        """Run `python -m penpal <args>` on the Sprite and return the JSON it prints."""
        try:
            output = self.check("bash", "-c", PENPAL, "penpal", *args)
        except SpritesError as error:
            if error.status == 404:
                raise NotInstalled from None
            raise
        try:
            return json.loads(output)
        except ValueError:
            raise CommandFailed(f"penpal {args[0]} did not print JSON: {output[-500:]}") from None

    def check(self, *argv):
        result = self.sprites.exec(self.name, *argv)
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
    # SPRITE_NAME is a Fly secret to set by hand, for an owner whose first Sprite is beyond repair.
    name = os.environ.get("SPRITE_NAME") or f"{os.environ['FLY_APP_NAME']}-home"
    return Home(name, Sprites(os.environ["SPRITES_TOKEN"]))
