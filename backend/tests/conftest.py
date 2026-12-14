import hashlib
import math
import os
import re
import shutil
import tempfile

import psycopg
import pytest
from cryptography.fernet import Fernet

# Environment must be set before the app is imported.
_base = os.environ["DATABASE_URL"]
_test_url = _base.rsplit("/", 1)[0] + "/vault_test"
with psycopg.connect(_base.replace("+psycopg", "").replace("postgresql+psycopg", "postgresql"), autocommit=True) as c:
    if not c.execute("SELECT 1 FROM pg_database WHERE datname='vault_test'").fetchone():
        c.execute("CREATE DATABASE vault_test")
os.environ["DATABASE_URL"] = _test_url
os.environ["JWT_SECRET"] = "t" * 40
os.environ["FERNET_KEY"] = Fernet.generate_key().decode()
os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="vault-test-")

from fastapi.testclient import TestClient  # noqa: E402

from app import ollama  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import Base, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


def fake_embed(texts, kind="document"):
    out = []
    for t in texts:
        v = [0.0] * settings.embed_dim
        for w in re.findall(r"[a-z]{3,}", t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % settings.embed_dim] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def fake_chat(messages):
    yield "Answer "
    yield "[1]"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(ollama, "embed", fake_embed)
    monkeypatch.setattr(ollama, "chat_stream", fake_chat)
    Base.metadata.drop_all(engine)
    init_db()
    from app import routes_auth

    routes_auth.login_limiter.hits.clear()
    routes_auth.register_limiter.hits.clear()
    from app import routes_chat, routes_docs

    routes_chat.chat_limiter.hits.clear()
    routes_docs.upload_limiter.hits.clear()
    yield


def make_client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def client():
    with make_client() as c:
        yield c


def register(c: TestClient, email: str, password: str = "correct-horse-battery"):
    r = c.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


def upload(c: TestClient, name: str, content: bytes):
    return c.post("/api/documents", files={"file": (name, content)})


def ask(c: TestClient, message: str, **extra):
    r = c.post("/api/chat", json={"message": message, **extra})
    events, cur = {}, None
    for line in r.text.splitlines():
        if line.startswith("event: "):
            cur = line[7:]
        elif line.startswith("data: ") and cur:
            import json

            events.setdefault(cur, []).append(json.loads(line[6:]))
    return r, events


def cleanup_storage():
    shutil.rmtree(settings.storage_dir, ignore_errors=True)
