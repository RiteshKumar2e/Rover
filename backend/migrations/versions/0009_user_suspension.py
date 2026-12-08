"""user suspension (admin portal)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-08 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain nullable ADD COLUMN: every existing account stays active (NULL = not suspended).
    op.add_column('users', sa.Column('suspended_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('suspended_reason', sa.String(length=500), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.drop_column('suspended_reason')
        batch.drop_column('suspended_at')
