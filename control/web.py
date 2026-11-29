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
from .connect import SERVICES, Refused, boxes, check_pingen, connect, take_box
from .home import VERSION, CommandFailed, NotInstalled, from_environment
from .postbox import ASLEEP, Postbox
from .sprites import SpriteDown, SpritesError

PAGES = ("/", "/login", "/welcome", "/home", "/mind", "/connectors", "/address", "/birth", "/letter", "/settings", "/unsorted", "/penpals/<name>")
FILES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "pdf": "application/pdf"}
WRITTEN = r"(?:letters/[0-9]{4}-out|between/[0-9]{8}T[0-9]{12}-[0-9a-f]{4})/page-[0-9]+"  # by a pen pal, in their folder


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
    postbox = Postbox(home)

    @app.before_request
    def same_origin():
        origin = request.headers.get("Origin")
        # The postbox has a check of its own.
        if request.method == "POST" and request.endpoint != "open_mail" and origin and urlsplit(origin).netloc != request.host:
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
        if request.endpoint == "penpal_file" and "/page-" in request.path and response.status_code == 200:
            response.headers["Cache-Control"] = "private, max-age=600"
        elif request.endpoint != "static":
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

    def body():
        found = request.get_json()
        if not isinstance(found, dict):
            raise Refused("Something is missing. Fill it in and try again.")
        return found

    def given(*names):
        """The texts in the request, which must all be there."""
        found = body()
        values = [found.get(name) for name in names]
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise Refused("Something is missing. Fill it in and try again.")
        return [value.strip() for value in values]

    # The pages hold no data and no secrets: what they show comes from the API below.
    def page(name=None):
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
        only = body().get("only")
        if only not in (None, "post", "diary"):
            abort(400)
        return jsonify(home.penpal("run", "--force", *(["--only", only] if only else [])))

    # The wizard, from step 3 on.

    @app.get("/api/setup")
    @private
    def setup():
        return jsonify(settings=home.penpal("settings", "get"), status=home.penpal("status"), sprite=home.name)

    @app.post("/api/provider/test")
    @private
    def test_provider():
        """Switch to the provider that was asked for, and back if it does not answer."""
        before, name = home.penpal("settings", "get", timeout=10)["provider"], body().get("name")
        switch = lambda provider: home.penpal("settings", "set", stdin=json.dumps({"provider": provider}).encode(), timeout=10)
        changed = bool(name) and name != before.get("name")
        models = {key: before.get(key) for key in ("model", "research_model", "decision_model") if key == "model" or before.get(key)}
        if changed:
            switch({"name": name, **dict.fromkeys(models)})  # a model belongs to its provider
        try:
            return jsonify(home.penpal("provider", "test", timeout=40))  # Fly's proxy waits 60 seconds
        except (CommandFailed, SpritesError) as error:
            if changed:
                switch({"name": before.get("name"), **models})
            if isinstance(error, SpriteDown):
                raise CommandFailed("It did not answer within 40 seconds. Try again.") from None
            raise

    @app.post("/api/portrait/test")
    @private
    def test_portrait():
        try:
            return jsonify(home.penpal("provider", "test", "--portrait", timeout=50))
        except SpriteDown:
            raise CommandFailed("There was no picture within 50 seconds. Try again.") from None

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

    @app.post("/api/box/start")
    @private
    def box_start():
        session["boxes"] = boxes(home)
        return jsonify(link=home.sprites.box_sign_in())

    @app.post("/api/box")
    @private
    def box():
        if "boxes" not in session:
            return jsonify(error="Start signing in to Box first."), 409
        return jsonify(take_box(home, session["boxes"]))

    @app.post("/api/pingen")
    @private
    def pingen():
        client_id, client_secret = given("client_id", "client_secret")
        check_pingen(client_id, client_secret)
        changes = {"pingen": {"client_id": client_id, "client_secret": client_secret}}
        return jsonify(home.penpal("settings", "set", stdin=json.dumps(changes).encode()))

    @app.post("/api/paper/test")
    @private
    def test_paper():
        return jsonify(home.penpal("paper", "test", timeout=50))

    @app.post("/api/post/begin")
    @private
    def begin_post():
        return jsonify(home.penpal("post", "begin", timeout=50))

    @app.get("/api/places")
    @private
    def places():
        return jsonify(home.penpal("place", f"--search={request.args.get('q', '').strip()}"))

    def where(place):
        """A place as options for the command line."""
        if not place:
            return ["--random"]
        if isinstance(place, dict) and type(place.get("id")) is int:
            return [f"--place={place['id']}"]
        if isinstance(place, dict) and all(type(place.get(key)) in (int, float) for key in ("lat", "lon")):
            return [f"--lat={place['lat']}", f"--lon={place['lon']}"]
        raise Refused("That is not a place.")

    @app.post("/api/place")
    @private
    def place():
        options = where(body())
        found = home.penpal("place", *options, timeout=25)
        if len(options) == 2:  # a spot on the map keeps its own coordinates, but they live in the town nearest to it
            found = home.penpal("place", f"--place={found['id']}", timeout=25)
        return jsonify(found)

    @app.post("/api/candidates")
    @private
    def new_candidate():
        wanted = body()
        options = where(wanted.get("place")) + (["--no-portrait"] if wanted.get("portrait") is False else [])
        return jsonify(home.penpal("pal", "candidate", *options))

    @app.get("/api/candidates/<candidate>")
    @private
    def read_candidate(candidate):
        try:
            return jsonify(home.penpal("pal", "candidate", f"--id={candidate}"))
        except CommandFailed as error:  # the home answered, so asking again will not help
            return jsonify(error=str(error)), 404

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

    # The panel: one pen pal, and the pile of post for nobody.

    def name_in_path(value):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", value):
            abort(404)
        return value

    @app.get("/api/penpals/<pal>")
    @private
    def show(pal):
        return jsonify(home.penpal("pal", "show", name_in_path(pal)))

    @app.get("/api/penpals/<pal>/<path:name>")
    @private
    def penpal_file(pal, name):
        path = f"penpals/{name_in_path(pal)}/{name}"
        if re.fullmatch(rf"{WRITTEN}\.json", name):  # how the page was written
            return file(path, "json", {"json": "application/json"})
        found = re.fullmatch(rf"(?:{WRITTEN}|letters/\d{{4}}-in-\d+)\.(\w+)", name)
        return file(path, found and found[1])

    @app.get("/api/unsorted/<item>/<name>")
    @private
    def unsorted_file(item, name):
        found = re.fullmatch(r"\d+\.(\w+)", name)
        return file(f"unsorted/{name_in_path(item)}/{name}", found and found[1])

    # What came in as a PDF, as pictures.

    @app.get("/api/penpals/<pal>/letters/<letter>/pages")
    @private
    def letter_pages(pal, letter):
        if not re.fullmatch(r"\d{4}", letter):
            abort(404)
        return pages("letter", name_in_path(pal), letter)

    @app.get("/api/unsorted/<item>/pages")
    @private
    def unsorted_pages(item):
        return pages("unsorted", name_in_path(item))

    def pages(of, *which):
        found = home.penpal(of, "pages", *which, timeout=50)["pages"]
        return jsonify(pages=[path.replace("/data/cache/pages-", "/api/pages/", 1) for path in found])

    @app.get("/api/pages/<folder>/<name>")
    @private
    def page_file(folder, name):
        if not re.fullmatch(r"\d+\.jpg", name):
            abort(404)
        return file(f"cache/pages-{name_in_path(folder)}/{name}", "jpg")

    def file(path, ending, kinds=FILES):
        if ending not in kinds:
            abort(404)
        size, pieces = home.file(f"/data/{path}")
        headers = {"Content-Length": size}
        if ending == "pdf":  # what came in is not ours, and a PDF in a browser is a program of its own
            headers["Content-Disposition"] = "attachment"
        return Response(pieces, mimetype=kinds[ending], headers=headers)

    @app.post("/api/penpals/<pal>/pause")
    @private
    def pause(pal):
        on = body().get("paused") is True
        return jsonify(home.penpal("pal", "pause", name_in_path(pal), *([] if on else ["--off"])))

    @app.post("/api/penpals/<pal>/archive")
    @private
    def archive(pal):
        return jsonify(home.penpal("pal", "archive", name_in_path(pal)))

    # A post, so that nothing on the way keeps or prefetches it.
    @app.post("/api/penpals/<pal>/soul")
    @private
    def soul(pal):
        return jsonify(home.penpal("pal", "soul", name_in_path(pal)))

    @app.post("/api/penpals/<pal>/soul/change")
    @private
    def change_soul(pal):
        [text] = given("soul")
        return jsonify(home.penpal("pal", "soul", name_in_path(pal), "--set", stdin=text.encode()))

    @app.post("/api/penpals/<pal>/letters/<letter>/<any(release, redraw, discard):choice>")
    @private
    def choose(pal, letter, choice):
        if not re.fullmatch(r"\d{4}", letter):
            abort(404)
        return jsonify(home.penpal("letter", choice, name_in_path(pal), letter))

    @app.post("/api/unsorted/<item>/assign")
    @private
    def assign(item):
        [pal] = given("pal")
        return jsonify(home.penpal("unsorted", "assign", name_in_path(item), name_in_path(pal)))

    # For visitors of the public diaries, who are nobody here: no session, and no word about what went wrong.
    @app.route("/open-mail/<slug>", methods=["POST", "OPTIONS"])
    def open_mail(slug):
        try:
            diary = postbox.origin()
        except SpritesError as error:
            print(f"postbox: {error}", flush=True)
            return jsonify(error=ASLEEP), 503
        if not diary or request.headers.get("Origin") != diary:
            abort(403)
        if request.method == "OPTIONS":
            response = Response(status=204)
            response.headers["Access-Control-Allow-Methods"] = "POST"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
            response.headers["Access-Control-Max-Age"] = "86400"
        else:
            # Fly's proxy sets this header itself, whatever the visitor sent.
            address = request.headers.get("Fly-Client-IP") or request.remote_addr or ""
            status, answer = postbox.take(name_in_path(slug), request.get_json(silent=True), address)
            response = jsonify(answer)
            response.status_code = status
        response.headers["Access-Control-Allow-Origin"] = diary
        response.headers["Vary"] = "Origin"
        return response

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
