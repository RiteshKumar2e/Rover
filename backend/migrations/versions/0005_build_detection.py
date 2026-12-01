"""build configuration detection

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01 09:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'repo_inspections',
        sa.Column('repo_full_name', sa.String(length=255), nullable=False),
        sa.Column('commit_sha', sa.String(length=40), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_repo_inspections')),
        sa.UniqueConstraint('repo_full_name', 'commit_sha', name='uq_repo_inspection_commit'),
    )
    # Plain ADD COLUMN (no table rebuild): safe on SQLite, libSQL/Turso and Postgres.
    op.add_column('service_configurations', sa.Column('overridden_fields', sa.JSON(), server_default='[]', nullable=False))
    op.add_column('service_configurations', sa.Column('detection', sa.JSON(), nullable=True))
    op.add_column('service_configurations', sa.Column('detected_commit_sha', sa.String(length=40), nullable=True))
    op.add_column('service_configurations', sa.Column('detected_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('service_configurations') as batch:
        batch.drop_column('detected_at')
        batch.drop_column('detected_commit_sha')
        batch.drop_column('detection')
        batch.drop_column('overridden_fields')
    op.drop_table('repo_inspections')
