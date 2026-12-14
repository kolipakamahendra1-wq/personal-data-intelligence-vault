# Personal Data Intelligence Vault

A self-hosted app for uploading your own documents and chatting with them. Retrieval and answers run on a local model through [Ollama](https://ollama.com), so document text is never sent to an outside AI service.

- Upload PDF, DOCX, TXT or Markdown files. Scanned PDFs are read with OCR (English, first 50 scanned pages).
- Tag documents, filter by tag, and search only a tagged set.
- Hybrid search: vector and keyword results are merged. Optional model reranking (`RERANK=true`).
- Export a chat as Markdown. Review your account activity log.
- Ask questions; answers stream in and cite the passages they came from.
- Choose which documents a question searches, and keep chat history.
- Every account sees only its own documents and chats.
- Files are encrypted on disk (Fernet). Passwords are hashed with Argon2.

## Architecture

```
Browser ──► Next.js (port 3100)  ──/api proxy──►  FastAPI backend  ──► PostgreSQL + pgvector
                                                       │
                                                       └──► Ollama on the host (chat + embeddings)
```

| Part | Stack |
|---|---|
| Frontend | Next.js 15, React 19, TypeScript, plain CSS with design tokens |
| Backend | Python 3.12, FastAPI, SQLAlchemy, PyMuPDF, python-docx |
| Database | PostgreSQL 16 with the pgvector extension |
| Models | `qwen2.5:3b` for answers, `nomic-embed-text` for embeddings (both configurable) |
| Deployment | Docker Compose: `db`, `backend`, `frontend` |

Only the frontend is published to the host. The backend and database stay on the Compose network.

## Requirements

- Docker Desktop
- [Ollama](https://ollama.com/download), running on the host
- About 4 GB of free RAM for the 3B model. Answers are slow on CPU-only machines.

Pull the two models once:

```powershell
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
```

## Setup (Windows PowerShell)

1. Create the secrets file:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Fill in the three required values in `.env`:

   - `POSTGRES_PASSWORD` and `JWT_SECRET`: any random string of 32 or more characters. For example, run `[guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")` in PowerShell.
   - `FERNET_KEY`: a Fernet key. Generate one with:

     ```powershell
     python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```

   Never commit `.env`. It is listed in `.gitignore`.

3. Start the stack:

   ```powershell
   docker compose up -d --build
   ```

4. Open **http://localhost:3100**, create an account, upload a document, then ask a question.

To stop the stack, run `docker compose down`. Uploaded files and the database persist in Docker volumes (`files` and `dbdata`).

## Configuration

Set these in `.env` (defaults shown):

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_URL` | `http://host.docker.internal:11434` | Where the backend reaches Ollama |
| `LLM_MODEL` | `qwen2.5:3b` | Chat model |
| `EMBED_MODEL` | `nomic-embed-text` | Embedding model (768 dimensions; changing it means re-processing documents) |
| `ALLOWED_ORIGINS` | `http://localhost:3100` | Origins allowed to make write requests |
| `COOKIE_SECURE` | `false` | Set to `true` when served over HTTPS |
| `RERANK` | `false` | Ask the model to reorder search results. Adds a full model call to each question, so it is slow on CPU |
| `MAX_UPLOAD_MB` | `20` | Per-file upload limit |
| `FRONTEND_PORT` | `3100` | Host port for the web app |

## Running the tests

```powershell
docker compose run --rm -T backend python -m pytest tests -q
```

The tests use a separate `vault_test` database and a stub in place of Ollama, so they run without a model. The suite covers authentication, rate limiting, upload validation, encryption at rest, chat citations, document selection, user isolation, Ollama-down handling, token revocation, activity log, tags, export, keyword search, reranking and OCR.

## Security model

- **Authentication:** HS256 JWTs in HttpOnly, SameSite=Strict cookies. Access tokens last 15 minutes and refresh tokens 7 days.
- **Authorisation:** every document and conversation query is filtered by the signed-in user. Other users' IDs return 404.
- **CSRF:** write requests from an Origin that is not in `ALLOWED_ORIGINS` are rejected.
- **Uploads:** the file type must match its extension and magic bytes. Stored file names are random UUIDs, never the user's name.
- **Logout** revokes the refresh token. An already issued access token still works until it expires (15 minutes).
- **Activity log:** logins, uploads, deletes, tags, chats and exports are recorded per user.
- **Rate limits:** login, registration, upload and chat are limited. The limiter is in memory, so it works for one backend process only.
- **Headers:** the frontend sends a Content-Security-Policy and `frame-ancestors 'none'`.

## Limitations

- Answer quality depends on the model. `qwen2.5:3b` is small and can miss details or mis-cite. Larger models give better answers if your hardware can run them.
- OCR accuracy depends on scan quality and covers English only. Keyword search also uses English stemming.
- Each chunk is about 800 characters. Very large documents are capped at 2,000 chunks.
- No GPU configuration is included. Ollama runs on the host and uses whatever it detects.
- Not deployed to a VPS. The PRD's 5 to 8 week release plan was not followed; this version was built in one session and is intended for local or single-user use.

## Project layout

```
vault/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/          main, config, db, models, security, deps, ingest, rag, ollama,
│   │                 routes_auth, routes_docs, routes_chat
│   └── tests/        test_vault.py, conftest.py
└── frontend/
    ├── Dockerfile
    ├── next.config.mjs    API proxy and security headers
    ├── app/               landing, (auth)/login, (auth)/register, app/documents, app/chat
    ├── components/        AuthForm, ThemeToggle
    └── lib/api.ts         fetch wrapper and SSE stream reader
```
