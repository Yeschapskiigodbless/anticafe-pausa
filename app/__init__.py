import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_wtf.csrf import CSRFProtect

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

csrf = CSRFProtect()


def create_app(config_overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY", "development-only-change-me"),
        DEBUG=os.getenv("FLASK_DEBUG", "false").lower() == "true",
        SQLALCHEMY_DATABASE_URI=os.getenv(
            "DATABASE_URL", "sqlite:///anticafe_dev.db"
        ),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        DATA_ENCRYPTION_KEY=os.getenv("DATA_ENCRYPTION_KEY", ""),
        APP_TIMEZONE=os.getenv("APP_TIMEZONE", "Europe/Moscow"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
        WTF_CSRF_TIME_LIMIT=3600,
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
    )

    # Test overrides must be applied BEFORE SQLAlchemy initialization.
    if config_overrides:
        app.config.update(config_overrides)

    from app.extensions import db, migrate

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # Import models so SQLAlchemy and Flask-Migrate can discover metadata.
    from app import models  # noqa: F401
    from app.routes import bp

    app.register_blueprint(bp)
    return app
