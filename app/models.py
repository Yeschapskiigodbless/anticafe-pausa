from datetime import datetime, timezone

from app.extensions import db


class Resource(db.Model):
    __tablename__ = "resources"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(120), unique=True, nullable=False)
    kind = db.Column(db.String(40), nullable=False)
    description = db.Column(db.String(500), nullable=False, default="")
    capacity_label = db.Column(db.String(40), nullable=False, default="До 4 игроков")
    capacity_max = db.Column(db.Integer, nullable=False, default=4)
    status = db.Column(db.String(24), nullable=False, default="available")
    tag = db.Column(db.String(60), nullable=False, default="")
    symbol = db.Column(db.String(12), nullable=False, default="🎮")

    bookings = db.relationship("Booking", back_populates="resource", lazy="select")


class Tariff(db.Model):
    __tablename__ = "tariffs"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    price_rub = db.Column(db.Numeric(10, 2), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class Booking(db.Model):
    __tablename__ = "bookings"
    __table_args__ = (
        db.CheckConstraint('ends_at > starts_at', name='ck_bookings_valid_interval'),
        db.CheckConstraint('guests_count > 0', name='ck_bookings_positive_guests'),
        db.CheckConstraint('tariff_price_snapshot >= 0', name='ck_bookings_nonnegative_price'),
        db.CheckConstraint("status IN ('pending', 'confirmed', 'completed', 'cancelled', 'rejected')", name='ck_bookings_valid_status'),
        db.Index("ix_bookings_resource_interval_status", "resource_id", "starts_at", "ends_at", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    resource_id = db.Column(db.Integer, db.ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False)
    resource_name_snapshot = db.Column(db.String(120), nullable=False)
    starts_at = db.Column(db.DateTime(timezone=True), nullable=False)
    ends_at = db.Column(db.DateTime(timezone=True), nullable=False)
    guest_name_encrypted = db.Column(db.LargeBinary, nullable=False)
    guests_count = db.Column(db.Integer, nullable=False)
    note_encrypted = db.Column(db.LargeBinary, nullable=True)
    tariff_code = db.Column(db.String(30), nullable=False)
    tariff_name_snapshot = db.Column(db.String(120), nullable=False)
    tariff_price_snapshot = db.Column(db.Numeric(10, 2), nullable=False)
    tariff_duration_snapshot = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(24), nullable=False, default="pending")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    resource = db.relationship("Resource", back_populates="bookings")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.BigInteger().with_variant(db.Integer(), "sqlite"), primary_key=True)
    actor_type = db.Column(db.String(24), nullable=False)
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    phone_encrypted = db.Column(db.LargeBinary, nullable=True)
    role = db.Column(db.String(20), nullable=False, default="customer")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )



class AuthRateLimit(db.Model):
    __tablename__ = 'auth_rate_limits'
    key = db.Column(db.String(64), primary_key=True)
    bucket = db.Column(db.BigInteger, nullable=False, index=True)
    attempts = db.Column(db.Integer, nullable=False)
