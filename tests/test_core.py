from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from app.extensions import db
from app.models import Booking, AuditLog, Resource, Tariff

from conftest import login_as, booking_payload, future_date


def test_public_pages(client, data):
    for path in (
        "/", "/catalog", "/tariffs",
        "/login", "/register", "/booking",
    ):
        response = client.get(path)
        assert response.status_code == 200, path


def test_booking_form_filters_unavailable_resources_and_tariffs(
    client, data
):
    response = client.get("/booking")
    html = response.get_data(as_text=True)

    assert "Xbox Test" in html
    assert "Switch Test" not in html
    assert "Первый час" in html
    assert "Пять часов" not in html


def test_booking_creates_pending_record_and_audit(
    app, client, data
):
    response = client.post(
        "/booking",
        data=booking_payload(),
        follow_redirects=True,
    )

    assert response.status_code == 200

    with app.app_context():
        booking = db.session.query(Booking).one()
        assert booking.status == "pending"
        assert booking.resource_name_snapshot == "Xbox Test"

        event = db.session.query(AuditLog).filter_by(
            action="BOOKING_CREATED"
        ).one()
        assert event.entity_id == booking.id


def test_overlapping_booking_is_rejected(app, client, data):
    chosen_date = future_date()
    local_zone = ZoneInfo("Europe/Moscow")

    start = datetime.combine(
        datetime.fromisoformat(chosen_date).date(),
        time(12, 0),
        tzinfo=local_zone,
    ).astimezone(timezone.utc)

    end = datetime.combine(
        datetime.fromisoformat(chosen_date).date(),
        time(13, 0),
        tzinfo=local_zone,
    ).astimezone(timezone.utc)

    with app.app_context():
        resource = db.session.get(Resource, data["xbox"])
        tariff = db.session.get(Tariff, data["first"])

        existing = Booking(
            resource_id=resource.id,
            resource_name_snapshot=resource.name,
            starts_at=start,
            ends_at=end,
            guest_name_encrypted=b"test",
            guests_count=1,
            tariff_code=tariff.code,
            tariff_name_snapshot=tariff.name,
            tariff_price_snapshot=tariff.price_rub,
            tariff_duration_snapshot=60,
            status="pending",
        )
        db.session.add(existing)
        db.session.commit()

    response = client.post(
        "/booking",
        data=booking_payload(booking_date=chosen_date),
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        assert db.session.query(Booking).count() == 1


def test_maintenance_resource_cannot_be_booked(app, client, data):
    response = client.get("/booking")
    assert "Switch Test" not in response.get_data(as_text=True)

    response = client.post(
        "/booking",
        data=booking_payload(resource="Switch Test"),
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        assert db.session.query(Booking).count() == 0


def test_inactive_tariff_cannot_be_used(app, client, data):
    response = client.post(
        "/booking",
        data=booking_payload(
            tariff="five_hours",
            end_time="17:00",
        ),
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        assert db.session.query(Booking).count() == 0


def test_employee_access_and_admin_restrictions(client, data):
    login_as(client, data["employee"])

    assert client.get("/staff").status_code == 200
    assert client.get("/staff/history").status_code == 200

    assert client.get("/staff/users").status_code == 302
    assert client.get("/staff/tariffs").status_code == 302
    assert client.get("/staff/audit").status_code == 302


def test_admin_can_open_administration_pages(client, data):
    login_as(client, data["admin"])

    for path in (
        "/staff",
        "/staff/history",
        "/staff/users",
        "/staff/tariffs",
        "/staff/audit",
    ):
        assert client.get(path).status_code == 200, path


def test_customer_cannot_access_staff_pages(client, data):
    login_as(client, data["customer"])

    for path in (
        "/staff",
        "/staff/history",
        "/staff/users",
        "/staff/tariffs",
        "/staff/audit",
    ):
        assert client.get(path).status_code != 200, path


def test_employee_can_confirm_booking_and_audit_is_written(
    app, client, data
):
    with app.app_context():
        resource = db.session.get(Resource, data["xbox"])
        tariff = db.session.get(Tariff, data["first"])

        booking = Booking(
            resource_id=resource.id,
            resource_name_snapshot=resource.name,
            starts_at=datetime(2030, 1, 1, 9, tzinfo=timezone.utc),
            ends_at=datetime(2030, 1, 1, 10, tzinfo=timezone.utc),
            guest_name_encrypted=b"test",
            guests_count=1,
            tariff_code=tariff.code,
            tariff_name_snapshot=tariff.name,
            tariff_price_snapshot=tariff.price_rub,
            tariff_duration_snapshot=60,
            status="pending",
        )
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id

    login_as(client, data["employee"])

    response = client.post(
        f"/staff/bookings/{booking_id}/confirm"
    )
    assert response.status_code == 302

    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == "confirmed"

        event = db.session.query(AuditLog).filter_by(
            action="BOOKING_CONFIRMED",
            entity_id=booking_id,
        ).one()
        assert event.details["to"] == "confirmed"


def test_employee_can_reject_booking_and_audit_is_written(
    app, client, data
):
    with app.app_context():
        resource = db.session.get(Resource, data["xbox"])
        tariff = db.session.get(Tariff, data["first"])

        booking = Booking(
            resource_id=resource.id,
            resource_name_snapshot=resource.name,
            starts_at=datetime(2030, 1, 1, 9, tzinfo=timezone.utc),
            ends_at=datetime(2030, 1, 1, 10, tzinfo=timezone.utc),
            guest_name_encrypted=b"test",
            guests_count=1,
            tariff_code=tariff.code,
            tariff_name_snapshot=tariff.name,
            tariff_price_snapshot=tariff.price_rub,
            tariff_duration_snapshot=60,
            status="pending",
        )
        db.session.add(booking)
        db.session.commit()
        booking_id = booking.id

    login_as(client, data["employee"])

    response = client.post(
        f"/staff/bookings/{booking_id}/reject"
    )
    assert response.status_code == 302

    with app.app_context():
        booking = db.session.get(Booking, booking_id)
        assert booking.status == "rejected"

        event = db.session.query(AuditLog).filter_by(
            action="BOOKING_REJECTED",
            entity_id=booking_id,
        ).one()
        assert event.details["to"] == "rejected"
