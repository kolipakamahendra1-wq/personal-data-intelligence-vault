from datetime import datetime, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .audit import record
from .config import settings
from .db import get_db
from .deps import RateLimiter, client_ip, current_user
from .models import AuditLog, RevokedToken, User
from .security import hash_password, make_token, read_claims, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
login_limiter = RateLimiter(limit=10, window=60)
register_limiter = RateLimiter(limit=20, window=60)


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


def _set_cookies(resp: Response, user_id: str) -> None:
    common = {"httponly": True, "secure": settings.cookie_secure, "samesite": "strict"}
    resp.set_cookie("access_token", make_token(user_id, "access"), max_age=settings.access_minutes * 60, path="/api", **common)
    resp.set_cookie("refresh_token", make_token(user_id, "refresh"), max_age=settings.refresh_days * 86400, path="/api/auth", **common)


def _public(u: User) -> dict:
    return {"id": u.id, "email": u.email}


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    register_limiter.check(client_ip(request))
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Could not create account with those details")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    record(db, user.id, "register")
    _set_cookies(response, user.id)
    return _public(user)


@router.post("/login")
def login(body: Credentials, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower()
    login_limiter.check(email)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None):
        if user:
            record(db, user.id, "login failed")
        raise HTTPException(401, "Invalid email or password")
    record(db, user.id, "login")
    _set_cookies(response, user.id)
    return _public(user)


@router.post("/refresh")
def refresh(response: Response, refresh_token: str | None = Cookie(default=None), db: Session = Depends(get_db)):
    claims = read_claims(refresh_token, "refresh") if refresh_token else None
    if claims is None or db.get(RevokedToken, claims.get("jti", "")):
        raise HTTPException(401, "Session expired")
    user = db.get(User, claims["sub"])
    if user is None:
        raise HTTPException(401, "Session expired")
    _set_cookies(response, user.id)
    return _public(user)


@router.post("/logout", status_code=204)
def logout(response: Response, refresh_token: str | None = Cookie(default=None), db: Session = Depends(get_db)):
    claims = read_claims(refresh_token, "refresh") if refresh_token else None
    if claims and claims.get("jti") and db.get(User, claims["sub"]):
        if not db.get(RevokedToken, claims["jti"]):
            db.add(RevokedToken(jti=claims["jti"], expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc)))
        record(db, claims["sub"], "logout")
    response.delete_cookie("access_token", path="/api")
    response.delete_cookie("refresh_token", path="/api/auth")


@router.get("/activity")
def activity(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.user_id == user.id).order_by(AuditLog.created_at.desc()).limit(100)).all()
    return [{"id": r.id, "action": r.action, "detail": r.detail, "created_at": r.created_at} for r in rows]


@router.get("/me")
def me(user: User = Depends(current_user)):
    return _public(user)
