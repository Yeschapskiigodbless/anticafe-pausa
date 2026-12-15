"""Booking integrity constraints."""
from alembic import op
import sqlalchemy as sa

revision = "b71c0a2e91f4"
down_revision = "ee4a30bef0da"
branch_labels = None
depends_on = None

CHECKS = {'ck_bookings_valid_interval': 'ends_at > starts_at', 'ck_bookings_positive_guests': 'guests_count > 0', 'ck_bookings_nonnegative_price': 'tariff_price_snapshot >= 0', 'ck_bookings_valid_status': "status IN ('pending', 'confirmed', 'completed', 'cancelled')"}


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("bookings") as batch:
            for name, expr in CHECKS.items():
                batch.create_check_constraint(name, expr)
        return
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Unsupported database")
    op.execute("SET LOCAL lock_timeout = '10s'")
    op.execute("LOCK TABLE bookings IN ACCESS EXCLUSIVE MODE")
    for name, expr in CHECKS.items():
        if bind.execute(sa.text(f"SELECT count(*) FROM bookings WHERE ({expr}) IS NOT TRUE")).scalar():
            raise RuntimeError(f"Existing rows violate {name}")
    columns = {c['name']: c['type'] for c in sa.inspect(bind).get_columns('bookings')}
    start_tz = columns['starts_at'].timezone
    end_tz = columns['ends_at'].timezone
    if start_tz != end_tz:
        raise RuntimeError("Inconsistent timestamp types")
    range_type = 'tstzrange' if start_tz else 'tsrange'
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    for name, expr in CHECKS.items():
        op.create_check_constraint(name, 'bookings', expr)
    op.execute(f"""ALTER TABLE bookings ADD CONSTRAINT ex_bookings_no_active_overlap
        EXCLUDE USING gist (resource_id WITH =,
        {range_type}(starts_at, ends_at, '[)') WITH &&)
        WHERE (status IN ('pending', 'confirmed'))""")


def downgrade():
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table('bookings') as batch:
            for name in CHECKS:
                batch.drop_constraint(name, type_='check')
        return
    op.execute('ALTER TABLE bookings DROP CONSTRAINT ex_bookings_no_active_overlap')
    for name in CHECKS:
        op.drop_constraint(name, 'bookings', type_='check')
    # Keep shared extension: other database objects may depend on it.
