"""Backup & Austauschgeräte-Workflow (RMA): fällt ein Gerät aus, wird das
Ersatzgerät mit dem defekten Gerät verknüpft und bekommt automatisch dessen
letzte bekannte Konfiguration (Identity, Platzierung, Gruppenzugehörigkeit,
VLAN-Zuweisungen) übertragen — kein manuelles Nachkonfigurieren vor Ort
(siehe ARCHITECTURE.md Abschnitt 13)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.device import ConnectivityMode, Device, DeviceGroupMembership, DeviceStatus
from app.models.network import VlanAssignment


def initiate_swap(db: Session, broken_device: Device, replacement_mac: str) -> Device:
    existing = db.query(Device).filter(Device.mac_address == replacement_mac).first()
    if existing:
        raise ValueError(f"MAC-Adresse {replacement_mac} ist bereits registriert")

    # Aktuelle VLAN-Zuweisungen des defekten Geräts einsammeln — Basis für den
    # automatischen Replay, sobald das Ersatzgerät provisioniert ist
    # (siehe app/tasks.py :: provision_device_task).
    vlan_plan: list[dict] = []
    for port in broken_device.ports:
        assignment = (
            db.query(VlanAssignment)
            .filter(VlanAssignment.port_id == port.id, VlanAssignment.active.is_(True))
            .first()
        )
        if assignment:
            vlan_plan.append({
                "port_pattern": port.name,
                "vlan_id": str(assignment.vlan_id),
                "tag_mode": assignment.tag_mode.value if hasattr(assignment.tag_mode, "value") else assignment.tag_mode,
            })

    replacement = Device(
        organization_id=broken_device.organization_id,
        placement_id=broken_device.placement_id,
        identity=broken_device.identity,
        mac_address=replacement_mac,
        connectivity_mode=broken_device.connectivity_mode or ConnectivityMode.wireguard_overlay,
        status=DeviceStatus.pending,
        notes=f"RMA-Ersatz für {broken_device.identity} ({broken_device.mac_address})",
        extra={"rma_replaces_device_id": str(broken_device.id), "rma_vlan_plan": vlan_plan},
    )
    db.add(replacement)
    db.flush()

    # Gruppenzugehörigkeiten 1:1 übernehmen, damit künftige Bulk-Rollouts
    # (Firmware/VLAN) das neue Gerät automatisch mit erfassen.
    memberships = db.query(DeviceGroupMembership).filter(DeviceGroupMembership.device_id == broken_device.id).all()
    for m in memberships:
        db.add(DeviceGroupMembership(group_id=m.group_id, device_id=replacement.id))

    broken_device.status = DeviceStatus.decommissioned
    broken_device.replaced_by_device_id = replacement.id

    db.commit()
    db.refresh(replacement)
    return replacement


def apply_pending_rma_vlan_plan(db: Session, device: Device) -> int:
    """Wird direkt nach erfolgreicher Provisionierung eines RMA-Ersatzgeräts
    aufgerufen (siehe app/tasks.py :: provision_device_task) — spielt die beim
    Swap eingesammelte VLAN-Konfiguration automatisch auf das neue Gerät."""
    plan_items = (device.extra or {}).get("rma_vlan_plan") or []
    if not plan_items:
        return 0

    from app.models.network import Vlan
    from app.services.vlan_service import apply_plan_to_device, compute_plan_for_device

    vlan_ids = {uuid.UUID(item["vlan_id"]) for item in plan_items}
    vlans = db.query(Vlan).filter(Vlan.id.in_(vlan_ids)).all()
    vlan_lookup = {str(v.id): {"vlan_id": v.vlan_id, "name": v.name} for v in vlans}

    changes = compute_plan_for_device(device, plan_items, vlan_lookup)
    apply_plan_to_device(device, changes)
    return len(changes)
