import os

from cryptography.fernet import Fernet


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


class Settings:
    def __init__(self) -> None:
        self.database_url = _required("DATABASE_URL")
        self.jwt_secret = _required("JWT_SECRET")
        if len(self.jwt_secret) < 32:
            raise RuntimeError("JWT_SECRET must be at least 32 characters")
        self.fernet_key = _required("FERNET_KEY")
        Fernet(self.fernet_key)  # fail fast on a malformed key
        self.storage_dir = os.environ.get("STORAGE_DIR", "/data/files")
        self.ollama_url = os.environ.get("OLLAMA_URL", "http://host.docker.internal:11434")
        self.llm_model = os.environ.get("LLM_MODEL", "qwen2.5:3b")
        self.embed_model = os.environ.get("EMBED_MODEL", "nomic-embed-text")
        self.cookie_secure = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
        self.allowed_origins = {
            o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:3100").split(",") if o.strip()
        }
        self.max_upload_bytes = int(os.environ.get("MAX_UPLOAD_MB", "20")) * 1024 * 1024
        self.rerank = os.environ.get("RERANK", "false").lower() == "true"
        self.access_minutes = 15
        self.refresh_days = 7
        self.embed_dim = 768  # nomic-embed-text


settings = Settings()
