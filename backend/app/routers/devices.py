import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device, DeviceGroup, DeviceGroupMembership, DevicePort, DeviceStatus, PortClientObservation
from app.models.network import VlanAssignment, Vlan
from app.models.org import OrgRole
from app.models.site import Placement
from app.schemas.device import (
    CurrentVlanOut,
    DeviceGroupCreate,
    DeviceGroupMembershipUpdate,
    DeviceGroupOut,
    DeviceOut,
    DevicePortOut,
    DevicePreRegister,
    DeviceUpdate,
    PortClientOut,
    PortVlanAssignRequest,
)
from app.services.audit import log_action
from app.services.vlan_service import assign_single_port_vlan

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.get("", response_model=list[DeviceOut])
def list_devices(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    return db.query(Device).filter(Device.organization_id == org_id).all()


@router.post("/pre-register", response_model=DeviceOut)
def pre_register_device(
    payload: DevicePreRegister,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    placement = db.get(Placement, payload.placement_id)
    if not placement or placement.site.organization_id != org_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiger Einbauort")

    existing = db.query(Device).filter(Device.mac_address == payload.mac_address).first()
    if existing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "MAC-Adresse ist bereits registriert")

    device = Device(
        organization_id=org_id,
        placement_id=payload.placement_id,
        identity=payload.identity,
        mac_address=payload.mac_address,
        connection_method=payload.connection_method,
        connectivity_mode=payload.connectivity_mode,
        notes=payload.notes,
        status=DeviceStatus.pending,
    )
    db.add(device)
    db.flush()

    if payload.device_group_id:
        db.add(DeviceGroupMembership(group_id=payload.device_group_id, device_id=device.id))

    db.commit()
    db.refresh(device)
    log_action(db, org_id, user.id, "device.pre_register", "device", str(device.id), {"mac": device.mac_address})
    return device


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")
    return device


@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(
    device_id: uuid.UUID,
    payload: DeviceUpdate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")

    if payload.identity is not None and payload.identity != device.identity:
        # Namensänderung wird direkt aufs Gerät geschrieben (nicht nur in der DB).
        from app.services.device_ops import push_identity_to_device

        push_identity_to_device(device, payload.identity)
        device.identity = payload.identity

    if payload.placement_id is not None:
        device.placement_id = payload.placement_id
    if payload.notes is not None:
        device.notes = payload.notes

    db.commit()
    db.refresh(device)
    log_action(db, org_id, user.id, "device.update", "device", str(device.id), payload.model_dump(exclude_none=True))
    return device


@router.delete("/{device_id}")
def decommission_device(
    device_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin)),
    db: Session = Depends(get_db),
):
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")
    device.status = DeviceStatus.decommissioned
    db.commit()
    log_action(db, org_id, user.id, "device.decommission", "device", str(device.id), {})
    return {"ok": True}


# --- Device Groups ---

@router.get("/groups/all", response_model=list[DeviceGroupOut])
def list_groups(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    return db.query(DeviceGroup).filter(DeviceGroup.organization_id == org_id).all()


@router.post("/groups", response_model=DeviceGroupOut)
def create_group(
    payload: DeviceGroupCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    group = DeviceGroup(organization_id=org_id, name=payload.name, description=payload.description)
    db.add(group)
    db.commit()
    db.refresh(group)
    return group


@router.put("/groups/{group_id}/members")
def set_group_members(
    group_id: uuid.UUID,
    payload: DeviceGroupMembershipUpdate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    group = db.get(DeviceGroup, group_id)
    if not group or group.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gruppe nicht gefunden")

    db.query(DeviceGroupMembership).filter(DeviceGroupMembership.group_id == group_id).delete()
    for device_id in payload.device_ids:
        db.add(DeviceGroupMembership(group_id=group_id, device_id=device_id))
    db.commit()
    return {"ok": True, "count": len(payload.device_ids)}


# --- Port-Matrix (klick-bunte VLAN-Zuweisung) & Port-Nachverfolgung ---

@router.get("/{device_id}/ports", response_model=list[DevicePortOut])
def list_device_ports(device_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")

    ports = db.query(DevicePort).filter(DevicePort.device_id == device_id).order_by(DevicePort.name).all()
    out: list[DevicePortOut] = []
    for port in ports:
        assignment = (
            db.query(VlanAssignment)
            .filter(VlanAssignment.port_id == port.id, VlanAssignment.active.is_(True))
            .first()
        )
        current_vlan = None
        if assignment:
            vlan = db.get(Vlan, assignment.vlan_id)
            if vlan:
                current_vlan = CurrentVlanOut(
                    vlan_id=vlan.id, vlan_numeric_id=vlan.vlan_id, vlan_name=vlan.name,
                    vlan_color=vlan.color, tag_mode=assignment.tag_mode.value if hasattr(assignment.tag_mode, "value") else assignment.tag_mode,
                )
        out.append(DevicePortOut(id=port.id, name=port.name, kind=port.kind, enabled=port.enabled, current_vlan=current_vlan))
    return out


@router.put("/{device_id}/ports/{port_id}/vlan")
def assign_port_vlan(
    device_id: uuid.UUID,
    port_id: uuid.UUID,
    payload: PortVlanAssignRequest,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    """Klick-bunte VLAN-Zuweisung: setzt sofort live ein VLAN auf einem
    einzelnen Port (im Gegensatz zum Bulk-Rollout in routers/vlans.py)."""
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")
    port = db.get(DevicePort, port_id)
    if not port or port.device_id != device_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Port nicht gefunden")
    vlan = db.get(Vlan, payload.vlan_id)
    if not vlan or vlan.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "VLAN nicht gefunden")

    try:
        assign_single_port_vlan(db, device, port, vlan, payload.tag_mode)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Konnte VLAN nicht auf dem Gerät setzen: {exc}")

    log_action(db, org_id, user.id, "device.port_vlan_assign", "device_port", str(port.id), {"vlan": vlan.vlan_id, "tag_mode": payload.tag_mode})
    return {"ok": True}


@router.get("/{device_id}/ports/{port_id}/clients", response_model=list[PortClientOut])
def get_port_clients(device_id: uuid.UUID, port_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    """Port-Nachverfolgung: aktuelle und historische Clients an diesem Port
    (gespeist aus /interface/bridge/host + /ip/arp beim Polling, siehe port_sync.py)."""
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")
    port = db.get(DevicePort, port_id)
    if not port or port.device_id != device_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Port nicht gefunden")

    return (
        db.query(PortClientObservation)
        .filter(PortClientObservation.port_id == port_id)
        .order_by(PortClientObservation.still_present.desc(), PortClientObservation.last_seen_at.desc())
        .limit(100)
        .all()
    )
