"""Rover AI Assistant conversations and messages

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-09 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # New tables only: nothing existing changes.
    op.create_table(
        'assistant_conversations',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('user_id', sa.String(length=32), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('organization_id', sa.String(length=32), sa.ForeignKey('organizations.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_assistant_conversations_user_updated', 'assistant_conversations', ['user_id', 'updated_at'])
    op.create_table(
        'assistant_messages',
        sa.Column('id', sa.String(length=32), primary_key=True),
        sa.Column('conversation_id', sa.String(length=32),
                  sa.ForeignKey('assistant_conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.String(length=16), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('meta', sa.JSON(), nullable=False),
        sa.Column('tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_assistant_messages_conversation_created', 'assistant_messages',
                    ['conversation_id', 'created_at'])


def downgrade() -> None:
    op.drop_index('ix_assistant_messages_conversation_created', table_name='assistant_messages')
    op.drop_table('assistant_messages')
    op.drop_index('ix_assistant_conversations_user_updated', table_name='assistant_conversations')
    op.drop_table('assistant_conversations')
