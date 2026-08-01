"""VLAN-Zuweisungslogik: expandiert Port-Muster (z.B. "ether2-ether8") gegen die
tatsächlichen Interfaces eines Geräts und wendet die Zuordnung über die
RouterOS-API an. Wird sowohl für die Dry-Run-Vorschau (reine Diff-Berechnung,
kein Schreibzugriff) als auch für den tatsächlichen Rollout (siehe
app/tasks.py :: run_vlan_rollout) verwendet."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.device_ops import _client_for
from app.models.device import Device


@dataclass
class PlannedVlanChange:
    device_id: str
    port_name: str
    vlan_numeric_id: int
    vlan_name: str
    tag_mode: str


def expand_port_pattern(pattern: str, available_ports: list[str]) -> list[str]:
    """Unterstützt exakte Namen ("ether5"), Kommalisten ("ether1,ether2") und
    einfache Bereiche ("ether2-ether8"), sofern die Ports einem Präfix+Zahl-Schema
    folgen (Standard bei MikroTik: etherN, sfp-sfpplusN, wlanN)."""
    pattern = pattern.strip()
    result: set[str] = set()

    for part in pattern.split(","):
        part = part.strip()
        if not part:
            continue
        range_match = re.match(r"^([a-zA-Z\-]+)(\d+)-\1?(\d+)$", part)
        if "-" in part and range_match:
            prefix, start, end = range_match.group(1), int(range_match.group(2)), int(range_match.group(3))
            for n in range(start, end + 1):
                candidate = f"{prefix}{n}"
                if candidate in available_ports:
                    result.add(candidate)
        elif part in available_ports:
            result.add(part)
        else:
            # Exaktes, aber (noch) nicht bekanntes Port-Muster — wird durchgereicht,
            # damit z.B. neu hinzugefügte Interfaces nicht stillschweigend ignoriert werden.
            result.add(part)

    return sorted(result)


def compute_plan_for_device(device: Device, plan_items: list[dict], vlan_lookup: dict[str, dict]) -> list[PlannedVlanChange]:
    """`vlan_lookup` mappt vlan_id (UUID als str) -> {"vlan_id": int, "name": str}."""
    available_ports = [p.name for p in device.ports] or [f"ether{i}" for i in range(1, 25)]
    changes: list[PlannedVlanChange] = []
    for item in plan_items:
        vlan_info = vlan_lookup[str(item["vlan_id"])]
        for port_name in expand_port_pattern(item["port_pattern"], available_ports):
            changes.append(
                PlannedVlanChange(
                    device_id=str(device.id),
                    port_name=port_name,
                    vlan_numeric_id=vlan_info["vlan_id"],
                    vlan_name=vlan_info["name"],
                    tag_mode=item.get("tag_mode", "tagged"),
                )
            )
    return changes


def apply_plan_to_device(device: Device, changes: list[PlannedVlanChange]) -> None:
    client = _client_for(device)
    for change in changes:
        client.set_vlan_on_port(change.port_name, change.vlan_numeric_id, change.tag_mode)


def assign_single_port_vlan(db, device: Device, port, vlan, tag_mode: str) -> None:
    """Klick-bunte VLAN-Zuweisung: setzt sofort ein einzelnes Port↔VLAN-Mapping
    live über die RouterOS-API und historisiert die vorherige Zuweisung
    (alte VlanAssignment-Zeilen werden auf active=False gesetzt statt gelöscht,
    damit die Änderungshistorie für Audit/Rollback erhalten bleibt)."""
    from app.models.network import VlanAssignment

    client = _client_for(device)
    client.set_vlan_on_port(port.name, vlan.vlan_id, tag_mode)

    db.query(VlanAssignment).filter(VlanAssignment.port_id == port.id, VlanAssignment.active.is_(True)).update(
        {"active": False}
    )
    db.add(VlanAssignment(port_id=port.id, vlan_id=vlan.id, tag_mode=tag_mode, active=True))
    db.commit()
