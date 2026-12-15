"""Allow rejected booking status."""
from alembic import op
import sqlalchemy as sa

revision = "d94e2b3f01a6"
down_revision = "c83d1a2e91f5"
branch_labels = None
depends_on = None
NAME = "ck_bookings_valid_status"
OLD = "status IN ('pending', 'confirmed', 'completed', 'cancelled')"
NEW = "status IN ('pending', 'confirmed', 'completed', 'cancelled', 'rejected')"


def replace_check(expr):
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("SET LOCAL lock_timeout = '10s'")
        op.execute("LOCK TABLE bookings IN ACCESS EXCLUSIVE MODE")
        if bind.execute(sa.text(f"SELECT count(*) FROM bookings WHERE ({expr}) IS NOT TRUE")).scalar():
            raise RuntimeError("Existing bookings violate target status constraint")
        op.drop_constraint(NAME, "bookings", type_="check")
        op.create_check_constraint(NAME, "bookings", expr)
    elif bind.dialect.name == "sqlite":
        with op.batch_alter_table("bookings") as batch:
            batch.drop_constraint(NAME, type_="check")
            batch.create_check_constraint(NAME, expr)
    else:
        raise RuntimeError("Unsupported database")


def upgrade():
    replace_check(NEW)


def downgrade():
    replace_check(OLD)
