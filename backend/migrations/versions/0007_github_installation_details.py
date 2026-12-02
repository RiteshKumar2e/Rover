"""github installation details (multi-tenant GitHub connections)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain ADD COLUMN: existing installations, services and deployments keep working unchanged.
    # installation_id is already UNIQUE, so one GitHub installation can only belong to one organization.
    op.add_column('github_installations', sa.Column('account_id', sa.BigInteger(), nullable=True))
    op.add_column('github_installations', sa.Column('repository_selection', sa.String(length=20), nullable=True))
    op.add_column('github_installations', sa.Column('connected_by_id', sa.String(length=32), nullable=True))
    op.create_index('ix_repository_connections_installation_repo', 'repository_connections',
                    ['installation_id', 'repo_full_name'])


def downgrade() -> None:
    op.drop_index('ix_repository_connections_installation_repo', table_name='repository_connections')
    with op.batch_alter_table('github_installations') as batch:
        batch.drop_column('connected_by_id')
        batch.drop_column('repository_selection')
        batch.drop_column('account_id')
