import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet

from .config import settings

_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("not-a-real-password")
_fernet = Fernet(settings.fernet_key)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    # Always do one argon2 verification so unknown emails cost the same time.
    try:
        return _ph.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def make_token(user_id: str, kind: str) -> str:
    ttl = timedelta(minutes=settings.access_minutes) if kind == "access" else timedelta(days=settings.refresh_days)
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user_id, "typ": kind, "iat": now, "exp": now + ttl, "jti": str(uuid.uuid4())}, settings.jwt_secret, algorithm="HS256")


def read_claims(token: str, kind: str) -> dict | None:
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None
    return claims if claims.get("typ") == kind else None


def read_token(token: str, kind: str) -> str | None:
    claims = read_claims(token, kind)
    return claims["sub"] if claims else None


def encrypt(data: bytes) -> bytes:
    return _fernet.encrypt(data)


def decrypt(data: bytes) -> bytes:
    return _fernet.decrypt(data)
