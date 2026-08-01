import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_org_id
from app.models.device import Device, DeviceStatus, DiscoveryEvent

router = APIRouter(prefix="/api/discovery", tags=["discovery"])
settings = get_settings()

# HINWEIS zur Prozess-Trennung: Provisioning (inkl. WireGuard-Setup) läuft
# NIE direkt im API-Prozess, sondern immer als Celery-Task im `worker`-
# Container, da nur dieser NET_ADMIN + Zugriff auf das wg0-Interface hat
# (siehe app/services/wireguard_hub.py, docker-compose.yml). Dieser Router
# stößt das Provisioning daher ausschließlich über `provision_device_task.delay(...)` an.


class DiscoveryEventOut(BaseModel):
    id: uuid.UUID
    mac_address: str
    source: str
    identity_seen: str
    ip_seen: str
    platform_seen: str
    matched_device_id: uuid.UUID | None

    model_config = {"from_attributes": True}


class BootCallbackRequest(BaseModel):
    """Payload, das das Zero-Touch-Boot-Script eines neu gebooteten Geräts an
    diesen Endpunkt sendet (siehe ARCHITECTURE.md Abschnitt 4, Punkt 3)."""

    mac_address: str
    ip_address: str
    identity: str = ""
    platform: str = ""
    factory_token: str = ""  # optionaler gemeinsamer Token, um Spam/Fremdgeräte abzuwehren


@router.get("/events", response_model=list[DiscoveryEventOut])
def list_discovery_events(unmatched_only: bool = False, db: Session = Depends(get_db)):
    """Nicht org-gescoped, da ein Discovery-Event vor der Zuordnung noch keiner
    Organisation zugeordnet werden kann (Matching erfolgt rein über MAC).
    `unmatched_only=true` liefert nur Geräte, die im Staging-Netz gesehen, aber
    noch keiner Vorregistrierung zugeordnet wurden — Basis für den
    Rollout-Manager, um neu ausgepackte Geräte zu erkennen."""
    query = db.query(DiscoveryEvent)
    if unmatched_only:
        query = query.filter(DiscoveryEvent.matched_device_id.is_(None))
    return query.order_by(DiscoveryEvent.created_at.desc()).limit(500).all()


def _handle_discovery(db: Session, mac_address: str, source: str, ip_seen: str, identity_seen: str, platform_seen: str) -> DiscoveryEvent:
    device = db.query(Device).filter(Device.mac_address == mac_address).first()

    event = DiscoveryEvent(
        mac_address=mac_address,
        source=source,
        identity_seen=identity_seen,
        ip_seen=ip_seen,
        platform_seen=platform_seen,
        matched_device_id=device.id if device else None,
    )
    db.add(event)
    db.commit()
    db.refresh(event)

    if device and device.status == DeviceStatus.pending:
        from app.tasks import provision_device_task

        provision_device_task.delay(str(device.id), ip_seen or None)

    return event


@router.post("/boot-callback", response_model=DiscoveryEventOut)
def boot_callback(payload: BootCallbackRequest, db: Session = Depends(get_db)):
    """Öffentlich übers Internet erreichbar (0-Touch-Rollout, siehe
    ARCHITECTURE.md Abschnitt 12, Punkt 2) — daher Pflicht-Token-Check."""
    if payload.factory_token != settings.boot_bootstrap_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ungültiger Bootstrap-Token")

    event = _handle_discovery(
        db,
        mac_address=payload.mac_address.upper(),
        source="boot_callback",
        ip_seen=payload.ip_address,
        identity_seen=payload.identity,
        platform_seen=payload.platform,
    )
    return event


@router.post("/retry/{device_id}")
def retry_provisioning(device_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")
    last_event = (
        db.query(DiscoveryEvent)
        .filter(DiscoveryEvent.mac_address == device.mac_address)
        .order_by(DiscoveryEvent.created_at.desc())
        .first()
    )

    from app.tasks import provision_device_task

    provision_device_task.delay(str(device.id), last_event.ip_seen if last_event else None)
    return {"ok": True, "status": "queued"}
