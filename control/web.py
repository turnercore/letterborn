"""The wizard and panel: a JSON API over the Sprite, and the built pages in control/ui.

Stateless: everything it shows is read from the Sprite.
"""

import hashlib
import hmac
import json
import os
import re
import threading
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, request, send_from_directory, session

from . import codex
from .connect import SERVICES, Refused, check_pingen, connect
from .home import VERSION, CommandFailed, NotInstalled, from_environment
from .sprites import SpriteDown, SpritesError

PAGES = ("/", "/login", "/welcome", "/home", "/mind", "/connectors", "/address", "/birth", "/letter", "/settings")


def create_app(home=None):
    password = os.environ.get("ADMIN_PASSWORD", "")
    token = os.environ.get("SPRITES_TOKEN", "")
    app = Flask(__name__)
    app.config.update(
        # Changing either secret signs everyone out.
        SECRET_KEY=hashlib.sha256(f"session\0{password}\0{token}".encode()).digest(),
        SESSION_COOKIE_SECURE=True,
        # Lax keeps other sites from posting with the owner's cookie.
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    login_lock = threading.Lock()

    if not (password and token):

        @app.before_request
        def not_configured():
            return "Set the Fly secrets ADMIN_PASSWORD and SPRITES_TOKEN, then come back.", 503

        return app

    home = home or from_environment()

    @app.before_request
    def same_origin():
        origin = request.headers.get("Origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
            abort(403)

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            # Pictures of the pen pals come from their public diary, and of those not born yet in the reply.
            "default-src 'self'; img-src 'self' data: https://*.sprites.app;"
            " form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        elif request.path.startswith("/static/assets/"):  # named after their content
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    def private(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("owner"):
                return jsonify(error="Please sign in."), 401
            return view(*args, **kwargs)

        return wrapper

    @app.errorhandler(SpriteDown)
    def down(error):
        return jsonify(error=str(error)), 503

    @app.errorhandler(SpritesError)
    @app.errorhandler(CommandFailed)
    def failed(error):
        if getattr(error, "status", None) == 401:
            error = "The Sprites token was refused. Run the install command again with a new one."
        return jsonify(error=str(error)), 502

    @app.errorhandler(NotInstalled)
    def not_installed(error):
        return jsonify(error="The pen pals have no home yet."), 409

    @app.errorhandler(Refused)
    def refused(error):
        return jsonify(error=str(error)), 400

    def given(*names):
        """The texts in the request, which must all be there."""
        body = request.get_json()
        values = [body.get(name) if isinstance(body, dict) else None for name in names]
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise Refused("Something is missing. Fill it in and try again.")
        return [value.strip() for value in values]

    # The pages hold no data and no secrets: what they show comes from the API below.
    def page():
        return send_from_directory(app.static_folder, "index.html")

    for path in PAGES:
        app.add_url_rule(path, "page", page)

    @app.post("/api/login")
    def login():
        body = request.get_json()
        given = body.get("password") if isinstance(body, dict) else ""
        # One guess at a time, and a second's wait for each wrong one. Others are turned away
        # at once, so that a flood of guesses cannot keep every thread waiting.
        if not login_lock.acquire(blocking=False):
            return jsonify(error="Too many tries. Wait a moment."), 429
        try:
            if not hmac.compare_digest(str(given).encode(), password.encode()):
                time.sleep(app.config.get("WRONG_PASSWORD_WAIT", 1))
                return jsonify(error="That is not the password."), 403
        finally:
            login_lock.release()
        session.permanent = True
        session["owner"] = True
        return jsonify(ok=True)

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/home")
    @private
    def read_home():
        return jsonify(home=home.state(), version=VERSION)

    @app.post("/api/home")
    @private
    def build_home():
        home.build()
        return jsonify(home=home.state(), version=VERSION)

    @app.get("/api/overview")
    @private
    def overview():
        state, status, problem = home.state(), None, None
        if state and state["version"]:
            try:
                status = home.penpal("status")
            except CommandFailed as error:
                problem = str(error)
        return jsonify(home=state, version=VERSION, status=status, problem=problem)

    @app.post("/api/run")
    @private
    def run_now():
        return jsonify(home.penpal("run", "--force"))

    # The wizard, from step 3 on.

    @app.get("/api/setup")
    @private
    def setup():
        return jsonify(settings=home.penpal("settings", "get"), status=home.penpal("status"), sprite=home.name)

    @app.post("/api/provider/test")
    @private
    def test_provider():
        try:
            return jsonify(home.penpal("provider", "test", timeout=50))  # Fly's proxy waits 60 seconds
        except SpriteDown:
            raise CommandFailed("It did not answer within 50 seconds. Try again.") from None

    @app.get("/api/codex")
    @private
    def codex_state():
        return jsonify(codex.state(home))

    @app.post("/api/codex")
    @private
    def codex_start():
        codex.start(home)
        return jsonify(codex.state(home))

    @app.post("/api/connect/<service>")
    @private
    def connect_service(service):
        if service not in SERVICES:
            abort(404)
        names = ("key", "scanbox") if service == "dropscan" else ("key",)
        return jsonify(connect(home, service, *given(*names)))

    @app.post("/api/pingen")
    @private
    def pingen():
        client_id, client_secret = given("client_id", "client_secret")
        check_pingen(client_id, client_secret)
        changes = {"pingen": {"client_id": client_id, "client_secret": client_secret}}
        return jsonify(home.penpal("settings", "set", stdin=json.dumps(changes).encode()))

    @app.get("/api/places")
    @private
    def places():
        return jsonify(home.penpal("place", f"--search={request.args.get('q', '').strip()}"))

    def where(place):
        """A place as options for the command line."""
        place = place if isinstance(place, dict) else {}
        if type(place.get("id")) is int:
            return [f"--place={place['id']}"]
        if all(type(place.get(key)) in (int, float) for key in ("lat", "lon")):
            return [f"--lat={place['lat']}", f"--lon={place['lon']}"]
        return ["--random"]

    @app.post("/api/place")
    @private
    def place():
        options = where(request.get_json())
        found = home.penpal("place", *options)
        if len(options) == 2:  # a spot on the map keeps its own coordinates, but they live in the town nearest to it
            found = home.penpal("place", f"--place={found['id']}")
        return jsonify(found)

    @app.post("/api/candidates")
    @private
    def new_candidate():
        body = request.get_json()
        body = body if isinstance(body, dict) else {}
        options = where(body.get("place")) + (["--no-portrait"] if body.get("portrait") is False else [])
        return jsonify(home.penpal("pal", "candidate", *options))

    @app.get("/api/candidates/<candidate>")
    @private
    def read_candidate(candidate):
        return jsonify(home.penpal("pal", "candidate", f"--id={candidate}"))

    @app.post("/api/candidates/<candidate>/pick")
    @private
    def pick(candidate):
        return jsonify(home.penpal("pal", "create", f"--candidate={candidate}"))

    @app.post("/api/owner/confirm")
    @private
    def confirm():
        return jsonify(home.penpal("owner", "confirm", "--", *given("code")))

    @app.post("/api/owner/code")
    @private
    def send_code():
        return jsonify(home.penpal("owner", "code"))

    @app.get("/api/letters/<pal>/<letter>")
    @private
    def letter(pal, letter):
        if not (re.fullmatch(r"[a-z0-9-]+", pal) and re.fullmatch(r"\d{4}", letter)):
            abort(404)
        return jsonify(pages=[f"/api/letters/{pal}/{letter}/{name}" for name in home.pages(pal, letter)])

    @app.get("/api/letters/<pal>/<letter>/<name>")
    @private
    def letter_page(pal, letter, name):
        kinds = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}
        found = re.fullmatch(r"page-\d+\.(\w+)", name)
        if not (re.fullmatch(r"[a-z0-9-]+", pal) and re.fullmatch(r"\d{4}", letter) and found and found[1] in kinds):
            abort(404)
        return Response(home.page(pal, letter, name), mimetype=kinds[found[1]])

    @app.get("/api/settings")
    @private
    def settings():
        return jsonify(home.penpal("settings", "get"))

    @app.post("/api/settings")
    @private
    def change_settings():
        # On standard input, because an address ends up in logs and a setting may be a secret.
        changes = json.dumps(request.get_json()).encode()
        return jsonify(home.penpal("settings", "set", stdin=changes))

    return app
