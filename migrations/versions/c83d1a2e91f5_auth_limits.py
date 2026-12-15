"""Persistent authentication rate limits."""
from alembic import op
import sqlalchemy as sa

revision = 'c83d1a2e91f5'
down_revision = 'b71c0a2e91f4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('auth_rate_limits',
        sa.Column('key', sa.String(64), primary_key=True),
        sa.Column('bucket', sa.BigInteger(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False))
    op.create_index('ix_auth_rate_limits_bucket', 'auth_rate_limits', ['bucket'])


def downgrade():
    op.drop_index('ix_auth_rate_limits_bucket', table_name='auth_rate_limits')
    op.drop_table('auth_rate_limits')
