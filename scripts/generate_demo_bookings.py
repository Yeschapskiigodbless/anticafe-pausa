import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db
from app.models import Booking, Resource, Tariff
from app.security import encrypt_text

TARGET = 5000

def main():
    app = create_app()

    with app.app_context():
        current = db.session.query(Booking).count()
        print("Current bookings:", current)
        print("Target:", TARGET)

        if current > TARGET:
            raise SystemExit("ERROR: count exceeds target. No changes made.")

        if current == TARGET:
            print("Target already reached. No changes made.")
            return

        resources = db.session.query(Resource).order_by(Resource.id).all()
        tariffs = db.session.query(Tariff).order_by(Tariff.id).all()

        active_tariffs = [t for t in tariffs if t.is_active]
        if active_tariffs:
            tariffs = active_tariffs

        if not resources or not tariffs:
            raise SystemExit("ERROR: resources or tariffs are missing.")

        missing = TARGET - current
        rng = random.Random(20261215)
        today = datetime.now(timezone.utc).date()
        rows = []

        for i in range(missing):
            resource = resources[i % len(resources)]
            day_number = 1 + i // len(resources)
            booking_date = today - timedelta(days=day_number)

            hour = 10 + (i % 8)
            minute = (i * 13) % 60

            starts_at = datetime(
                booking_date.year,
                booking_date.month,
                booking_date.day,
                hour,
                minute,
                tzinfo=timezone.utc
            )

            tariff = tariffs[(i + day_number) % len(tariffs)]
            duration = int(tariff.duration_minutes or 120)

            if duration < 30 or duration > 720:
                duration = 120

            ends_at = starts_at + timedelta(minutes=duration)
            created_at = starts_at - timedelta(
                days=rng.randint(1, 30),
                hours=rng.randint(0, 23)
            )

            capacity = max(1, int(resource.capacity_max or 1))
            guests = rng.randint(1, min(capacity, 5))

            guest_name = f"Учебный гость {i + 1:05d}"
            note = (
                "Синтетическая запись для учебной аналитики"
                if i % 5 == 0 else None
            )

            rows.append(Booking(
                user_id=None,
                resource_id=resource.id,
                resource_name_snapshot=resource.name,
                starts_at=starts_at,
                ends_at=ends_at,
                guest_name_encrypted=encrypt_text(guest_name),
                guests_count=guests,
                note_encrypted=encrypt_text(note),
                tariff_code=tariff.code,
                tariff_name_snapshot=tariff.name,
                tariff_price_snapshot=tariff.price_rub,
                tariff_duration_snapshot=tariff.duration_minutes,
                status="cancelled" if i % 10 == 0 else "completed",
                created_at=created_at
            ))

        print("Prepared synthetic records:", len(rows))
        print("Inserting...")

        try:
            db.session.add_all(rows)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        total = db.session.query(Booking).count()
        print("Added:", len(rows))
        print("Final bookings count:", total)

        if total != TARGET:
            raise SystemExit("ERROR: final count differs from target.")

        print("SUCCESS: exactly 5000 bookings.")

if __name__ == "__main__":
    main()
