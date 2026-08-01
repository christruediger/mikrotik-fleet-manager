"""Baut die Topology-Map aus der RouterOS-eigenen Nachbarschaftstabelle
(/ip/neighbor/print, kombiniert MNDP/LLDP/CDP) für alle aktiven Geräte einer
Organisation. Ergänzt/aktualisiert TopologyLink-Einträge; manuell fixierte
Links (`manually_fixed=True`) werden nicht automatisch überschrieben."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from app.models.device import Device, DeviceStatus
from app.models.network import TopologyLink
from app.services.device_ops import _client_for

logger = logging.getLogger(__name__)


def refresh_topology_for_org(db: Session, org_id: uuid.UUID) -> int:
    devices = db.query(Device).filter(Device.organization_id == org_id, Device.status == DeviceStatus.active).all()
    mac_to_device = {d.mac_address: d for d in devices}

    seen_pairs: set[tuple[str, str]] = set()
    links_created = 0

    for device in devices:
        try:
            neighbors = _client_for(device).list_neighbors()
        except Exception:
            logger.warning("Nachbarschafts-Abfrage für %s fehlgeschlagen, überspringe", device.identity, exc_info=True)
            continue

        for n in neighbors:
            neighbor_mac = (n.get("mac-address") or "").upper()
            other_device = mac_to_device.get(neighbor_mac)
            if not other_device or other_device.id == device.id:
                continue

            pair_key = tuple(sorted([str(device.id), str(other_device.id)]))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            existing = (
                db.query(TopologyLink)
                .filter(
                    TopologyLink.organization_id == org_id,
                    TopologyLink.device_a_id.in_([device.id, other_device.id]),
                    TopologyLink.device_b_id.in_([device.id, other_device.id]),
                )
                .first()
            )
            if existing:
                if not existing.manually_fixed:
                    existing.device_a_port = n.get("interface", "")
                    existing.source = "lldp" if n.get("identity") else "mndp"
                continue

            db.add(
                TopologyLink(
                    organization_id=org_id,
                    device_a_id=device.id,
                    device_a_port=n.get("interface", ""),
                    device_b_id=other_device.id,
                    device_b_port="",
                    source="lldp" if n.get("identity") else "mndp",
                )
            )
            links_created += 1

    db.commit()
    return links_created
