"""Provisioning-Service: bringt ein vorregistriertes Gerät (per MAC) vom
Werkszustand in den verwalteten Zustand `active`.

Kombiniert alle vereinbarten Erkennungs-/Rollout-Wege (siehe ARCHITECTURE.md
Abschnitt 4 + 12):
  1. Manuelle Vorregistrierung (Device mit status=pending existiert bereits, siehe
     routers/devices.py :: pre_register_device / bulk_pre_register)
  2. L2-Discovery via MNDP im Staging-Netz (services/mndp.py)
  3. Zero-Touch Boot-Callback übers Internet (routers/discovery.py :: boot_callback)

WICHTIG: Diese Funktion konfiguriert bei Bedarf ein WireGuard-Interface auf
dem Gerät und registriert den Peer auf dem lokalen Hub (`wireguard_hub.py`) —
das setzt NET_ADMIN + `wg`-CLI voraus, die NUR im `worker`-Container verfügbar
sind (network_mode: host, siehe docker-compose.yml). Diese Funktion darf daher
ausschließlich aus Celery-Tasks heraus laufen, NIE direkt aus einem
FastAPI-Request im `backend`-Container (siehe app/tasks.py :: provision_device_task).
"""

from __future__ import annotations

import logging
import secrets

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.device import ConnectivityMode, Device, DeviceSnapshot, DeviceStatus
from app.security import encrypt_secret
from app.services.ip_pool import allocate_overlay_ip
from app.services.routeros_client import DeviceCredentials, RouterOSClient

logger = logging.getLogger(__name__)
settings = get_settings()

# Werksseitige Standard-Zugangsdaten neuer/rückgesetzter MikroTik-Geräte.
FACTORY_USERNAME = "admin"
FACTORY_PASSWORD = ""

WG_INTERFACE_NAME = "wg-hub"


def _setup_wireguard(db: Session, device: Device, managed_client: RouterOSClient) -> None:
    """Richtet das Dial-Home-WireGuard-Interface auf dem Gerät ein und
    registriert den Peer auf dem Hub. Ab hier ist das Gerät auch dann
    erreichbar, wenn es an einem völlig fremden Internetanschluss hängt."""
    from app.services.wireguard_hub import add_or_update_peer, generate_keypair

    private_key, public_key = generate_keypair()
    overlay_ip = allocate_overlay_ip(db)

    endpoint_host, _, endpoint_port = settings.wg_public_endpoint.partition(":")
    if not endpoint_host:
        raise RuntimeError(
            "WG_PUBLIC_ENDPOINT ist nicht konfiguriert — kann kein Dial-Home-Peer einrichten. "
            "In .env setzen (z.B. vpn.meinefirma.de:51820)."
        )

    managed_client.configure_wireguard(
        interface_name=WG_INTERFACE_NAME,
        private_key=private_key,
        overlay_address_cidr=f"{overlay_ip}/{settings.wg_subnet_cidr.split('/')[-1]}",
        hub_public_key=settings.wg_server_public_key,
        hub_endpoint_host=endpoint_host,
        hub_endpoint_port=int(endpoint_port or settings.wg_listen_port),
        hub_allowed_ips=f"{settings.wg_hub_address}/32",
        keepalive_seconds=settings.wg_persistent_keepalive,
    )

    add_or_update_peer(public_key, overlay_ip)

    device.connectivity_mode = ConnectivityMode.wireguard_overlay
    device.wg_public_key = public_key
    device.wg_private_key_encrypted = encrypt_secret(private_key)
    device.wg_overlay_ip = overlay_ip
    # Ab jetzt läuft jeglicher weiterer Zugriff über die Overlay-IP statt der
    # (evtl. nicht mehr erreichbaren, weil hinter fremdem NAT liegenden) lokalen IP.
    device.management_ip = overlay_ip


def try_provision_device(
    db: Session,
    device: Device,
    discovered_ip: str | None,
    setup_wireguard: bool | None = None,
) -> bool:
    """Versucht, ein `pending`-Gerät zu provisionieren. Gibt True bei Erfolg zurück.

    `setup_wireguard`: None = anhand `device.connectivity_mode` entscheiden
    (Default bei Vorregistrierung: wireguard_overlay, siehe DevicePreRegister-Schema);
    explizit True/False überschreibt das für Sonderfälle (z.B. Staging-Netz mit
    dauerhaftem L2-Zugriff, wo WireGuard nicht nötig ist)."""
    if device.status != DeviceStatus.pending:
        logger.info("Gerät %s hat Status %s, überspringe Provisioning", device.mac_address, device.status)
        return False

    ip = discovered_ip or device.management_ip
    if not ip:
        logger.warning("Keine IP für Gerät %s bekannt — MNDP liefert nicht immer eine IP im Werkszustand; "
                        "ggf. ist MAC-Telnet nötig (nicht Teil dieses MVP-Wrappers).", device.mac_address)
        return False

    want_wireguard = setup_wireguard if setup_wireguard is not None else device.connectivity_mode == ConnectivityMode.wireguard_overlay

    device.status = DeviceStatus.provisioning
    db.commit()

    try:
        factory_creds = DeviceCredentials(host=ip, username=FACTORY_USERNAME, password=FACTORY_PASSWORD, use_ssl=False, port=8728)
        client = RouterOSClient(factory_creds)

        # 1. Neues, starkes Passwort setzen und Identity aufs Gerät schreiben.
        new_password = secrets.token_urlsafe(24)
        with client._api() as api:  # noqa: SLF001 — bewusster interner Zugriff für Passwortwechsel
            api(cmd="/user/set", **{"numbers": FACTORY_USERNAME, "password": new_password})
            api(cmd="/system/identity/set", name=device.identity)

        device.encrypted_password = encrypt_secret(new_password)
        device.username = FACTORY_USERNAME
        device.management_ip = ip
        device.port = 8729
        device.connection_method = "api_ssl"

        # 2. Ab jetzt mit neuem Passwort über API-SSL weiterarbeiten, Basisdaten auslesen.
        managed_client = RouterOSClient(
            DeviceCredentials(host=ip, username=FACTORY_USERNAME, password=new_password, use_ssl=True, port=8729)
        )
        resource = managed_client.get_resource_info()
        device.routeros_version = resource.get("version", "")
        device.architecture = resource.get("architecture-name", "")
        board = managed_client.get_routerboard_info()
        device.model = board.get("model", device.model)
        device.serial_number = board.get("serial-number", device.serial_number)

        # 3. Fernzugriff: WireGuard-Dial-Home einrichten (überspringt bei reinem LAN-Betrieb).
        if want_wireguard and settings.wg_enabled:
            _setup_wireguard(db, device, managed_client)
        else:
            device.connectivity_mode = ConnectivityMode.lan_direct

        # 4. Initialen Snapshot für spätere Rollbacks anlegen.
        backup_name = f"provision-{device.mac_address.replace(':', '')}"
        managed_client.create_backup(backup_name)
        export_text = managed_client.export_config()
        db.add(
            DeviceSnapshot(
                device_id=device.id,
                reason="initial_provisioning",
                routeros_version_at_snapshot=device.routeros_version,
                backup_blob_path=f"{backup_name}.backup",
                export_text=export_text,
            )
        )

        device.status = DeviceStatus.active
        db.commit()
        logger.info("Gerät %s (%s) erfolgreich provisioniert (%s).", device.identity, device.mac_address, device.connectivity_mode.value)
        return True

    except Exception:
        logger.exception("Provisioning für Gerät %s fehlgeschlagen", device.mac_address)
        device.status = DeviceStatus.pending
        db.commit()
        return False
