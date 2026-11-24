"""The wizard and status page. Stateless: everything it shows is read from the Sprite."""

import hashlib
import hmac
import json
import os
import threading
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from .home import VERSION, CommandFailed, NotInstalled, from_environment
from .sprites import SpritesError


def create_app(home=None):
    password = os.environ.get("ADMIN_PASSWORD", "")
    token = os.environ.get("SPRITES_TOKEN", "")
    app = Flask(__name__)
    app.config.update(
        # Changing either secret signs everyone out.
        SECRET_KEY=hashlib.sha256(f"session\0{password}\0{token}".encode()).digest(),
        SESSION_COOKIE_SECURE=True,
        # Lax keeps other sites from posting our forms with the owner's cookie.
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    app.jinja_env.globals["version"] = VERSION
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
            "default-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    def private(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("owner"):
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapper

    @app.errorhandler(SpritesError)
    @app.errorhandler(CommandFailed)
    def failed(error):
        if getattr(error, "status", None) == 401:
            error = "The Sprites token was refused. Run the install command again with a new one."
        return render_template("error.html", error=error), 502

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method != "POST":
            return render_template("login.html")
        given = request.form.get("password", "")
        # One guess at a time, and a second's wait for each wrong one. Others are turned away
        # at once, so that a flood of guesses cannot keep every thread waiting.
        if not login_lock.acquire(blocking=False):
            return render_template("login.html", error="Too many tries. Wait a moment."), 429
        try:
            if not hmac.compare_digest(given.encode(), password.encode()):
                time.sleep(app.config.get("WRONG_PASSWORD_WAIT", 1))
                return render_template("login.html", error="That is not the password."), 403
        finally:
            login_lock.release()
        session.permanent = True
        session["owner"] = True
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @private
    def index():
        state = home.state()
        if state is None:
            return redirect(url_for("welcome"))
        if not state["version"]:
            return redirect(url_for("their_home"))
        try:
            status = json.dumps(home.penpal("status"), indent=2, ensure_ascii=False)
        except (CommandFailed, NotInstalled) as error:
            status = f"Could not read the status: {error}"
        return render_template("status.html", state=state, status=status)

    @app.get("/welcome")
    @private
    def welcome():
        return render_template("welcome.html")

    @app.get("/home")
    @private
    def their_home():
        return render_template("home.html", state=home.state())

    @app.post("/home")
    @private
    def build_home():
        home.build()
        return redirect(url_for("their_home"))

    @app.post("/run")
    @private
    def run_now():
        try:
            started = home.penpal("run", "--force")
            flash(f"Started: {json.dumps(started, ensure_ascii=False)}")
        except NotInstalled:
            flash("There is no pen pal home yet.")
        return redirect(url_for("index"))

    return app
