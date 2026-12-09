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


# Columns added after their table was first created: (table, column, SQL type and default).
NEW_COLUMNS = [
    ("work_item", "status", "VARCHAR(20) DEFAULT 'Not started'"),
    ("baseline", "initial_costs", "FLOAT"),
    ("baseline", "expected_benefits", "FLOAT"),
    ("baseline", "benefit_months", "INTEGER"),
    ("baseline", "discount_rate", "FLOAT"),
    ("baseline", "rates_json", "TEXT"),
]


def _add_missing_columns():
    """Tiny upgrade step for databases created before a column existed."""
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    for table, column, sql_type in NEW_COLUMNS:
        if column not in {c["name"] for c in inspector.get_columns(table)}:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
