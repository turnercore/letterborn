"""The wizard and panel: a JSON API over the Sprite, and the built pages in control/ui.

Stateless: everything it shows is read from the Sprite.
"""

import hashlib
import hmac
import json
import os
import threading
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, send_from_directory, session

from .home import VERSION, CommandFailed, NotInstalled, from_environment
from .sprites import SpriteDown, SpritesError

PAGES = ("/", "/login", "/welcome", "/home", "/settings")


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
            # Pictures of the pen pals come from their public diary.
            "default-src 'self'; img-src 'self' https://*.sprites.app;"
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
