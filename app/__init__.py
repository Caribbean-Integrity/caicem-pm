import os

from dotenv import load_dotenv
from flask import Flask

from .models import db


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY", "dev-only-secret"),
        SQLALCHEMY_DATABASE_URI="sqlite:///caicem.db",
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)

    from .routes import bp
    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        _add_missing_columns()
    return app


def _add_missing_columns():
    """Tiny upgrade step for databases created before a column existed."""
    from sqlalchemy import inspect, text

    columns = {c["name"] for c in inspect(db.engine).get_columns("work_item")}
    if "status" not in columns:
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE work_item ADD COLUMN status VARCHAR(20) DEFAULT 'Not started'"))
