import os
import re
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .audit import record
from .config import settings
from .db import get_db
from .deps import RateLimiter, current_user
from .ingest import ALLOWED, looks_valid, process_document, storage_path
from .models import Document, User
from .security import encrypt

router = APIRouter(prefix="/api/documents", tags=["documents"])
upload_limiter = RateLimiter(limit=60, window=60)


class TagsIn(BaseModel):
    tags: list[str] = Field(max_length=10)


def _public(d: Document) -> dict:
    return {"id": d.id, "filename": d.filename, "size": d.size, "status": d.status, "error": d.error, "tags": [t for t in (d.tags or "").split(",") if t], "created_at": d.created_at}


def _owned(db: Session, user: User, doc_id: str) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(404, "Document not found")
    return doc


def _clean_name(name: str) -> str:
    base = os.path.basename((name or "").replace("\\", "/"))
    return re.sub(r"[^\w .()\-]", "_", base)[:150] or "document"


@router.get("")
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())).all()
    return [_public(d) for d in rows]


@router.post("", status_code=201)
async def upload(file: UploadFile, tasks: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    upload_limiter.check(user.id)
    name = _clean_name(file.filename or "")
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(415, "Supported types: PDF, DOCX, TXT, MD")
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File larger than {settings.max_upload_bytes // 1024 // 1024} MB")
    if not data or not looks_valid(ext, data):
        raise HTTPException(400, "File content does not match its type")

    stored = uuid.uuid4().hex
    path = storage_path(user.id, stored)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path, "wb") as f:
        f.write(encrypt(data))
    doc = Document(user_id=user.id, filename=name, stored_name=stored, size=len(data))
    db.add(doc)
    db.commit()
    record(db, user.id, "upload", name)
    tasks.add_task(process_document, doc.id)
    return _public(doc)


@router.post("/{doc_id}/reprocess", status_code=202)
def reprocess(doc_id: str, tasks: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = _owned(db, user, doc_id)
    doc.status, doc.error = "processing", None
    db.commit()
    tasks.add_task(process_document, doc.id)
    return _public(doc)


@router.patch("/{doc_id}")
def set_tags(doc_id: str, body: TagsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = _owned(db, user, doc_id)
    clean = []
    for t in body.tags:
        t = re.sub(r"[^\w .\-]", "", t).strip().lower()[:30]
        if t and t not in clean:
            clean.append(t)
    doc.tags = ",".join(clean)[:200]
    db.commit()
    record(db, user.id, "tag", doc.filename)
    return _public(doc)


@router.delete("/{doc_id}", status_code=204)
def delete(doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = _owned(db, user, doc_id)
    try:
        os.remove(storage_path(user.id, doc.stored_name))
    except FileNotFoundError:
        pass
    name = doc.filename
    db.delete(doc)
    db.commit()
    record(db, user.id, "delete", name)
