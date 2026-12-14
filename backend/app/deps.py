import time
from collections import defaultdict, deque

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import User
from .security import read_token

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def current_user(access_token: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> User:
    user_id = read_token(access_token, "access") if access_token else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(401, "Not authenticated")
    return user


class RateLimiter:
    """In-memory sliding window. Single-process only, which fits a single-user vault."""

    def __init__(self, limit: int, window: int) -> None:
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(429, "Too many attempts, try again in a minute")
        q.append(now)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
