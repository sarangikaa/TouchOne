import os

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"


def create_app(config_object="config.Config"):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)

    from app.auth.routes import auth_bp
    from app.staff.routes import staff_bp
    from app.manager.routes import manager_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(manager_bp)

    from app import models  # noqa: F401  (register models with SQLAlchemy)

    @login_manager.user_loader
    def load_user(user_id):
        # Only staff and managers can log in. Members are loyalty customers
        # with no login, so any old "member:<id>" session is ignored.
        from app.models import User

        try:
            kind, raw_id = user_id.split(":")
        except ValueError:
            return None
        if kind == "user":
            return User.query.get(int(raw_id))
        return None

    @app.context_processor
    def inject_globals():
        from datetime import datetime
        return {"current_year": datetime.utcnow().year}

    with app.app_context():
        db.create_all()
        _add_missing_columns()
        from app.seed import seed_if_empty
        seed_if_empty()
        from app.new_breakfast import add_new_breakfast
        add_new_breakfast()
        from app.food_extras import add_food_extras
        add_food_extras()
        from app.menu_additions import add_menu_additions
        add_menu_additions()

    return app


_NEW_COLUMNS = {
    "members": {
        "phone": "VARCHAR(30)",
        "points": "INTEGER NOT NULL DEFAULT 0",
        "credit_enabled": "BOOLEAN NOT NULL DEFAULT FALSE",
        "credit_limit": "NUMERIC(8, 2) NOT NULL DEFAULT 0",
    },
    "users": {
        "last_read_message_id": "INTEGER NOT NULL DEFAULT 0",
    },
    "menu_items": {
        "description": "TEXT",
        "section": "VARCHAR(60)",
        "dietary": "VARCHAR(120)",
        "allergens": "VARCHAR(255)",
        "modifiers": "TEXT",
        "extra_price": "NUMERIC(6, 2)",
        "price_pending": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "orders": {
        "points_earned": "INTEGER NOT NULL DEFAULT 0",
        "points_redeemed": "INTEGER NOT NULL DEFAULT 0",
        "discount": "NUMERIC(8, 2) NOT NULL DEFAULT 0",
        "discount_label": "VARCHAR(30)",
    },
}


def _add_missing_columns():
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    with db.engine.begin() as conn:
        for table, columns in _NEW_COLUMNS.items():
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
