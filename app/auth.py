"""Accounts: sign up, log in and log out, with email + password or with Google.

Google sign-in needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the .env file
(see README.md, "Google sign-in"). Without them the button explains it isn't set up yet.
"""
import hashlib
from datetime import datetime, timedelta

from authlib.integrations.flask_client import OAuth, OAuthError
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import LoginManager, current_user, login_user, logout_user
from flask_babel import gettext as _, lazy_gettext as _l
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .i18n import current_language
from .mailer import send_email
from .models import LoginFailure, User, claim_unowned_data, db

bp = Blueprint("auth", __name__)
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = _l("Please log in to see that page.")
oauth = OAuth()

MIN_PASSWORD = 8
RESET_MAX_AGE = 60 * 60          # a reset link works for 1 hour
RESET_EMAIL_GAP = timedelta(seconds=60)  # at most one reset email per minute per account

# Wrong-password limit: after this many wrong passwords for one email (or from one internet
# address) within the window, logging in pauses until the window has passed.
LOGIN_MAX_FAILS_PER_EMAIL = 5
LOGIN_MAX_FAILS_PER_IP = 20
LOGIN_WINDOW = timedelta(minutes=15)


@login_manager.user_loader
def load_user(cookie_id):
    """The login cookie holds "<user id>.<session token>". A password reset changes the token,
    so cookies on other devices stop matching and those devices are logged out."""
    user_id, _, token = (cookie_id or "").partition(".")
    if not user_id.isdigit() or not token:
        return None
    user = db.session.get(User, int(user_id))
    if user is None or user.session_token != token:
        return None
    return user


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
            error = _("Please enter a valid email address.")
        elif len(password) < MIN_PASSWORD:
            error = _("Please choose a password of at least %(n)d characters.", n=MIN_PASSWORD)
        elif User.query.filter_by(email=email).first():
            error = _("There's already an account with that email. Log in instead.")
        if error:
            flash(error)
            return render_template("auth/signup.html", form=form), 400
        user = User(email=email, name=name or None, locale=current_language())
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        _start_session(user)
        flash(_("Welcome to Caicem PM, %(name)s!", name=user.display_name))
        return redirect(_safe_next(request.args.get("next")))
    return render_template("auth/signup.html", form=form)


def _client_ip():
    # When the site goes live behind a hosting proxy, turn on Werkzeug's ProxyFix so this is
    # the visitor's real address (see docs/ROADMAP.md, Go live).
    return (request.remote_addr or "unknown")[:64]


