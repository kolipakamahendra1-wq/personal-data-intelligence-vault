from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import ollama
from .config import settings
from .db import init_db
from .deps import UNSAFE
from .routes_auth import router as auth_router
from .routes_chat import router as chat_router
from .routes_docs import router as docs_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Personal Data Intelligence Vault", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def origin_check(request: Request, call_next):
    """CSRF defence in depth (cookies are also SameSite=Strict): a browser-sent Origin must be ours."""
    origin = request.headers.get("origin")
    if request.method in UNSAFE and origin and origin not in settings.allowed_origins:
        return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"api": True, "ollama": ollama.status()}


app.include_router(auth_router)
app.include_router(docs_router)
app.include_router(chat_router)
