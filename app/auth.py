"""Accounts: sign up, log in and log out, with email + password or with Google.

Google sign-in needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the .env file
(see README.md, "Google sign-in"). Without them the button explains it isn't set up yet.
"""
from authlib.integrations.flask_client import OAuth, OAuthError
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import LoginManager, current_user, login_user, logout_user

from .models import User, claim_unowned_data, db

bp = Blueprint("auth", __name__)
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please log in to see that page."
oauth = OAuth()

MIN_PASSWORD = 8


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def init_auth(app):
    login_manager.init_app(app)
    oauth.init_app(app)
    oauth.register(
        "google",
        client_id=app.config.get("GOOGLE_CLIENT_ID"),
        client_secret=app.config.get("GOOGLE_CLIENT_SECRET"),
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )
    app.register_blueprint(bp)


def _safe_next(target):
    """Only follow ?next= to a page on this site, never to another website."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("main.plans")


def _start_session(user, remember=True):
    login_user(user, remember=remember)
    # The first account takes over anything saved before accounts existed.
    if User.query.count() == 1:
        claim_unowned_data(user)
        db.session.commit()


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("main.plans"))
    form = request.form
    if request.method == "POST":
        name = form.get("name", "").strip()[:100]
        email = form.get("email", "").strip().lower()
        password = form.get("password", "")
        error = None
        if "@" not in email or "." not in email.split("@")[-1] or len(email) > 254:
            error = "Please enter a valid email address."
        elif len(password) < MIN_PASSWORD:
            error = f"Please choose a password of at least {MIN_PASSWORD} characters."
        elif User.query.filter_by(email=email).first():
            error = "There's already an account with that email. Log in instead."
        if error:
            flash(error)
            return render_template("auth/signup.html", form=form), 400
        user = User(email=email, name=name or None)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        _start_session(user)
        flash(f"Welcome to Caicem PM, {user.display_name}!")
        return redirect(_safe_next(request.args.get("next")))
    return render_template("auth/signup.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(_safe_next(request.args.get("next")))
    form = request.form
    if request.method == "POST":
        email = form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(form.get("password", "")):
            _start_session(user, remember=bool(form.get("remember")))
            return redirect(_safe_next(request.args.get("next")))
        # Same message whether the email exists or not, so nobody can probe for accounts.
        flash("Email or password is incorrect. If you signed up with Google, use “Continue with Google”.")
        return render_template("auth/login.html", form=form), 401
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
def logout():
    logout_user()
    flash("You're logged out.")
    return redirect(url_for("main.home"))


# ---- Google -----------------------------------------------------------------
def _google_ready():
    return bool(current_app.config.get("GOOGLE_CLIENT_ID") and current_app.config.get("GOOGLE_CLIENT_SECRET"))


@bp.get("/login/google")
def google_login():
    if not _google_ready():
        flash("Google sign-in isn't set up yet: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to the .env file.")
        return redirect(url_for("auth.login"))
    session["after_login"] = _safe_next(request.args.get("next"))
    return oauth.google.authorize_redirect(url_for("auth.google_callback", _external=True))


@bp.get("/login/google/callback")
def google_callback():
    if not _google_ready():
        return redirect(url_for("auth.login"))
    try:
        token = oauth.google.authorize_access_token()
    except OAuthError:
        flash("Google sign-in was cancelled or didn't complete. Please try again.")
        return redirect(url_for("auth.login"))
    info = token.get("userinfo") or {}
    email = (info.get("email") or "").strip().lower()
    if not info.get("sub") or not email or not info.get("email_verified"):
        flash("Google didn't confirm an email address for that account, so we can't sign you in with it.")
        return redirect(url_for("auth.login"))

    user = User.query.filter_by(google_sub=info["sub"]).first()
    if user is None:
        # Same verified email as an existing account: link Google to it.
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(email=email, name=(info.get("name") or "")[:100] or None)
            db.session.add(user)
        user.google_sub = info["sub"]
        db.session.commit()
    _start_session(user)
    return redirect(session.pop("after_login", None) or url_for("main.plans"))
