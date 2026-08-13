"""Celery-Tasks: alles, was potenziell lange dauert oder periodisch laufen soll
(Polling, Discovery, Firmware-Rollout, VLAN-Rollout, Topology-Refresh). Läuft
in einem separaten Worker-Container, nie im FastAPI-Request-Pfad."""

from __future__ import annotations

import datetime
import logging
import time
import uuid

from app.celery_app import celery_app
from app.database import SessionLocal
from app.models.device import Device, DeviceStatus, DiscoveryEvent
from app.models.firmware import RolloutDeviceStatus, RolloutJob, RolloutJobDevice, RolloutStatus
from app.services.device_ops import _client_for
from app.services.firmware_service import (
    download_firmware_version,
    rollback_device,
    snapshot_device,
    upgrade_device_firmware,
    wait_for_device_healthy,
)
from app.services.mndp import listen_for_neighbors, send_discovery_probe
from app.services.provisioning import try_provision_device
from app.services.topology_service import refresh_topology_for_org
from app.services.vlan_service import apply_plan_to_device, compute_plan_for_device

logger = logging.getLogger(__name__)


@celery_app.task
def poll_all_devices() -> int:
    """Regelmäßiger Health-Check aller aktiven Geräte -> Status/last_seen_at.
    Synchronisiert nebenbei Ports und Port-Nachverfolgung (siehe port_sync.py)
    für die klick-bunte VLAN-Zuweisung und die Port-Historie im Frontend."""
    from app.services.port_sync import sync_device_ports, sync_port_clients

    db = SessionLocal()
    checked = 0
    try:
        devices = db.query(Device).filter(Device.status.in_([DeviceStatus.active, DeviceStatus.degraded, DeviceStatus.offline])).all()
        for device in devices:
            try:
                healthy = _client_for(device).ping()
            except Exception:
                healthy = False
            device.status = DeviceStatus.active if healthy else DeviceStatus.offline
            if healthy:
                device.last_seen_at = datetime.datetime.utcnow().isoformat()
                try:
                    ports = sync_device_ports(db, device)
                    sync_port_clients(db, device, ports)
                except Exception:
                    logger.exception("Port-Sync für Gerät %s fehlgeschlagen", device.identity)
            checked += 1
            db.commit()
    finally:
        db.close()
    return checked


@celery_app.task
def run_mndp_discovery_cycle() -> int:
    """Aktiver MNDP-Discovery-Zyklus: sendet einen Probe, lauscht kurz und
    matched Treffer gegen `pending`-Geräte, um Provisioning anzustoßen."""
    send_discovery_probe()
    neighbors = listen_for_neighbors(timeout_seconds=4.0)

    db = SessionLocal()
    matched = 0
    try:
        for n in neighbors:
            device = db.query(Device).filter(Device.mac_address == n.mac_address).first()
            db.add(
                DiscoveryEvent(
                    mac_address=n.mac_address,
                    source="mndp",
                    identity_seen=n.identity,
                    ip_seen=n.ipv4_address or "",
                    platform_seen=n.platform,
                    matched_device_id=device.id if device else None,
                )
            )
            db.commit()
            if device and device.status == DeviceStatus.pending:
                if try_provision_device(db, device, discovered_ip=n.ipv4_address):
                    matched += 1
    finally:
        db.close()
    return matched


@celery_app.task
def provision_device_task(device_id: str, discovered_ip: str | None) -> bool:
    """Einzelgerät-Provisioning, ausgelöst von routers/discovery.py (Boot-Callback,
    manueller Retry) oder von der Staging/Rollout-Manager-Bulk-Aktion. Läuft
    bewusst als eigener Task (statt synchron im API-Request), weil das
    WireGuard-Setup NET_ADMIN im worker-Container voraussetzt (siehe
    provisioning.py-Docstring) und weil ein einzelnes Gerät bis zu einer Minute
    für Backup/Export brauchen kann — das soll den API-Request nicht blockieren."""
    db = SessionLocal()
    try:
        device = db.get(Device, uuid.UUID(device_id))
        if not device:
            logger.error("provision_device_task: Gerät %s nicht gefunden", device_id)
            return False

        ok = try_provision_device(db, device, discovered_ip=discovered_ip)

        # RMA-Ersatzgerät? Dann die beim Swap eingesammelte VLAN-Konfiguration
        # automatisch replayen (siehe app/services/rma_service.py).
        if ok and (device.extra or {}).get("rma_vlan_plan"):
            from app.services.port_sync import sync_device_ports
            from app.services.rma_service import apply_pending_rma_vlan_plan

            try:
                sync_device_ports(db, device)
                applied = apply_pending_rma_vlan_plan(db, device)
                logger.info("RMA-VLAN-Plan für %s angewendet (%s Änderungen).", device.identity, applied)
            except Exception:
                logger.exception("RMA-VLAN-Plan für %s konnte nicht angewendet werden", device.identity)

        return ok
    finally:
        db.close()


@celery_app.task
def sync_wireguard_peers() -> int:
    """Periodischer Abgleich: stellt sicher, dass für jedes Overlay-Gerät ein
    Peer auf dem Hub existiert (z.B. nach einem Worker-Neustart) und aktualisiert
    `wg_last_handshake_at` je Gerät für die Konnektivitäts-Anzeige im Frontend."""
    from app.services.wireguard_hub import get_peer_dump, sync_peers_from_db

    db = SessionLocal()
    try:
        count = sync_peers_from_db(db)
        dump = get_peer_dump()
        devices = db.query(Device).filter(Device.wg_public_key.isnot(None)).all()
        for device in devices:
            peer = dump.get(device.wg_public_key)
            if peer and peer["latest_handshake"] > 0:
                device.wg_last_handshake_at = datetime.datetime.utcfromtimestamp(peer["latest_handshake"]).isoformat()
        db.commit()
        return count
    finally:
        db.close()