def _minutes_until_unlocked(email, ip, now):
    """0 if this email and address may try to log in, otherwise how many minutes to wait."""
    since = now - LOGIN_WINDOW
    recent = LoginFailure.query.filter(LoginFailure.at > since)
    waits = []
    for rows, limit in ((recent.filter_by(email=email), LOGIN_MAX_FAILS_PER_EMAIL),
                        (recent.filter_by(ip=ip), LOGIN_MAX_FAILS_PER_IP)):
        times = sorted(f.at for f in rows.all())
        if len(times) >= limit:
            # Unlocks when enough of the recent failures have aged out of the window.
            unlock = times[len(times) - limit] + LOGIN_WINDOW
            waits.append(max(1, -(-int((unlock - now).total_seconds()) // 60)))
    return max(waits, default=0)


def _record_login_failure(email, ip, now):
    LoginFailure.query.filter(LoginFailure.at < now - timedelta(days=1)).delete()
    db.session.add(LoginFailure(email=email[:254], ip=ip, at=now))
    db.session.commit()


def _clear_login_failures(email):
    LoginFailure.query.filter_by(email=email).delete()
    db.session.commit()


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(_safe_next(request.args.get("next")))
    form = request.form
    if request.method == "POST":
        email = form.get("email", "").strip().lower()
        ip, now = _client_ip(), datetime.now()
        wait = _minutes_until_unlocked(email, ip, now)
        if wait:
            # Checked before the password, so guessing stops even if a guess would be right.
            flash(_("Too many wrong passwords. For your security, wait %(n)d minutes and try again, "
                    "or reset your password with “Forgot password?”.", n=wait))
            return render_template("auth/login.html", form=form), 429
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(form.get("password", "")):
            _clear_login_failures(email)
            _start_session(user, remember=bool(form.get("remember")))
            return redirect(_safe_next(request.args.get("next")))
        _record_login_failure(email, ip, now)
        # Same message whether the email exists or not, so nobody can probe for accounts.
        flash(_("Email or password is incorrect. If you signed up with Google, use “Continue with Google”."))
        return render_template("auth/login.html", form=form), 401
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
def logout():
    logout_user()
    flash(_("You're logged out."))
    return redirect(url_for("main.home"))


# ---- Forgot password ---------------------------------------------------------
def _reset_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="password-reset")


def _password_fingerprint(user):
    """Changes whenever the password changes, so a reset link stops working once it's used."""
    return hashlib.sha256((user.password_hash or "none").encode()).hexdigest()[:16]


def make_reset_token(user):
    return _reset_serializer().dumps({"uid": user.id, "pw": _password_fingerprint(user)})


def _user_from_reset_token(token):
    try:
        data = _reset_serializer().loads(token, max_age=RESET_MAX_AGE)
    except (SignatureExpired, BadSignature):
        return None
    user = db.session.get(User, data.get("uid") or 0) if isinstance(data, dict) else None
    if user is None or data.get("pw") != _password_fingerprint(user):
        return None
    return user


def _site_link(endpoint, **values):
    site = current_app.config.get("SITE_URL")
    if site:
        return site + url_for(endpoint, **values)
    return url_for(endpoint, _external=True, **values)


def _send_reset_email(user):
    link = _site_link("auth.reset_password", token=make_reset_token(user))
    send_email(user.email, _("Reset your Caicem PM password"), _(
        "Hi %(name)s,\n\n"
        "Someone (hopefully you) asked to reset the password for your Caicem PM account.\n"
        "Open this link to choose a new password. It works once, for 1 hour:\n\n"
        "%(link)s\n\n"
        "If you didn't ask for this, you can ignore this email: your password stays the same.\n\n"
        "Caicem PM", name=user.display_name, link=link))


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first() if email else None
        now = datetime.now()
        if user and not (user.reset_sent_at and now - user.reset_sent_at < RESET_EMAIL_GAP):
            user.reset_sent_at = now
            db.session.commit()
            try:
                _send_reset_email(user)
            except Exception:  # noqa: BLE001 - mail server down; logged for you, same reply for them
                current_app.logger.exception("Couldn't send the password reset email")
        # Same reply whether or not there's an account, so nobody can probe for emails.
        return render_template("auth/forgot.html", sent=True, email=email)
    return render_template("auth/forgot.html", sent=False, email=request.args.get("email", ""))


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user = _user_from_reset_token(token)
    if user is None:
        return render_template("auth/reset.html", invalid=True), 400
    if request.method == "POST":
        password = request.form.get("password", "")
        error = None
        if len(password) < MIN_PASSWORD:
            error = _("Please choose a password of at least %(n)d characters.", n=MIN_PASSWORD)
        elif password != request.form.get("confirm", ""):
            error = _("The two passwords don't match.")
        if error:
            flash(error)
            return render_template("auth/reset.html", invalid=False), 400
        user.set_password(password)
        user.new_session_token()  # logs out every other device
        db.session.commit()
        _clear_login_failures(user.email)  # a new password unlocks logging in straight away
        logout_user()
        _start_session(user, remember=False)
        flash(_("Your password is changed and you're logged in. Other devices were logged out."))
        return redirect(url_for("main.plans"))
    return render_template("auth/reset.html", invalid=False)


# ---- Google -----------------------------------------------------------------
def _google_ready():
    return bool(current_app.config.get("GOOGLE_CLIENT_ID") and current_app.config.get("GOOGLE_CLIENT_SECRET"))


@bp.get("/login/google")
def google_login():
    if not _google_ready():
        flash(_("Google sign-in isn't set up yet: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to the .env file."))
        return redirect(url_for("auth.login"))
    session["after_login"] = _safe_next(request.args.get("next"))
    # hl= shows Google's sign-in screen in the same language as the site.
    return oauth.google.authorize_redirect(url_for("auth.google_callback", _external=True),
                                           hl=current_language())


@bp.get("/login/google/callback")
def google_callback():
    if not _google_ready():
        return redirect(url_for("auth.login"))
    try:
        token = oauth.google.authorize_access_token()
    except OAuthError:
        flash(_("Google sign-in was cancelled or didn't complete. Please try again."))
        return redirect(url_for("auth.login"))
    info = token.get("userinfo") or {}
    email = (info.get("email") or "").strip().lower()
    if not info.get("sub") or not email or not info.get("email_verified"):
        flash(_("Google didn't confirm an email address for that account, so we can't sign you in with it."))
        return redirect(url_for("auth.login"))

    user = User.query.filter_by(google_sub=info["sub"]).first()
    if user is None:
        # Same verified email as an existing account: link Google to it.
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(email=email, name=(info.get("name") or "")[:100] or None, locale=current_language())
            db.session.add(user)
        user.google_sub = info["sub"]
        db.session.commit()
    _start_session(user)
    return redirect(session.pop("after_login", None) or url_for("main.plans"))
