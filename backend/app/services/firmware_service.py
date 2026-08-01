"""Firmware-Download und Einzelgeräte-Update-Logik (Snapshot -> Upload -> Reboot ->
Health-Check -> ggf. Rollback). Die Wellen-/Canary-Orchestrierung über mehrere
Geräte liegt in app/tasks.py :: run_firmware_rollout, das diese Funktionen pro
Gerät aufruft.

Hinweis zur Download-URL: MikroTik veröffentlicht Pakete unter einem Schema wie
`https://download.mikrotik.com/routeros/<version>/routeros-<arch>-<version>.npk`.
Da MikroTik dieses Schema gelegentlich anpasst, ist die Basis-URL über
`settings.firmware_download_base_url` konfigurierbar; bei Abweichungen genügt
eine Anpassung von `_build_download_url`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.device import Device, DeviceSnapshot
from app.models.firmware import FirmwareVersion
from app.services.device_ops import _client_for

logger = logging.getLogger(__name__)
settings = get_settings()


def _build_download_url(version: str, architecture: str) -> str:
    return f"{settings.firmware_download_base_url}/routeros/{version}/routeros-{architecture}-{version}.npk"


def download_firmware_version(db: Session, version: str, channel: str, architecture: str) -> FirmwareVersion:
    existing = (
        db.query(FirmwareVersion)
        .filter(FirmwareVersion.version == version, FirmwareVersion.architecture == architecture)
        .first()
    )
    if existing and existing.file_path and os.path.exists(existing.file_path):
        return existing

    os.makedirs(settings.firmware_cache_dir, exist_ok=True)
    url = _build_download_url(version, architecture)
    local_path = os.path.join(settings.firmware_cache_dir, f"routeros-{architecture}-{version}.npk")

    logger.info("Lade Firmware herunter: %s", url)
    sha256 = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as response:
        response.raise_for_status()
        with open(local_path, "wb") as f:
            for chunk in response.iter_bytes():
                f.write(chunk)
                sha256.update(chunk)

    record = existing or FirmwareVersion(version=version, channel=channel, architecture=architecture, source="auto_download")
    record.file_path = local_path
    record.sha256 = sha256.hexdigest()
    if not existing:
        db.add(record)
    db.commit()
    db.refresh(record)
    return record


def register_manual_upload(db: Session, version: str, channel: str, architecture: str, local_path: str) -> FirmwareVersion:
    sha256 = hashlib.sha256()
    with open(local_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    record = FirmwareVersion(
        version=version, channel=channel, architecture=architecture,
        file_path=local_path, sha256=sha256.hexdigest(), source="manual_upload",
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def snapshot_device(db: Session, device: Device, reason: str) -> DeviceSnapshot:
    client = _client_for(device)
    backup_name = f"{reason}-{int(time.time())}-{device.mac_address.replace(':', '')}"
    client.create_backup(backup_name)
    export_text = client.export_config()
    snap = DeviceSnapshot(
        device_id=device.id,
        reason=reason,
        routeros_version_at_snapshot=device.routeros_version,
        backup_blob_path=f"{backup_name}.backup",
        export_text=export_text,
    )
    db.add(snap)
    db.commit()
    db.refresh(snap)
    return snap


def upgrade_device_firmware(device: Device, firmware: FirmwareVersion) -> None:
    client = _client_for(device)
    remote_name = os.path.basename(firmware.file_path)
    client.upgrade_firmware(firmware.file_path, remote_name)


def wait_for_device_healthy(device: Device, timeout_seconds: int, poll_interval: int = 10) -> bool:
    client = _client_for(device)
    deadline = time.monotonic() + timeout_seconds
    # Erstes Zeitfenster überspringen, da das Gerät gerade rebootet.
    time.sleep(min(30, timeout_seconds))
    while time.monotonic() < deadline:
        if client.ping():
            return True
        time.sleep(poll_interval)
    return False


def rollback_device(device: Device, snapshot: DeviceSnapshot) -> bool:
    client = _client_for(device)
    try:
        client.restore_backup(snapshot.backup_blob_path.removesuffix(".backup"))
        return True
    except Exception:
        logger.exception("Rollback für Gerät %s fehlgeschlagen", device.identity)
        return False
