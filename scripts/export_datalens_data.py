import csv
from collections import Counter
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import Booking

PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT.parent / "anticafe_datalens_bookings.csv"

WEEKDAYS = [
    "Понедельник", "Вторник", "Среда", "Четверг",
    "Пятница", "Суббота", "Воскресенье"
]

FIELDS = [
    "booking_id", "booking_date", "booking_month", "weekday",
    "resource", "tariff", "price_rub", "duration_minutes",
    "guests_count", "status", "revenue_rub"
]

def main():
    app = create_app()

    with app.app_context():
        bookings = db.session.query(Booking).order_by(Booking.id).all()

        if len(bookings) != 5000:
            raise RuntimeError(
                f"Ожидалось 5000 записей, найдено {len(bookings)}"
            )

        rows = []
        statuses = Counter()

        for b in bookings:
            day = b.starts_at.date()
            duration = b.tariff_duration_snapshot

            if duration is None:
                duration = int(
                    (b.ends_at - b.starts_at).total_seconds() // 60
                )

            price = b.tariff_price_snapshot
            revenue = price if b.status == "completed" else 0

            rows.append({
                "booking_id": b.id,
                "booking_date": day.isoformat(),
                "booking_month": day.strftime("%Y-%m"),
                "weekday": WEEKDAYS[day.weekday()],
                "resource": b.resource_name_snapshot,
                "tariff": b.tariff_name_snapshot,
                "price_rub": str(price),
                "duration_minutes": duration,
                "guests_count": b.guests_count,
                "status": b.status,
                "revenue_rub": str(revenue),
            })
            statuses[b.status] += 1

        with OUTPUT.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)

        print("CSV CREATED:", OUTPUT)
        print("ROWS:", len(rows))
        print("STATUSES:", dict(statuses))
        print("SIZE:", OUTPUT.stat().st_size, "bytes")
        print("PERSONAL DATA: NOT EXPORTED")

if __name__ == "__main__":
    main()
