import os

from dotenv import load_dotenv
from flask import Flask
from flask_wtf.csrf import CSRFProtect

from .models import db


DEV_SECRET = "dev-only-secret"


def database_url():
    """PostgreSQL in production (DATABASE_URL, which Render sets), SQLite file on your computer."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///caicem.db"
    # Render and Heroku write postgres://...; SQLAlchemy wants the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        # Signs the login cookie. Set your own long random value in .env before going live.
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY", DEV_SECRET),
        SQLALCHEMY_DATABASE_URI=database_url(),
        # Check a database connection still works before using it (hosted databases drop idle ones).
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        GOOGLE_CLIENT_ID=os.environ.get("GOOGLE_CLIENT_ID"),
        GOOGLE_CLIENT_SECRET=os.environ.get("GOOGLE_CLIENT_SECRET"),
        # The site's public address, used in links inside emails, e.g. https://caicem.com
        SITE_URL=os.environ.get("SITE_URL", "").rstrip("/"),
        # Sending email (password resets). Without MAIL_SERVER, emails are printed in the terminal.
        MAIL_SERVER=os.environ.get("MAIL_SERVER"),
        MAIL_PORT=int(os.environ.get("MAIL_PORT") or 587),
        MAIL_USE_SSL=os.environ.get("MAIL_USE_SSL") == "1",
        MAIL_USERNAME=os.environ.get("MAIL_USERNAME"),
        MAIL_PASSWORD=os.environ.get("MAIL_PASSWORD"),
        # Payments with Stripe (README.md, "Payments with Stripe"). Without them, Upgrade explains
        # that payments aren't set up yet.
        STRIPE_SECRET_KEY=os.environ.get("STRIPE_SECRET_KEY"),
        STRIPE_WEBHOOK_SECRET=os.environ.get("STRIPE_WEBHOOK_SECRET"),
        STRIPE_PRICE_PRO=os.environ.get("STRIPE_PRICE_PRO"),
        STRIPE_PRICE_PREMIUM=os.environ.get("STRIPE_PRICE_PREMIUM"),
        # Accounts that get Premium without paying (you and your team), comma separated.
        FREE_PREMIUM_EMAILS=os.environ.get("FREE_PREMIUM_EMAILS", ""),
        # Accounts that can open the owner pages (Claude costs), comma separated.
        ADMIN_EMAILS=os.environ.get("ADMIN_EMAILS", ""),
        MAIL_FROM=os.environ.get("MAIL_FROM") or os.environ.get("MAIL_USERNAME"),
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_HTTPONLY=True,
        # Set CAICEM_HTTPS=1 once the site runs on https, so cookies are only sent securely.
        SESSION_COOKIE_SECURE=os.environ.get("CAICEM_HTTPS") == "1",
        REMEMBER_COOKIE_SECURE=os.environ.get("CAICEM_HTTPS") == "1",
        WTF_CSRF_TIME_LIMIT=None,  # forms stay valid as long as you're logged in
    )
    if test_config:
        app.config.update(test_config)
    if app.config["SESSION_COOKIE_SECURE"] and app.config["SECRET_KEY"] == DEV_SECRET:
        # On the live site (CAICEM_HTTPS=1) a guessable key would let anyone forge a login cookie.
        raise RuntimeError("Set FLASK_SECRET_KEY to a long random value before running the live site.")
    if os.environ.get("TRUST_PROXY") == "1":
        # The host (Render) sits in front of the app. Trust its one proxy for the visitor's real
        # address and for https, so the wrong-password limit and secure links work.
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    _redirect_www(app)
    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)
    CSRFProtect(app)  # every form and save must come from our own pages

    from .auth import init_auth
    from .admin import init_admin
    from .projects import init_projects
    from .billing import init_billing
    from .i18n import init_i18n
    from .routes import bp
    init_i18n(app)
    init_auth(app)
    init_billing(app)
    init_admin(app)
    init_projects(app)
    app.register_blueprint(bp)

    with app.app_context():
        _set_up_database()
    return app


def _redirect_www(app):
    """Send visitors of www.<site> to the address in SITE_URL (e.g. www.caicempm.com to
    caicempm.com), so there is one address for Google sign-in, login cookies and search engines."""
    from urllib.parse import urlsplit
    from flask import redirect, request

    site = urlsplit(app.config.get("SITE_URL") or "")
    if not site.hostname or site.hostname.startswith("www."):
        return

    @app.before_request
    def _to_main_address():
        if request.host.split(":")[0].lower() == "www." + site.hostname:
            return redirect(app.config["SITE_URL"] + request.full_path.rstrip("?"), code=301)


def _set_up_database():
    """Create missing tables and columns. The live site starts several copies of the app at once
    (gunicorn workers), so on PostgreSQL they take turns with a lock instead of all creating the
    same tables together."""
    from sqlalchemy import text

    if db.engine.dialect.name != "postgresql":
        db.create_all()
        _add_missing_columns()
        return
    with db.engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(424242)"))  # any fixed number: "Caicem set-up"
        try:
            db.create_all()
            _add_missing_columns()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(424242)"))
            conn.commit()


# Columns added after their table was first created: (table, column, SQL type and default).
NEW_COLUMNS = [
    ("work_item", "status", "VARCHAR(20) DEFAULT 'Not started'"),
    ("baseline", "initial_costs", "FLOAT"),
    ("baseline", "expected_benefits", "FLOAT"),
    ("baseline", "benefit_months", "INTEGER"),
    ("baseline", "discount_rate", "FLOAT"),
    ("baseline", "rates_json", "TEXT"),
    ("user", "reset_sent_at", "DATETIME"),
    ("user", "session_token", "VARCHAR(32)"),
    ("user", "plan", "VARCHAR(20) NOT NULL DEFAULT 'free'"),
    ("user", "plan_status", "VARCHAR(30)"),
    ("user", "plan_renews_at", "DATETIME"),
    ("user", "plan_cancels", "BOOLEAN DEFAULT 0"),
    ("user", "stripe_customer_id", "VARCHAR(64)"),
    ("user", "stripe_subscription_id", "VARCHAR(64)"),
    ("user", "locale", "VARCHAR(5)"),
    ("user", "current_project_id", "INTEGER"),
] + [(table, column, sql_type) for table in
     ("work_item", "baseline", "finance_settings", "cost_line", "owner_rate", "expense",
      "stakeholder", "register_item")
     for column, sql_type in (("user_id", "INTEGER REFERENCES user(id)"),
                              ("project_id", "INTEGER REFERENCES project(id)"))]


def _add_missing_columns():
    """Tiny upgrade step for databases created before a column existed."""
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    for table, column, sql_type in NEW_COLUMNS:
        if column not in {c["name"] for c in inspector.get_columns(table)}:
            with db.engine.begin() as conn:
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {column} {sql_type}'))
    if db.engine.dialect.name == "sqlite":  # PostgreSQL databases start with the new layout
        _rebuild_owner_rate(inspect(db.engine), text)
    with db.engine.begin() as conn:  # added columns don't get the index a new table would have
        for table, column, _sql in NEW_COLUMNS:
            if column == "project_id":
                conn.execute(text(f'CREATE INDEX IF NOT EXISTS ix_{table}_project_id ON "{table}" (project_id)'))


def _rebuild_owner_rate(inspector, text):
    """Older databases allowed each owner name only once in the whole app (later, once per
    account). With projects, two projects can both have a "Developer", so the table is rebuilt
    with one rate per owner per project. SQLite can't drop a constraint, hence the copy."""
    with db.engine.connect() as conn:
        sql = conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'owner_rate'")).scalar() or ""
    if "UNIQUE" not in sql.upper() or "UNIQUE (project_id, owner)" in sql:
        return  # already the new layout
    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE owner_rate RENAME TO owner_rate_old"))
        for index in ("ix_owner_rate_user_id", "ix_owner_rate_project_id"):  # they moved with the rename
            conn.execute(text(f"DROP INDEX IF EXISTS {index}"))
    db.metadata.tables["owner_rate"].create(db.engine)
    with db.engine.begin() as conn:
        conn.execute(text("INSERT INTO owner_rate (id, owner, daily_rate, user_id, project_id) "
                          "SELECT id, owner, daily_rate, user_id, project_id FROM owner_rate_old"))
        conn.execute(text("DROP TABLE owner_rate_old"))
