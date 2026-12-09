"""Rover AI Assistant conversations. Owned by one user; nobody else (admins included) can read them via the API."""
from __future__ import annotations

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import IdMixin, TimestampMixin


class AssistantConversation(IdMixin, TimestampMixin, Base):
    __tablename__ = "assistant_conversations"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # The workspace whose services the tools may read. Membership is re-checked on every tool call.
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(120), default="New conversation", nullable=False)


class AssistantMessage(IdMixin, TimestampMixin, Base):
    __tablename__ = "assistant_messages"

    conversation_id: Mapped[str] = mapped_column(ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
                                                 nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Model, token usage, tools used and error code. Never secrets, cookies or variable values.
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


Index("ix_assistant_conversations_user_updated", AssistantConversation.user_id, AssistantConversation.updated_at)
Index("ix_assistant_messages_conversation_created", AssistantMessage.conversation_id, AssistantMessage.created_at)
