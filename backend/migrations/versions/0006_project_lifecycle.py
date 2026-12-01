"""project suspend / resume

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain ADD COLUMN (no table rebuild): existing projects and services keep all their data,
    # and every existing project starts out "active".
    op.add_column('projects', sa.Column('lifecycle_status', sa.String(length=20), server_default='active',
                                        nullable=False))
    op.add_column('projects', sa.Column('suspended_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('projects', sa.Column('lifecycle_operation_id', sa.String(length=32), nullable=True))
    op.add_column('services', sa.Column('status_before_suspend', sa.String(length=20), nullable=True))

    op.create_table(
        'project_operations',
        sa.Column('project_id', sa.String(length=32), nullable=False),
        sa.Column('organization_id', sa.String(length=32), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('actor_id', sa.String(length=32), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_project_operations_project_id', 'project_operations', ['project_id'])
    op.create_index('ix_project_operations_organization_id', 'project_operations', ['organization_id'])
    op.create_index('ix_project_operations_status', 'project_operations', ['status'])

    op.create_table(
        'project_operation_items',
        sa.Column('operation_id', sa.String(length=32), nullable=False),
        sa.Column('service_id', sa.String(length=32), nullable=False),
        sa.Column('prior_status', sa.String(length=20), nullable=False),
        sa.Column('action', sa.String(length=8), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('detail', sa.Text(), nullable=True),
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['operation_id'], ['project_operations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['service_id'], ['services.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_project_operation_items_operation_id', 'project_operation_items', ['operation_id'])
    op.create_index('ix_project_operation_items_service_id', 'project_operation_items', ['service_id'])


def downgrade() -> None:
    op.drop_table('project_operation_items')
    op.drop_table('project_operations')
    with op.batch_alter_table('services') as batch:
        batch.drop_column('status_before_suspend')
    with op.batch_alter_table('projects') as batch:
        batch.drop_column('lifecycle_operation_id')
        batch.drop_column('suspended_at')
        batch.drop_column('lifecycle_status')
