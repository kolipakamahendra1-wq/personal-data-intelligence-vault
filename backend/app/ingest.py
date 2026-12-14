import io
import logging
import os

import pymupdf  # PyMuPDF
from docx import Document as DocxDocument

from . import ollama
from .config import settings
from .db import SessionLocal
from .models import Chunk, Document
from .security import decrypt

log = logging.getLogger("vault.ingest")

ALLOWED = {".pdf", ".docx", ".txt", ".md"}
CHUNK, STEP, MAX_CHUNKS, BATCH = 800, 700, 2000, 16
MAX_OCR_PAGES = 50


class ParseError(Exception):
    pass


def storage_path(user_id: str, stored_name: str) -> str:
    return os.path.join(settings.storage_dir, user_id, stored_name)


def looks_valid(ext: str, data: bytes) -> bool:
    if ext == ".pdf":
        return data[:5] == b"%PDF-"
    if ext == ".docx":
        return data[:2] == b"PK"
    return b"\x00" not in data[:4096]  # text files must not be binary


def _pdf_pages(pdf) -> list[tuple[int, str]]:
    """Text layer first; OCR only image pages that have none (scans)."""
    pages, ocr_used = [], 0
    for i, page in enumerate(pdf):
        text = page.get_text()
        if len(text.strip()) < 20 and ocr_used < MAX_OCR_PAGES and page.get_images():
            ocr_used += 1
            try:
                text = page.get_text(textpage=page.get_textpage_ocr(full=True, dpi=200))
            except Exception as e:  # missing or failing tesseract must not fail the whole file
                log.warning("OCR failed: %s", type(e).__name__)
        pages.append((i + 1, text))
    return pages


def parse(ext: str, data: bytes) -> list[tuple[int | None, str]]:
    """Return [(page, text)]. Page is None for formats without pages."""
    try:
        if ext == ".pdf":
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                return _pdf_pages(pdf)
        if ext == ".docx":
            return [(None, "\n".join(p.text for p in DocxDocument(io.BytesIO(data)).paragraphs))]
        return [(None, data.decode("utf-8", errors="replace"))]
    except Exception as e:  # parser libraries raise many types
        raise ParseError(type(e).__name__) from e


def chunk_text(text: str) -> list[str]:
    text = " ".join(text.split())
    out, start = [], 0
    while start < len(text):
        end = min(start + CHUNK, len(text))
        if end < len(text):
            snap = text.rfind(" ", start + STEP // 2, end)
            end = snap if snap > start else end
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        start = max(end - (CHUNK - STEP), start + 1)
    return out


def process_document(doc_id: str) -> None:
    """Background task: decrypt, parse, chunk, embed, store. Never logs document content."""
    db = SessionLocal()
    try:
        doc = db.get(Document, doc_id)
        if doc is None:
            return
        try:
            with open(storage_path(doc.user_id, doc.stored_name), "rb") as f:
                data = decrypt(f.read())
            pieces = [(page, c) for page, text in parse(os.path.splitext(doc.filename)[1].lower(), data) for c in chunk_text(text)]
            if not pieces:
                raise ParseError("no extractable text")
            pieces = pieces[:MAX_CHUNKS]
            vectors: list[list[float]] = []
            for i in range(0, len(pieces), BATCH):
                vectors += ollama.embed([c for _, c in pieces[i : i + BATCH]], "document")
            db.query(Chunk).filter(Chunk.document_id == doc.id).delete()
            db.add_all(
                Chunk(document_id=doc.id, user_id=doc.user_id, idx=i, page=p, content=c, embedding=v)
                for i, ((p, c), v) in enumerate(zip(pieces, vectors))
            )
            doc.status, doc.error = "ready", None
        except ollama.OllamaUnavailable:
            db.rollback()
            doc.status, doc.error = "failed", "Ollama is not reachable, start it and re-process"
        except ParseError:
            db.rollback()
            doc.status, doc.error = "failed", "Could not read text from this file"
        except Exception as e:
            log.error("ingest failed for %s: %s", doc_id, type(e).__name__)
            db.rollback()
            doc.status, doc.error = "failed", "Processing failed"
        db.commit()
    finally:
        db.close()
