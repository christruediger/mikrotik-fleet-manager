"""Synchronisiert Geräte-Ports und die Port-Nachverfolgung (welcher Client
hängt/hing an welchem Port) aus RouterOS ins Datenmodell. Wird periodisch aus
dem Polling-Task aufgerufen (app/tasks.py :: poll_all_devices)."""

from __future__ import annotations

import datetime

from sqlalchemy.orm import Session

from app.models.device import Device, DevicePort, PortClientObservation
from app.services.device_ops import _client_for


def sync_device_ports(db: Session, device: Device) -> list[DevicePort]:
    """Legt fehlende DevicePort-Zeilen an (nur additiv — wir löschen keine
    Ports, um bestehende VLAN-Zuweisungshistorie nicht zu verwaisen)."""
    client = _client_for(device)
    interfaces = client.list_interfaces()

    existing_by_name = {p.name: p for p in device.ports}
    result = list(device.ports)

    for iface in interfaces:
        name = iface.get("name", "")
        if not name or name in existing_by_name:
            continue
        kind = "wireless" if "wlan" in name or "wifi" in name else ("bridge" if "bridge" in name else "ethernet")
        port = DevicePort(device_id=device.id, name=name, kind=kind, enabled=iface.get("disabled") != "true")
        db.add(port)
        result.append(port)
        existing_by_name[name] = port

    db.flush()
    return result


def sync_port_clients(db: Session, device: Device, ports: list[DevicePort]) -> int:
    """Liest Bridge-Host- und ARP-Tabelle aus und aktualisiert
    PortClientObservation je Port. Gibt die Anzahl aktuell gesehener Clients zurück."""
    client = _client_for(device)
    try:
        bridge_hosts = client.list_bridge_hosts()
        arp_entries = client.list_arp()
    except Exception:
        return 0

    ip_by_mac = {a.get("mac-address", "").upper(): a.get("address", "") for a in arp_entries if a.get("mac-address")}
    port_by_name = {p.name: p for p in ports}
    now = datetime.datetime.utcnow().isoformat()

    seen_observation_ids: set = set()
    seen_count = 0

    for host in bridge_hosts:
        if host.get("local") == "true":
            continue  # das Gerät selbst, kein externer Client
        mac = host.get("mac-address", "").upper()
        port_name = host.get("on-interface") or host.get("interface", "")
        port = port_by_name.get(port_name)
        if not mac or not port:
            continue

        obs = (
            db.query(PortClientObservation)
            .filter(PortClientObservation.port_id == port.id, PortClientObservation.client_mac == mac)
            .first()
        )
        if obs:
            obs.last_seen_at = now
            obs.still_present = True
            obs.client_ip = ip_by_mac.get(mac, obs.client_ip)
        else:
            obs = PortClientObservation(
                port_id=port.id, client_mac=mac, client_ip=ip_by_mac.get(mac),
                first_seen_at=now, last_seen_at=now, still_present=True,
            )
            db.add(obs)
            db.flush()
        seen_observation_ids.add(obs.id)
        seen_count += 1

    # Clients, die diese Runde nicht mehr gesehen wurden, als "abwesend" markieren
    # (Historie bleibt erhalten — daher kein Löschen).
    port_ids = [p.id for p in ports]
    still_marked_present = (
        db.query(PortClientObservation)
        .filter(PortClientObservation.port_id.in_(port_ids), PortClientObservation.still_present.is_(True))
        .all()
    )
    for obs in still_marked_present:
        if obs.id not in seen_observation_ids:
            obs.still_present = False

    return seen_count
