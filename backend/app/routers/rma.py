"""Backup & Austauschgeräte-Workflow (RMA) — siehe app/services/rma_service.py
und ARCHITECTURE.md Abschnitt 13."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device
from app.models.org import OrgRole
from app.schemas.device import DeviceOut
from app.services.audit import log_action
from app.services.rma_service import initiate_swap

router = APIRouter(prefix="/api/devices", tags=["rma"])


class RmaReplaceRequest(BaseModel):
    replacement_mac_address: str
    # Falls das Ersatzgerät bereits lokal erreichbar ist (z.B. am selben
    # Standort direkt getauscht), kann die IP optional mitgegeben werden, um
    # das Provisioning sofort anzustoßen statt auf Discovery zu warten.
    replacement_ip_address: str | None = None

    @field_validator("replacement_mac_address")
    @classmethod
    def normalize(cls, v: str) -> str:
        v = v.strip().upper().replace("-", ":")
        parts = v.split(":")
        if len(parts) != 6 or not all(len(p) == 2 for p in parts):
            raise ValueError("MAC-Adresse muss im Format AA:BB:CC:DD:EE:FF vorliegen")
        return v


@router.post("/{broken_device_id}/replace", response_model=DeviceOut)
def replace_device(
    broken_device_id: uuid.UUID,
    payload: RmaReplaceRequest,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    broken_device = db.get(Device, broken_device_id)
    if not broken_device or broken_device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")

    try:
        replacement = initiate_swap(db, broken_device, payload.replacement_mac_address)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))

    log_action(
        db, org_id, user.id, "device.rma_replace", "device", str(replacement.id),
        {"replaces": str(broken_device.id), "mac": replacement.mac_address},
    )

    if payload.replacement_ip_address:
        from app.tasks import provision_device_task

        provision_device_task.delay(str(replacement.id), payload.replacement_ip_address)

    return replacement
