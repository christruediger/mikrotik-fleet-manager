"""Verwaltung des zentralen WireGuard-"Dial-Home"-Hubs (siehe ARCHITECTURE.md
Abschnitt 11). Der Hub läuft direkt im `worker`-Container (network_mode: host,
NET_ADMIN-Capability, siehe docker-compose.yml) und wird über die
`wg`/`wg-quick`-CLI angesteuert (Paket `wireguard-tools`, im Backend-Dockerfile
installiert).

Bewusst kein Python-WireGuard-Binding, sondern dünne Subprocess-Wrapper um die
Standard-Tools — das ist genau das, was auf einem Linux-Host sonst auch von
Hand gemacht würde, nur automatisiert und aus der DB synchronisiert.
"""

from __future__ import annotations

import logging
import subprocess

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.device import ConnectivityMode, Device, DeviceStatus

logger = logging.getLogger(__name__)
settings = get_settings()


class WireGuardError(RuntimeError):
    pass


def _run(cmd: list[str], check: bool = True) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise WireGuardError(f"Befehl fehlgeschlagen ({' '.join(cmd)}): {result.stderr.strip()}")
    return result.stdout


def generate_keypair() -> tuple[str, str]:
    """Gibt (private_key, public_key) als Base64-Strings zurück."""
    private_key = _run(["wg", "genkey"]).strip()
    public_key = subprocess.run(["wg", "pubkey"], input=private_key, capture_output=True, text=True).stdout.strip()
    return private_key, public_key


def ensure_hub_interface() -> None:
    """Bringt das wg0-Interface idempotent hoch, falls es noch nicht existiert.
    Wird beim Worker-Start sowie vor jedem Peer-Sync aufgerufen."""
    if not settings.wg_enabled:
        return

    existing = subprocess.run(["ip", "link", "show", settings.wg_interface], capture_output=True, text=True)
    if existing.returncode == 0:
        return  # Interface existiert bereits

    if not settings.wg_server_private_key:
        logger.warning("WG_SERVER_PRIVATE_KEY ist nicht gesetzt — WireGuard-Hub wird nicht gestartet. "
                        "Mit `wg genkey` erzeugen und in .env eintragen.")
        return

    logger.info("Erzeuge WireGuard-Interface %s...", settings.wg_interface)
    _run(["ip", "link", "add", "dev", settings.wg_interface, "type", "wireguard"])
    _run(["ip", "address", "add", f"{settings.wg_hub_address}/{settings.wg_subnet_cidr.split('/')[-1]}", "dev", settings.wg_interface])

    # Privaten Schlüssel nicht als CLI-Argument übergeben (würde in der Prozessliste
    # auftauchen) — stattdessen über stdin mittels `wg setconf` mit einer temporären Datei.
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False) as f:
        f.write(f"[Interface]\nPrivateKey={settings.wg_server_private_key}\nListenPort={settings.wg_listen_port}\n")
        conf_path = f.name
    try:
        _run(["wg", "setconf", settings.wg_interface, conf_path])
    finally:
        import os

        os.unlink(conf_path)

    _run(["ip", "link", "set", "up", "dev", settings.wg_interface])
    logger.info("WireGuard-Hub-Interface %s ist aktiv auf Port %s.", settings.wg_interface, settings.wg_listen_port)


def add_or_update_peer(public_key: str, overlay_ip: str) -> None:
    if not settings.wg_enabled:
        return
    ensure_hub_interface()
    _run([
        "wg", "set", settings.wg_interface,
        "peer", public_key,
        "allow-ips", f"{overlay_ip}/32",
        "persistent-keepalive", str(settings.wg_persistent_keepalive),
    ])


def remove_peer(public_key: str) -> None:
    if not settings.wg_enabled:
        return
    _run(["wg", "set", settings.wg_interface, "peer", public_key, "remove"], check=False)


def get_peer_dump() -> dict[str, dict]:
    """Parst `wg show <if> dump` in {public_key: {endpoint, latest_handshake, transfer_rx, transfer_tx}}."""
    if not settings.wg_enabled:
        return {}
    try:
        output = _run(["wg", "show", settings.wg_interface, "dump"], check=False)
    except WireGuardError:
        return {}

    peers: dict[str, dict] = {}
    for i, line in enumerate(output.strip().splitlines()):
        if i == 0:
            continue  # erste Zeile ist das Interface selbst
        parts = line.split("\t")
        if len(parts) < 8:
            continue
        pubkey, _psk, endpoint, _allowed_ips, latest_handshake, rx, tx, _keepalive = parts[:8]
        peers[pubkey] = {
            "endpoint": endpoint,
            "latest_handshake": int(latest_handshake),
            "transfer_rx": int(rx),
            "transfer_tx": int(tx),
        }
    return peers


def sync_peers_from_db(db: Session) -> int:
    """Stellt sicher, dass für jedes aktive Overlay-Gerät ein Peer auf dem Hub
    existiert. Wird periodisch per Celery-Beat aufgerufen (idempotent) und nach
    jeder Provisionierung/Dekommissionierung."""
    if not settings.wg_enabled:
        return 0
    ensure_hub_interface()

    devices = (
        db.query(Device)
        .filter(
            Device.connectivity_mode == ConnectivityMode.wireguard_overlay,
            Device.wg_public_key.isnot(None),
            Device.status != DeviceStatus.decommissioned,
        )
        .all()
    )
    for device in devices:
        add_or_update_peer(device.wg_public_key, device.wg_overlay_ip)
    return len(devices)


def peer_config_for_device(device_public_ip_hint: str | None = None) -> str:
    """Liefert den [Peer]-Block, der aufs Gerät geschrieben wird (zeigt auf den Hub)."""
    endpoint = settings.wg_public_endpoint or "SET_ME_PUBLIC_ENDPOINT:51820"
    return (
        f"[Peer]\n"
        f"PublicKey={settings.wg_server_public_key}\n"
        f"Endpoint={endpoint}\n"
        f"AllowedIPs={settings.wg_hub_address}/32\n"
        f"PersistentKeepalive={settings.wg_persistent_keepalive}\n"
    )
