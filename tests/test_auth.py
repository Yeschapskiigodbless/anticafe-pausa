import re

from app.passwords import check_password_hash

from app.extensions import db
from app.models import User, AuditLog


def test_registration_creates_customer_with_encrypted_phone(
    app, client, data
):
    response = client.post("/register", data={
        "name": "Новый тест",
        "email": "new-test@example.test",
        "phone": "+79990000000",
        "password": "NewPassword123!",
    })

    assert response.status_code == 302

    from app.security import decrypt_text

    with app.app_context():
        user = db.session.query(User).filter_by(
            email="new-test@example.test"
        ).one()

        assert user.role == "customer"
        assert user.is_active is True
        assert user.phone_encrypted is not None
        assert user.phone_encrypted != b"+79990000000"
        assert decrypt_text(user.phone_encrypted) == "+79990000000"
        assert user.password_hash.startswith("$argon2id$")
        assert check_password_hash(
            user.password_hash, "NewPassword123!"
        )


def test_duplicate_registration_is_rejected(client, data, app):
    response = client.post("/register", data={
        "name": "Duplicate",
        "email": "customer-test@example.test",
        "phone": "",
        "password": "AnotherPassword123!",
    })

    assert response.status_code == 409

    with app.app_context():
        count = db.session.query(User).filter_by(
            email="customer-test@example.test"
        ).count()
        assert count == 1


def test_login_success_and_wrong_password(client, data):
    response = client.post("/login", data={
        "email": "customer-test@example.test",
        "password": "wrong-password",
    })
    assert response.status_code == 401

    response = client.post("/login", data={
        "email": "customer-test@example.test",
        "password": "TestPass123!",
    })
    assert response.status_code == 302

    with client.session_transaction() as session:
        assert session["user_id"] == data["customer"]
        assert session["user_role"] == "customer"


def test_inactive_user_cannot_login(app, client, data):
    with app.app_context():
        user = db.session.get(User, data["customer"])
        user.is_active = False
        db.session.commit()

    response = client.post("/login", data={
        "email": "customer-test@example.test",
        "password": "TestPass123!",
    })

    assert response.status_code == 401


def test_forgot_password_generates_local_reset_link(
    client, data, monkeypatch, capsys
):
    monkeypatch.setenv("PASSWORD_RESET_MODE", "console")

    response = client.post("/forgot-password", data={
        "email": "customer-test@example.test",
    })

    assert response.status_code == 302
    assert "/login" in response.location

    output = capsys.readouterr().out
    match = re.search(
        r"/reset-password/([A-Za-z0-9_.-]+)",
        output
    )

    assert match is not None
    assert len(match.group(1)) > 20


def test_unknown_email_gets_generic_reset_response(
    client, monkeypatch
):
    monkeypatch.setenv("PASSWORD_RESET_MODE", "console")

    response = client.post("/forgot-password", data={
        "email": "does-not-exist@example.test",
    })

    assert response.status_code == 302
    assert "/login" in response.location


def test_password_reset_changes_password_and_invalidates_old_token(
    app, client, data
):
    from app.routes import _password_reset_serializer, _reset_fingerprint

    with app.app_context():
        user = db.session.get(User, data["customer"])

        token = _password_reset_serializer().dumps({
            "user_id": user.id,
            "fingerprint": _reset_fingerprint(user),
        })

    response = client.post(
        f"/reset-password/{token}",
        data={
            "password": "UpdatedPassword123!",
            "password_confirm": "UpdatedPassword123!",
        },
    )

    assert response.status_code == 302
    assert "/login" in response.location

    with app.app_context():
        user = db.session.get(User, data["customer"])

        assert user.password_hash.startswith("$argon2id$")
        assert check_password_hash(
            user.password_hash, "UpdatedPassword123!"
        )

        event = db.session.query(AuditLog).filter_by(
            action="PASSWORD_RESET",
            entity_id=user.id,
        ).one()

        assert event.details["method"] == "email"

    # Старый токен должен перестать действовать после смены пароля.
    response = client.get(f"/reset-password/{token}")

    assert response.status_code == 302
    assert "/forgot-password" in response.location

def test_forgot_password_uses_smtp_mode(client, data, monkeypatch):
    from app import routes

    monkeypatch.setenv("PASSWORD_RESET_MODE", "smtp")

    sent = []

    def fake_send(user, reset_url):
        sent.append((user.email, reset_url))

    monkeypatch.setattr(routes, "_send_password_reset_email", fake_send)

    response = client.post("/forgot-password", data={
        "email": "customer-test@example.test",
    })

    assert response.status_code == 302
    assert len(sent) == 1
    assert sent[0][0] == "customer-test@example.test"
    assert "/reset-password/" in sent[0][1]
