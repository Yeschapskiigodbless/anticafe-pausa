import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, request
from flask_wtf.csrf import CSRFProtect

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

csrf = CSRFProtect()


def create_app(config_overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
        DEBUG=os.getenv("FLASK_DEBUG", "false").lower() == "true",
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        DATA_ENCRYPTION_KEY=os.getenv("DATA_ENCRYPTION_KEY", ""),
        APP_TIMEZONE=os.getenv("APP_TIMEZONE", "Europe/Moscow"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
        WTF_CSRF_TIME_LIMIT=3600,
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
        AUTH_RATE_LIMITS={"login": (30, 5), "reset": (10, 3)},
    )

    # Test overrides must be applied BEFORE SQLAlchemy initialization.
    if config_overrides:
        app.config.update(config_overrides)

    if not app.config["SECRET_KEY"] or app.config["SECRET_KEY"] in {"development-only-change-me", "replace-with-a-long-random-secret"}:
        raise RuntimeError("Set a unique FLASK_SECRET_KEY in .env")
    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("Set DATABASE_URL in .env")

    from app.extensions import db, migrate

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # Import models so SQLAlchemy and Flask-Migrate can discover metadata.
    from app import models  # noqa: F401
    from app.routes import bp

    app.register_blueprint(bp)
    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.endpoint in {"main.login", "main.forgot_password", "main.reset_password", "main.account"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
