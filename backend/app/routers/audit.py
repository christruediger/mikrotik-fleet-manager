import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id
from app.models.audit import AuditLog

router = APIRouter(prefix="/api/audit", tags=["audit"])


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    target_type: str
    target_id: str
    detail: dict

    model_config = {"from_attributes": True}


@router.get("", response_model=list[AuditLogOut])
def list_audit_logs(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    return (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == org_id)
        .order_by(AuditLog.created_at.desc())
        .limit(500)
        .all()
    )
