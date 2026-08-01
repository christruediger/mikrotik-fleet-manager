import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device, DeviceGroup, DeviceGroupMembership, DeviceStatus
from app.models.firmware import FirmwareVersion, RolloutJob, RolloutJobDevice, RolloutStatus, RolloutType
from app.models.org import OrgRole
from app.schemas.firmware import (
    FirmwareDownloadRequest,
    FirmwareRolloutCreate,
    FirmwareVersionOut,
    RolloutJobOut,
)
from app.services.audit import log_action
from app.services.firmware_service import download_firmware_version

router = APIRouter(prefix="/api/firmware", tags=["firmware"])


@router.get("/versions", response_model=list[FirmwareVersionOut])
def list_versions(db: Session = Depends(get_db)):
    return db.query(FirmwareVersion).all()


@router.post("/versions/download", response_model=FirmwareVersionOut)
def download_version(
    payload: FirmwareDownloadRequest,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    from app.tasks import download_firmware_task

    download_firmware_task.delay(payload.version, payload.channel, payload.architecture)
    return {"id": uuid.uuid4(), "version": payload.version, "channel": payload.channel, "architecture": payload.architecture, "source": "auto_download"}


@router.post("/rollout", response_model=RolloutJobOut)
def create_firmware_rollout(
    payload: FirmwareRolloutCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    firmware = db.get(FirmwareVersion, payload.target_firmware_version_id)
    if not firmware:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Firmware-Version nicht gefunden")

    group_id: uuid.UUID | None = None

    if payload.all_devices:
        # UniFi-artiger "Push auf alle passenden Geräte"-Modus: keine feste
        # Gruppe, stattdessen Filter nach Architektur/aktueller Version.
        query = db.query(Device).filter(Device.organization_id == org_id, Device.status == DeviceStatus.active)
        if payload.architecture_filter:
            query = query.filter(Device.architecture == payload.architecture_filter)
        if payload.only_outdated:
            query = query.filter(Device.routeros_version != firmware.version)
        device_ids = [d.id for d in query.all()]
    else:
        if not payload.device_group_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "device_group_id oder all_devices=true angeben")
        group = db.get(DeviceGroup, payload.device_group_id)
        if not group or group.organization_id != org_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerätegruppe nicht gefunden")
        group_id = group.id
        device_ids = [
            m.device_id for m in db.query(DeviceGroupMembership).filter(DeviceGroupMembership.group_id == group.id)
        ]

    if not device_ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Keine passenden Geräte für diesen Rollout gefunden")

    job = RolloutJob(
        organization_id=org_id,
        device_group_id=group_id,
        job_type=RolloutType.firmware,
        status=RolloutStatus.running,
        target_firmware_version_id=firmware.id,
        canary_count=payload.canary_count,
        canary_wait_seconds=payload.canary_wait_seconds,
        health_check_timeout_seconds=payload.health_check_timeout_seconds,
        created_by_user_id=user.id,
    )
    db.add(job)
    db.flush()

    for i, device_id in enumerate(device_ids):
        db.add(RolloutJobDevice(job_id=job.id, device_id=device_id, wave=1 if i < payload.canary_count else 2))

    db.commit()
    db.refresh(job)

    from app.tasks import run_firmware_rollout

    run_firmware_rollout.delay(str(job.id))

    log_action(db, org_id, user.id, "firmware.rollout_started", "rollout_job", str(job.id), {"device_count": len(device_ids)})
    return job


@router.get("/rollout/{job_id}", response_model=RolloutJobOut)
def get_rollout_status(job_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    job = db.get(RolloutJob, job_id)
    if not job or job.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job nicht gefunden")
    return job


@router.post("/rollout/{job_id}/cancel")
def cancel_rollout(job_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    job = db.get(RolloutJob, job_id)
    if not job or job.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job nicht gefunden")
    if job.status == RolloutStatus.running:
        job.status = RolloutStatus.cancelled
        db.commit()
    return {"ok": True}
