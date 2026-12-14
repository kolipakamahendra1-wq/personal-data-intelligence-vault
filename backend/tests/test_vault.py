import os

from app import ollama
from app.config import settings

from .conftest import ask, make_client, register, upload


def test_auth_flow(client):
    register(client, "a@example.com")
    assert client.get("/api/auth/me").json()["email"] == "a@example.com"
    assert client.post("/api/auth/refresh").status_code == 200
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/auth/me").status_code == 401


def test_login_rejects_bad_password_and_unknown_user(client):
    register(client, "a@example.com")
    other = make_client()
    assert other.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-password-1"}).status_code == 401
    assert other.post("/api/auth/login", json={"email": "ghost@example.com", "password": "wrong-password-1"}).status_code == 401
    assert other.post("/api/auth/login", json={"email": "a@example.com", "password": "correct-horse-battery"}).status_code == 200


def test_weak_password_and_duplicate_rejected(client):
    assert client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"}).status_code == 422
    register(client, "a@example.com")
    assert make_client().post("/api/auth/register", json={"email": "A@example.com", "password": "correct-horse-battery"}).status_code == 409


def test_login_rate_limited(client):
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "x@example.com", "password": "wrong-password-1"})
    assert client.post("/api/auth/login", json={"email": "x@example.com", "password": "wrong-password-1"}).status_code == 429


def test_requires_auth(client):
    assert client.get("/api/documents").status_code == 401
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401


def test_upload_is_encrypted_and_ready(client):
    register(client, "a@example.com")
    r = upload(client, "notes.txt", b"The vault password rotation happens every ninety days.")
    assert r.status_code == 201
    doc = client.get("/api/documents").json()[0]
    assert doc["status"] == "ready"
    user_dir = os.path.join(settings.storage_dir, client.get("/api/auth/me").json()["id"])
    raw = open(os.path.join(user_dir, os.listdir(user_dir)[0]), "rb").read()
    assert b"rotation" not in raw


def test_upload_validation(client):
    register(client, "a@example.com")
    assert upload(client, "evil.exe", b"MZ").status_code == 415
    assert upload(client, "fake.pdf", b"just text").status_code == 400
    assert upload(client, "empty.txt", b"").status_code == 400
    assert upload(client, "../../etc/passwd.txt", b"hello world content").json()["filename"] == "passwd.txt"
    settings.max_upload_bytes, old = 10, settings.max_upload_bytes
    try:
        assert upload(client, "big.txt", b"x" * 50).status_code == 413
    finally:
        settings.max_upload_bytes = old