@celery_app.task
def download_firmware_task(version: str, channel: str, architecture: str) -> str:
    db = SessionLocal()
    try:
        record = download_firmware_version(db, version, channel, architecture)
        return str(record.id)
    finally:
        db.close()


@celery_app.task
def refresh_topology_task(org_id: str) -> int:
    db = SessionLocal()
    try:
        return refresh_topology_for_org(db, uuid.UUID(org_id))
    finally:
        db.close()


def _run_waved_rollout(job_id: str, apply_fn, snapshot_reason: str) -> None:
    """Gemeinsame Wellen-/Canary-Logik für Firmware- und VLAN-Rollouts:
    1. Welle 1 (Canary) anwenden, Snapshot vorher, Health-Check danach.
    2. Schlägt ein Gerät in Welle 1 fehl -> Rollback dieses Geräts, Job pausiert,
       Welle 2 wird NICHT gestartet.
    3. Erst nach Wartezeit + erfolgreicher Welle 1 wird Welle 2 (Rest) ausgerollt.
    `apply_fn(device) -> None` führt die eigentliche Änderung aus (Firmware-Upgrade
    oder VLAN-Plan-Anwendung) und wirft bei Fehlern eine Exception.
    """
    db = SessionLocal()
    try:
        job = db.get(RolloutJob, uuid.UUID(job_id))
        if not job:
            logger.error("Rollout-Job %s nicht gefunden", job_id)
            return

        job_devices = db.query(RolloutJobDevice).filter(RolloutJobDevice.job_id == job.id).order_by(RolloutJobDevice.wave).all()
        waves = sorted({jd.wave for jd in job_devices})

        for wave in waves:
            if job.status == RolloutStatus.cancelled:
                return

            wave_devices = [jd for jd in job_devices if jd.wave == wave]
            wave_failed = False

            for jd in wave_devices:
                device = db.get(Device, jd.device_id)
                if not device:
                    jd.status = RolloutDeviceStatus.skipped
                    db.commit()
                    continue

                jd.status = RolloutDeviceStatus.snapshotting
                db.commit()
                snapshot = None
                try:
                    snapshot = snapshot_device(db, device, snapshot_reason)
                    jd.snapshot_id = snapshot.id

                    jd.status = RolloutDeviceStatus.applying
                    db.commit()
                    apply_fn(device)

                    jd.status = RolloutDeviceStatus.health_check
                    db.commit()
                    healthy = wait_for_device_healthy(device, job.health_check_timeout_seconds)

                    if healthy:
                        jd.status = RolloutDeviceStatus.success
                        db.commit()
                    else:
                        raise RuntimeError("Health-Check nach Änderung fehlgeschlagen")

                except Exception as exc:  # noqa: BLE001
                    logger.exception("Rollout fehlgeschlagen für Gerät %s, starte Rollback", device.identity)
                    jd.error_message = str(exc)
                    rolled_back = rollback_device(device, snapshot) if snapshot is not None else False
                    jd.status = RolloutDeviceStatus.rolled_back if rolled_back else RolloutDeviceStatus.failed
                    db.commit()
                    wave_failed = True

            if wave_failed:
                job.status = RolloutStatus.paused_on_failure
                db.commit()
                return

            if wave != waves[-1]:
                time.sleep(job.canary_wait_seconds)

        job.status = RolloutStatus.completed
        db.commit()
    finally:
        db.close()


@celery_app.task
def run_firmware_rollout(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(RolloutJob, uuid.UUID(job_id))
        from app.models.firmware import FirmwareVersion

        firmware = db.get(FirmwareVersion, job.target_firmware_version_id)
    finally:
        db.close()

    def apply(device: Device) -> None:
        upgrade_device_firmware(device, firmware)

    _run_waved_rollout(job_id, apply, snapshot_reason="pre_firmware_update")


@celery_app.task
def run_vlan_rollout(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(RolloutJob, uuid.UUID(job_id))
        plan_items = job.vlan_change_plan.get("plan", [])
        # vlan_id liegt im gespeicherten JSON-Plan als String vor (siehe
        # routers/vlans.py :: model_dump(mode="json")) — für die Query muss
        # daraus wieder ein echtes UUID-Objekt werden.
        vlan_ids = {uuid.UUID(item["vlan_id"]) for item in plan_items}
        from app.models.network import Vlan

        vlans = db.query(Vlan).filter(Vlan.id.in_(vlan_ids)).all()
        vlan_lookup = {str(v.id): {"vlan_id": v.vlan_id, "name": v.name} for v in vlans}
    finally:
        db.close()

    def apply(device: Device) -> None:
        changes = compute_plan_for_device(device, plan_items, vlan_lookup)
        apply_plan_to_device(device, changes)

    _run_waved_rollout(job_id, apply, snapshot_reason="pre_vlan_change")


@celery_app.task
def push_wifi_config_task(device_id: str) -> list[str]:
    """Konfiguriert SSIDs/Kanäle eines APs live über die RouterOS-API (siehe
    app/services/wifi_service.py). Läuft wie jede RouterOS-Schreiboperation
    ausschließlich im worker-Container, nie synchron im API-Prozess."""
    from app.services.wifi_service import push_wifi_config_to_device

    db = SessionLocal()
    try:
        device = db.get(Device, uuid.UUID(device_id))
        if not device:
            return ["Gerät nicht gefunden"]
        return push_wifi_config_to_device(db, device)
    finally:
        db.close()
