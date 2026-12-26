import json
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agent.genie import run_genie_turn
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.models import ConversationSession, User
from app.schemas.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/api/chat", response_model=ChatResponse)
def chat(
    req: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session_id, reply, tool_trace = run_genie_turn(db, user, req.message, req.session_id)
    return ChatResponse(session_id=session_id, reply=reply, tool_calls=tool_trace)


@router.post("/api/chat/stream")
def chat_stream(
    req: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    def event_generator():
        session_id, reply, tool_trace = run_genie_turn(db, user, req.message, req.session_id)
        for tc in tool_trace:
            yield f"data: {json.dumps({'type': 'tool_call', 'data': tc})}\n\n"
        yield f"data: {json.dumps({'type': 'message', 'session_id': session_id, 'reply': reply})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/api/chat/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = (
        db.query(ConversationSession)
        .filter(ConversationSession.user_id == user.id)
        .order_by(ConversationSession.updated_at.desc())
        .all()
    )
    return [
        {
            "id": s.id,
            "title": s.title,
            "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat(),
        }
        for s in sessions
    ]


@router.get("/api/chat/sessions/{session_id}")
def get_session_messages(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = (
        db.query(ConversationSession)
        .filter(ConversationSession.id == session_id, ConversationSession.user_id == user.id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation session not found.")
    return {
        "id": conv.id,
        "title": conv.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_calls": m.tool_calls or [],
                "created_at": m.created_at.isoformat(),
            }
            for m in conv.messages
        ],
    }
