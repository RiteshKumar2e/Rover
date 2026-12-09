"""Rover AI Assistant API. Conversations belong to one user; any other user's ID answers 404."""
from __future__ import annotations

import json
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, membership
from app.assistant import chat, groq
from app.core.config import get_settings
from app.core.db import get_db
from app.models import AssistantConversation, AssistantMessage, User
from app.models.base import utcnow
from app.security import ratelimit

router = APIRouter(prefix="/api/assistant", tags=["assistant"])
MAX_MESSAGE_CHARS = 6000
MAX_CONVERSATIONS = 200
DEFAULT_TITLE = "New conversation"


class ConversationIn(BaseModel):
    organization_id: str | None = Field(default=None, max_length=32)


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Title cannot be empty")
        return v


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)

    @field_validator("content")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Message cannot be empty")
        return v.strip()


def _conversation(db: Session, user: User, conversation_id: str) -> AssistantConversation:
    convo = db.get(AssistantConversation, conversation_id)
    if convo is None or convo.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return convo


def _convo_dict(c: AssistantConversation) -> dict:
    return {"id": c.id, "title": c.title, "organization_id": c.organization_id, "created_at": c.created_at,
            "updated_at": c.updated_at}


@router.get("/status")
def status(user: User = Depends(current_user)):
    s = get_settings()
    return {"configured": groq.configured(), "model": s.groq_model if groq.configured() else None,
            "max_message_chars": MAX_MESSAGE_CHARS}


@router.get("/conversations")
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AssistantConversation).where(AssistantConversation.user_id == user.id)
                      .order_by(AssistantConversation.updated_at.desc()).limit(MAX_CONVERSATIONS)).all()
    return [_convo_dict(c) for c in rows]


@router.post("/conversations", status_code=201)
def create_conversation(body: ConversationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.organization_id:
        membership(db, user, body.organization_id)
    convo = AssistantConversation(user_id=user.id, organization_id=body.organization_id, title=DEFAULT_TITLE)
    db.add(convo)
    db.commit()
    return _convo_dict(convo)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convo = _conversation(db, user, conversation_id)
    msgs = db.scalars(select(AssistantMessage).where(AssistantMessage.conversation_id == convo.id)
                      .order_by(AssistantMessage.created_at, AssistantMessage.id)).all()
    return {**_convo_dict(convo), "messages": [chat.message_dict(m) for m in msgs]}


@router.patch("/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, body: ConversationPatch, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    convo = _conversation(db, user, conversation_id)
    convo.title = body.title
    db.commit()
    return _convo_dict(convo)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convo = _conversation(db, user, conversation_id)
    db.execute(delete(AssistantMessage).where(AssistantMessage.conversation_id == convo.id))
    db.delete(convo)
    db.commit()


def _limit(user: User) -> None:
    if not ratelimit.hit(f"assistant:{user.id}", get_settings().assistant_rate_limit, 600):
        raise HTTPException(429, "You are sending messages too quickly. Wait a few minutes and try again.")


def _stream(conversation_id: str, user_id: str, question: str, reply_to: str) -> StreamingResponse:
    cancel = threading.Event()

    def events():
        try:
            for event in chat.answer(conversation_id, user_id, question, reply_to, cancel):
                yield f"data: {json.dumps(event, default=str)}\n\n"
        finally:
            cancel.set()  # client disconnected or pressed Stop: end the provider stream too

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/conversations/{conversation_id}/messages")
def send_message(conversation_id: str, body: MessageIn, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    convo = _conversation(db, user, conversation_id)
    if not groq.configured():
        raise HTTPException(503, "The Rover AI Assistant is not set up on this installation yet.")
    _limit(user)
    msg = AssistantMessage(conversation_id=convo.id, role="user", content=body.content, meta={})
    db.add(msg)
    if convo.title == DEFAULT_TITLE:
        convo.title = " ".join(body.content.split())[:60] or DEFAULT_TITLE
    convo.updated_at = utcnow()
    db.commit()
    return _stream(convo.id, user.id, body.content, msg.id)


@router.post("/conversations/{conversation_id}/regenerate")
def regenerate(conversation_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Answer the last question again, replacing the last answer."""
    convo = _conversation(db, user, conversation_id)
    if not groq.configured():
        raise HTTPException(503, "The Rover AI Assistant is not set up on this installation yet.")
    msgs = db.scalars(select(AssistantMessage).where(AssistantMessage.conversation_id == convo.id)
                      .order_by(AssistantMessage.created_at.desc(), AssistantMessage.id.desc()).limit(2)).all()
    last_user = next((m for m in msgs if m.role == "user"), None)
    if last_user is None:
        raise HTTPException(409, "There is no question to answer again.")
    _limit(user)
    if msgs and msgs[0].role == "assistant":
        db.delete(msgs[0])
    db.commit()
    return _stream(convo.id, user.id, last_user.content, last_user.id)
