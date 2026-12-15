import base64
from pathlib import Path
from datetime import datetime, timedelta, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import BigInteger
from sqlalchemy.ext.compiler import compiles

@compiles(BigInteger, "sqlite")
def compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


@pytest.fixture
def app(tmp_path):
    from app import create_app
    from app.extensions import db

    database_file = tmp_path / "anticafe_test.sqlite"

    application = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "WTF_CSRF_CHECK_DEFAULT": False,
        "SECRET_KEY": "isolated-test-secret",
        "DATA_ENCRYPTION_KEY": base64.urlsafe_b64encode(
            b"T" * 32
        ).decode(),
        "SQLALCHEMY_DATABASE_URI": (
            f"sqlite:///{database_file.as_posix()}"
        ),
        "SESSION_COOKIE_SECURE": False,
    })

    with application.app_context():
        if db.engine.dialect.name != "sqlite":
            raise RuntimeError(
                "ОПАСНО: тестовая база не является SQLite. Остановка."
            )

        actual_database = Path(db.engine.url.database).resolve()

        if actual_database != database_file.resolve():
            raise RuntimeError(
                "ОПАСНО: путь тестовой базы не совпадает. Остановка."
            )

        print(f"ИЗОЛИРОВАННАЯ БАЗА: {actual_database}")
        db.create_all()

    yield application

    with application.app_context():
        if db.engine.dialect.name != "sqlite":
            raise RuntimeError(
                "ОПАСНО: запрещено удалять таблицы не из SQLite."
            )

        actual_database = Path(db.engine.url.database).resolve()

        if actual_database != database_file.resolve():
            raise RuntimeError(
                "ОПАСНО: путь базы изменился. Остановка."
            )

        db.session.remove()
        db.drop_all()
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def data(app):
    from app.extensions import db
    from app.models import User, Resource, Tariff
    from werkzeug.security import generate_password_hash

    with app.app_context():
        admin = User(
            name="Test Admin",
            email="admin-test@example.test",
            password_hash=generate_password_hash("TestPass123!"),
            role="admin",
            is_active=True,
        )
        employee = User(
            name="Test Employee",
            email="employee-test@example.test",
            password_hash=generate_password_hash("TestPass123!"),
            role="employee",
            is_active=True,
        )
        customer = User(
            name="Test Customer",
            email="customer-test@example.test",
            password_hash=generate_password_hash("TestPass123!"),
            role="customer",
            is_active=True,
        )

        xbox = Resource(
            code="xbox-test",
            name="Xbox Test",
            kind="console",
            status="available",
            capacity_max=4,
        )
        switch = Resource(
            code="switch-test",
            name="Switch Test",
            kind="console",
            status="maintenance",
            capacity_max=4,
        )

        first = Tariff(
            code="first",
            name="Первый час",
            price_rub=Decimal("250.00"),
            duration_minutes=60,
            is_active=True,
        )
        inactive = Tariff(
            code="five_hours",
            name="Пять часов",
            price_rub=Decimal("900.00"),
            duration_minutes=300,
            is_active=False,
        )

        db.session.add_all([
            admin, employee, customer,
            xbox, switch, first, inactive,
        ])
        db.session.commit()

        return {
            "admin": admin.id,
            "employee": employee.id,
            "customer": customer.id,
            "xbox": xbox.id,
            "switch": switch.id,
            "first": first.id,
            "inactive": inactive.id,
        }


def login_as(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


def future_date():
    return (
        datetime.now(ZoneInfo("Europe/Moscow")).date()
        + timedelta(days=3)
    ).isoformat()


def booking_payload(**overrides):
    payload = {
        "resource": "Xbox Test",
        "tariff": "first",
        "booking_date": future_date(),
        "start_time": "12:00",
        "end_time": "13:00",
        "guest_name": "Test Guest",
        "guests_count": "1",
        "note": "Автоматический тест",
    }
    payload.update(overrides)
    return payload
