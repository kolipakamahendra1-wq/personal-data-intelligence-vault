from sqlalchemy.orm import Session

from .models import AuditLog


def record(db: Session, user_id: str, action: str, detail: str = "") -> None:
    db.add(AuditLog(user_id=user_id, action=action, detail=detail[:200]))
    db.commit()
