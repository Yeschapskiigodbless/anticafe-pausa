from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError


@pytest.mark.parametrize("field,value", [
    ("guests_count", 0), ("tariff_price_snapshot", Decimal("-1")),
    ("status", "invalid"), ("ends_at", datetime(2030, 1, 1, tzinfo=timezone.utc)),
])
def test_booking_check_constraints(app, data, field, value):
    from app.extensions import db
    from app.models import Booking
    start = datetime(2030, 1, 2, tzinfo=timezone.utc)
    with app.app_context():
        values = dict(resource_id=data["xbox"], resource_name_snapshot="Xbox Test",
                      starts_at=start, ends_at=start + timedelta(hours=1),
                      guest_name_encrypted=b"test", guests_count=1,
                      tariff_code="first", tariff_name_snapshot="Test",
                      tariff_price_snapshot=Decimal("250"), status="pending")
        values[field] = value
        db.session.add(Booking(**values))
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()