def test_chat_cites_most_relevant_document(client):
    register(client, "a@example.com")
    upload(client, "cooking.txt", b"Sourdough bread needs flour water salt and a long fermentation overnight.")
    upload(client, "finance.txt", b"The quarterly tax filing deadline requires invoices and receipts for deductions.")
    r, ev = ask(client, "when is the tax filing deadline for invoices?")
    assert r.status_code == 200
    assert ev["sources"][0][0]["filename"] == "finance.txt"
    assert "".join(ev["token"]) == "Answer [1]"
    assert ev["done"] == [True]
    # history persisted
    cid = ev["meta"][0]["conversation_id"]
    msgs = client.get(f"/api/conversations/{cid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_document_selection_limits_retrieval(client):
    register(client, "a@example.com")
    upload(client, "cooking.txt", b"Sourdough bread needs flour water salt and a long fermentation.")
    upload(client, "finance.txt", b"The quarterly tax filing deadline requires invoices and receipts.")
    docs = {d["filename"]: d["id"] for d in client.get("/api/documents").json()}
    _, ev = ask(client, "tax filing deadline", document_ids=[docs["cooking.txt"]])
    assert {s["filename"] for s in ev["sources"][0]} == {"cooking.txt"}


def test_user_isolation(client):
    a = client
    register(a, "a@example.com")
    upload(a, "secret.txt", b"The launch codes are stored in the blue envelope.")
    doc_id = a.get("/api/documents").json()[0]["id"]

    b = make_client()
    register(b, "b@example.com")
    assert b.get("/api/documents").json() == []
    assert b.delete(f"/api/documents/{doc_id}").status_code == 404
    assert b.post(f"/api/documents/{doc_id}/reprocess").status_code == 404
    assert b.post("/api/chat", json={"message": "launch codes", "document_ids": [doc_id]}).status_code == 404
    _, ev = ask(b, "where are the launch codes stored in the blue envelope?")
    assert ev["sources"] == [[]]
    assert "could not find" in "".join(ev["token"])

    _, ev_a = ask(a, "launch codes")
    cid = ev_a["meta"][0]["conversation_id"]
    assert b.get(f"/api/conversations/{cid}/messages").status_code == 404
    assert b.post("/api/chat", json={"message": "x", "conversation_id": cid}).status_code == 404
    assert b.delete(f"/api/conversations/{cid}").status_code == 404


def test_delete_removes_file_and_chunks(client):
    register(client, "a@example.com")
    upload(client, "n.txt", b"Temporary note about gardening tomatoes.")
    doc_id = client.get("/api/documents").json()[0]["id"]
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    _, ev = ask(client, "gardening tomatoes")
    assert ev["sources"] == [[]]


def test_ollama_down_on_chat_is_503(client, monkeypatch):
    register(client, "a@example.com")

    def boom(*a, **k):
        raise ollama.OllamaUnavailable("ConnectError")

    monkeypatch.setattr(ollama, "embed", boom)
    assert client.post("/api/chat", json={"message": "hello"}).status_code == 503


def test_ollama_down_on_ingest_marks_failed_then_reprocess_works(client, monkeypatch):
    register(client, "a@example.com")
    good = ollama.embed

    def boom(*a, **k):
        raise ollama.OllamaUnavailable("ConnectError")

    monkeypatch.setattr(ollama, "embed", boom)
    upload(client, "n.txt", b"Some perfectly fine text about astronomy and telescopes.")
    doc = client.get("/api/documents").json()[0]
    assert doc["status"] == "failed" and "Ollama" in doc["error"]
    monkeypatch.setattr(ollama, "embed", good)
    client.post(f"/api/documents/{doc['id']}/reprocess")
    assert client.get("/api/documents").json()[0]["status"] == "ready"


def test_bad_origin_blocked(client):
    r = client.post("/api/auth/login", json={"email": "a@example.com", "password": "correct-horse-battery"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/auth/login", json={"email": "a@example.com", "password": "correct-horse-battery"}, headers={"Origin": "http://localhost:3100"})
    assert r.status_code == 401


def test_logout_revokes_the_refresh_token(client):
    register(client, "a@example.com")
    stolen = client.cookies.get("refresh_token")
    client.post("/api/auth/logout")
    other = make_client()
    other.cookies.set("refresh_token", stolen, path="/api/auth")
    assert other.post("/api/auth/refresh").status_code == 401


def test_activity_log_is_per_user(client):
    register(client, "a@example.com")
    upload(client, "n.txt", b"Some note about lighthouses and harbours.")
    assert "upload" in [r["action"] for r in client.get("/api/auth/activity").json()]
    b = make_client()
    register(b, "b@example.com")
    assert [r["action"] for r in b.get("/api/auth/activity").json()] == ["register"]


def test_tags_are_cleaned_and_private(client):
    register(client, "a@example.com")
    doc = upload(client, "n.txt", b"Some note about lighthouses.").json()
    r = client.patch(f"/api/documents/{doc['id']}", json={"tags": ["Work", "work", "<b>x</b>"]})
    assert r.json()["tags"] == ["work", "bxb"]
    b = make_client()
    register(b, "b@example.com")
    assert b.patch(f"/api/documents/{doc['id']}", json={"tags": ["x"]}).status_code == 404


def test_export_markdown(client):
    register(client, "a@example.com")
    upload(client, "finance.txt", b"The tax filing deadline requires invoices.")
    _, ev = ask(client, "tax deadline?")
    cid = ev["meta"][0]["conversation_id"]
    r = client.get(f"/api/conversations/{cid}/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "finance.txt" in r.text and "Answer [1]" in r.text
    b = make_client()
    register(b, "b@example.com")
    assert b.get(f"/api/conversations/{cid}/export").status_code == 404


def test_keyword_search_finds_exact_term(client, monkeypatch):
    register(client, "a@example.com")
    for i in range(8):
        upload(client, f"filler{i}.txt", f"General notes number {i} about weather and gardening.".encode())
    upload(client, "codes.txt", b"The part identifier is zyxwvu42 for the pump assembly.")
    # Make every vector identical so only keyword ranking can separate the documents.
    monkeypatch.setattr(ollama, "embed", lambda texts, kind="document": [[1.0] + [0.0] * (settings.embed_dim - 1) for _ in texts])
    for d in client.get("/api/documents").json():
        client.post(f"/api/documents/{d['id']}/reprocess")
    _, ev = ask(client, "where is zyxwvu42 used?")
    assert ev["sources"][0][0]["filename"] == "codes.txt"


def test_rerank_reorders_candidates(client, monkeypatch):
    register(client, "a@example.com")
    upload(client, "one.txt", b"Apples grow in orchards during autumn.")
    upload(client, "two.txt", b"Bananas ripen in warm tropical climates.")
    monkeypatch.setattr(settings, "rerank", True)
    monkeypatch.setattr(ollama, "chat_stream", lambda messages: iter(["2,1"]))
    _, first = ask(client, "apples orchards")
    assert first["sources"][0][0]["filename"] == "two.txt"


def test_scanned_pdf_is_read_with_ocr(client):
    import pymupdf

    src = pymupdf.open()
    src.new_page().insert_text((72, 100), "Invoice total is nine hundred dollars", fontsize=24)
    image = src[0].get_pixmap(dpi=200)
    scan = pymupdf.open()
    scan.new_page().insert_image(scan[0].rect, pixmap=image)
    register(client, "a@example.com")
    upload(client, "scan.pdf", scan.tobytes())
    assert client.get("/api/documents").json()[0]["status"] == "ready"
    _, ev = ask(client, "invoice total")
    assert "nine hundred" in ev["sources"][0][0]["snippet"]
