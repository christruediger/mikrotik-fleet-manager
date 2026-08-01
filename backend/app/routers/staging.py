"""Staging/Rollout-Manager: schnelle Masseninbetriebnahme vieler Geräte auf
einmal (siehe ARCHITECTURE.md Abschnitt 12) — der zentrale Baustein, damit ein
Rollout wie 300 HAP AX für ein Krankenhaus an einem Tag machbar ist."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device, DeviceGroupMembership, DeviceStatus, DiscoveryEvent
from app.models.org import OrgRole
from app.models.site import Placement
from app.schemas.staging import (
    BulkPreRegisterRequest,
    BulkPreRegisterResponse,
    BulkPreRegisterResultItem,
    StagingRolloutRequest,
    StagingRolloutResponse,
)
from app.services.audit import log_action
from app.services.naming import render_identity

router = APIRouter(prefix="/api/staging", tags=["staging"])


@router.post("/bulk-pre-register", response_model=BulkPreRegisterResponse)
def bulk_pre_register(
    payload: BulkPreRegisterRequest,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    placement = db.get(Placement, payload.placement_id)
    if not placement or placement.site.organization_id != org_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiger Einbauort")

    results: list[BulkPreRegisterResultItem] = []
    created = 0
    skipped = 0

    for i, item in enumerate(payload.items):
        seq = payload.naming_start_seq + i
        try:
            identity = item.identity or render_identity(payload.naming_pattern, seq)
        except ValueError as exc:
            results.append(BulkPreRegisterResultItem(mac_address=item.mac_address, identity="", device_id=None, status="error", error=str(exc)))
            continue

        existing = db.query(Device).filter(Device.mac_address == item.mac_address).first()
        if existing:
            results.append(
                BulkPreRegisterResultItem(mac_address=item.mac_address, identity=identity, device_id=existing.id, status="skipped_duplicate")
            )
            skipped += 1
            continue

        device = Device(
            organization_id=org_id,
            placement_id=payload.placement_id,
            identity=identity,
            mac_address=item.mac_address,
            connectivity_mode=payload.connectivity_mode,
            status=DeviceStatus.pending,
        )
        db.add(device)
        db.flush()

        if payload.device_group_id:
            db.add(DeviceGroupMembership(group_id=payload.device_group_id, device_id=device.id))

        results.append(BulkPreRegisterResultItem(mac_address=item.mac_address, identity=identity, device_id=device.id, status="created"))
        created += 1

    db.commit()
    log_action(db, org_id, user.id, "staging.bulk_pre_register", "device", "-", {"created": created, "skipped": skipped})
    return BulkPreRegisterResponse(results=results, created_count=created, skipped_count=skipped)


@router.post("/rollout", response_model=StagingRolloutResponse)
def staging_rollout(
    payload: StagingRolloutRequest,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    """"Alle jetzt ausrollen": stößt für alle ausgewählten (oder alle
    ausstehenden) Geräte der Organisation das Provisioning an. Jedes Gerät
    läuft als eigener Celery-Task parallel im Worker — bei 300 Geräten dauert
    das Gesamt-Rollout dadurch nur so lange wie ein einzelnes Gerät plus
    Warteschlangen-Durchsatz, nicht 300x die Einzeldauer."""
    query = db.query(Device).filter(Device.organization_id == org_id, Device.status == DeviceStatus.pending)
    if payload.device_ids:
        query = query.filter(Device.id.in_(payload.device_ids))
    elif payload.device_group_id:
        member_ids = [
            m.device_id for m in db.query(DeviceGroupMembership).filter(DeviceGroupMembership.group_id == payload.device_group_id)
        ]
        query = query.filter(Device.id.in_(member_ids))

    devices = query.all()

    from app.tasks import provision_device_task

    queued = 0
    skipped_no_ip: list[str] = []

    for device in devices:
        last_event = (
            db.query(DiscoveryEvent)
            .filter(DiscoveryEvent.mac_address == device.mac_address)
            .order_by(DiscoveryEvent.created_at.desc())
            .first()
        )
        ip = last_event.ip_seen if last_event and last_event.ip_seen else device.management_ip
        if not ip:
            skipped_no_ip.append(device.mac_address)
            continue
        provision_device_task.delay(str(device.id), ip)
        queued += 1

    log_action(db, org_id, user.id, "staging.rollout_triggered", "device", "-", {"queued": queued, "skipped_no_ip": len(skipped_no_ip)})
    return StagingRolloutResponse(queued_count=queued, skipped_no_ip=skipped_no_ip)
