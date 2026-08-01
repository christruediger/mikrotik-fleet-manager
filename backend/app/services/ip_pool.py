"""Einfache, sequenzielle IP-Zuteilung aus dem WireGuard-Overlay-Subnetz.
Kein externer IPAM nötig — für die Größenordnung (hunderte bis wenige tausend
Geräte) reicht ein Scan der bereits vergebenen Adressen in der DB völlig aus."""

from __future__ import annotations

import ipaddress

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.device import Device

settings = get_settings()


def allocate_overlay_ip(db: Session) -> str:
    network = ipaddress.ip_network(settings.wg_subnet_cidr)
    hub_ip = ipaddress.ip_address(settings.wg_hub_address)

    used = {
        ipaddress.ip_address(ip)
        for (ip,) in db.query(Device.wg_overlay_ip).filter(Device.wg_overlay_ip.isnot(None))
    }
    used.add(hub_ip)

    for candidate in network.hosts():
        if candidate not in used:
            return str(candidate)

    raise RuntimeError(f"Overlay-Subnetz {settings.wg_subnet_cidr} ist erschöpft — keine freie IP mehr verfügbar.")
