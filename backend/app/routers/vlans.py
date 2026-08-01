import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device, DeviceGroup, DeviceGroupMembership
from app.models.firmware import RolloutJob, RolloutJobDevice, RolloutStatus, RolloutType
from app.models.network import Vlan
from app.models.org import OrgRole
from app.schemas.network import VlanCreate, VlanOut, VlanRolloutCreate
from app.services.audit import log_action
from app.services.vlan_service import compute_plan_for_device

router = APIRouter(prefix="/api/vlans", tags=["vlans"])


@router.get("", response_model=list[VlanOut])
def list_vlans(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    return db.query(Vlan).filter(Vlan.organization_id == org_id).all()


@router.post("", response_model=VlanOut)
def create_vlan(
    payload: VlanCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    vlan = Vlan(organization_id=org_id, **payload.model_dump())
    db.add(vlan)
    db.commit()
    db.refresh(vlan)
    return vlan


class VlanChangePreview(BaseModel):
    device_id: uuid.UUID
    device_identity: str
    port_name: str
    vlan_name: str
    vlan_numeric_id: int
    tag_mode: str


@router.post("/rollout", response_model=list[VlanChangePreview] | dict)
def rollout_vlan_plan(
    payload: VlanRolloutCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    group = db.get(DeviceGroup, payload.device_group_id)
    if not group or group.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerätegruppe nicht gefunden")

    device_ids = [
        m.device_id for m in db.query(DeviceGroupMembership).filter(DeviceGroupMembership.group_id == group.id)
    ]
    devices = db.query(Device).filter(Device.id.in_(device_ids)).all()

    vlan_ids = {item.vlan_id for item in payload.plan}  # echte UUID-Objekte für die Query
    vlans = db.query(Vlan).filter(Vlan.id.in_(vlan_ids)).all()
    vlan_lookup = {str(v.id): {"vlan_id": v.vlan_id, "name": v.name} for v in vlans}
    if len(vlan_lookup) != len(vlan_ids):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ein oder mehrere VLANs im Plan wurden nicht gefunden")

    # mode="json" wandelt UUIDs in Strings, damit der Plan verlustfrei in der
    # JSON-Spalte `RolloutJob.vlan_change_plan` gespeichert werden kann.
    plan_items = [item.model_dump(mode="json") for item in payload.plan]

    preview: list[VlanChangePreview] = []
    for device in devices:
        for change in compute_plan_for_device(device, plan_items, vlan_lookup):
            preview.append(
                VlanChangePreview(
                    device_id=device.id,
                    device_identity=device.identity,
                    port_name=change.port_name,
                    vlan_name=change.vlan_name,
                    vlan_numeric_id=change.vlan_numeric_id,
                    tag_mode=change.tag_mode,
                )
            )

    if payload.dry_run:
        return preview

    # Echter Rollout: als RolloutJob persistieren und per Celery-Task ausführen
    # (Canary-Strategie + automatischer Rollback bei Fehlschlag, siehe app/tasks.py).
    job = RolloutJob(
        organization_id=org_id,
        device_group_id=group.id,
        job_type=RolloutType.vlan_config,
        status=RolloutStatus.running,
        vlan_change_plan={"plan": plan_items},
        canary_count=payload.canary_count,
        canary_wait_seconds=payload.canary_wait_seconds,
        created_by_user_id=user.id,
    )
    db.add(job)
    db.flush()

    for i, device in enumerate(devices):
        db.add(RolloutJobDevice(job_id=job.id, device_id=device.id, wave=1 if i < payload.canary_count else 2))

    db.commit()
    db.refresh(job)

    from app.tasks import run_vlan_rollout

    run_vlan_rollout.delay(str(job.id))

    log_action(db, org_id, user.id, "vlan.rollout_started", "rollout_job", str(job.id), {"device_count": len(devices)})
    return {"job_id": str(job.id), "device_count": len(devices)}
