import json
from collections.abc import Iterator

import httpx

from .config import settings


class OllamaUnavailable(Exception):
    pass


def embed(texts: list[str], kind: str = "document") -> list[list[float]]:
    """kind is 'document' or 'query' (nomic-embed-text expects these prefixes)."""
    prefixed = [f"search_{kind}: {t}" for t in texts]
    try:
        r = httpx.post(f"{settings.ollama_url}/api/embed", json={"model": settings.embed_model, "input": prefixed}, timeout=120)
        r.raise_for_status()
        return r.json()["embeddings"]
    except (httpx.HTTPError, KeyError) as e:
        raise OllamaUnavailable(type(e).__name__) from e


def chat_stream(messages: list[dict]) -> Iterator[str]:
    body = {"model": settings.llm_model, "messages": messages, "stream": True, "options": {"num_ctx": 4096, "temperature": 0.2}}
    try:
        with httpx.stream("POST", f"{settings.ollama_url}/api/chat", json=body, timeout=httpx.Timeout(300, connect=5)) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                part = json.loads(line)
                token = part.get("message", {}).get("content", "")
                if token:
                    yield token
                if part.get("done"):
                    return
    except httpx.HTTPError as e:
        raise OllamaUnavailable(type(e).__name__) from e


def status() -> dict:
    try:
        r = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3)
        r.raise_for_status()
        names = {m["name"] for m in r.json().get("models", [])}
    except (httpx.HTTPError, KeyError, ValueError):
        return {"ok": False, "missing": [settings.llm_model, settings.embed_model]}

    def have(m: str) -> bool:
        return m in names or f"{m}:latest" in names

    missing = [m for m in (settings.llm_model, settings.embed_model) if not have(m)]
    return {"ok": not missing, "missing": missing}
