import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ollama, rag
from .audit import record
from .db import SessionLocal, get_db
from .deps import RateLimiter, current_user
from .models import Conversation, Document, Message, User

router = APIRouter(prefix="/api", tags=["chat"])
chat_limiter = RateLimiter(limit=30, window=60)

NO_DOCS = "I could not find anything relevant in your ready documents. Upload a document or wait for processing to finish."


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    document_ids: list[str] | None = Field(default=None, max_length=50)


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    chat_limiter.check(user.id)
    if body.document_ids:
        owned = set(db.scalars(select(Document.id).where(Document.user_id == user.id, Document.id.in_(body.document_ids))))
        if owned != set(body.document_ids):
            raise HTTPException(404, "Document not found")

    if body.conversation_id:
        convo = db.get(Conversation, body.conversation_id)
        if convo is None or convo.user_id != user.id:
            raise HTTPException(404, "Conversation not found")
    else:
        convo = Conversation(user_id=user.id, title=body.message.strip()[:60])
        db.add(convo)
        db.commit()
    convo_id = convo.id
    prior = db.scalars(select(Message).where(Message.conversation_id == convo_id).order_by(Message.created_at)).all()
    history = [{"role": m.role, "content": m.content} for m in prior]

    try:
        qvec = ollama.embed([body.message], "query")[0]
    except ollama.OllamaUnavailable:
        raise HTTPException(503, "Ollama is not reachable. Start Ollama and try again.")
    sources = rag.retrieve(db, user.id, body.message, qvec, body.document_ids)
    db.add(Message(conversation_id=convo_id, role="user", content=body.message))
    db.commit()
    record(db, user.id, "chat", ", ".join(sorted({s["filename"] for s in sources})))
    public_sources = [{k: v for k, v in s.items() if k != "content"} | {"snippet": s["content"][:240]} for s in sources]

    def stream():
        parts: list[str] = []
        yield _sse("meta", {"conversation_id": convo_id})
        yield _sse("sources", public_sources)
        error = None
        if not sources:
            parts.append(NO_DOCS)
            yield _sse("token", NO_DOCS)
        else:
            try:
                for tok in ollama.chat_stream(rag.build_messages(history, body.message, sources)):
                    parts.append(tok)
                    yield _sse("token", tok)
            except ollama.OllamaUnavailable:
                error = "Ollama stopped responding"
        # Own session: the request-scoped one may be closed by the time streaming ends.
        with SessionLocal() as s:
            if parts:
                s.add(Message(conversation_id=convo_id, role="assistant", content="".join(parts), sources=public_sources))
                s.commit()
        yield _sse("error", error) if error else _sse("done", True)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations")
def conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.created_at.desc())).all()
    return [{"id": c.id, "title": c.title, "created_at": c.created_at} for c in rows]


@router.get("/conversations/{cid}/messages")
def messages(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convo = db.get(Conversation, cid)
    if convo is None or convo.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    rows = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.created_at)).all()
    return [{"id": m.id, "role": m.role, "content": m.content, "sources": m.sources} for m in rows]


@router.get("/conversations/{cid}/export")
def export_conversation(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convo = db.get(Conversation, cid)
    if convo is None or convo.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    rows = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.created_at)).all()
    out = [f"# {convo.title}", ""]
    for m in rows:
        out += [f"## {'You' if m.role == 'user' else 'Vault'}", "", m.content, ""]
        for s in m.sources or []:
            page = f", page {s['page']}" if s.get("page") else ""
            out.append(f"- [{s['n']}] {s['filename']}{page}")
        out.append("")
    record(db, user.id, "export", convo.title)
    return Response("\n".join(out), media_type="text/markdown", headers={"Content-Disposition": 'attachment; filename="chat.md"'})


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convo = db.get(Conversation, cid)
    if convo is None or convo.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    db.delete(convo)
    db.commit()
