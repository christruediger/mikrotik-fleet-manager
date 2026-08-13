"""WLAN-Verwaltung: SSID-Konfigurations-Push auf APs (direkte Einzelkonfiguration
je Gerät, kein CAPsMAN — siehe ARCHITECTURE.md) und eine einfache
abstandsbasierte Kanalplanung auf Basis der Grundriss-Pin-Positionen.

Der Push läuft — wie Provisioning und VLAN-Rollout — ausschließlich als
Celery-Task (siehe app/tasks.py :: push_wifi_config_task), nie synchron im
API-Prozess."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.device import Device
from app.models.network import Vlan
from app.models.site import Placement
from app.models.wifi import ApMapPosition, ApRadioConfig, ApSsidAssignment, SiteWifiSettings, WifiBand, WifiNetwork
from app.security import decrypt_secret
from app.services.device_ops import _client_for

# Zwei Radios gelten als "nah beieinander" (potenziell interferierend), wenn ihr
# Pixel-Abstand auf dem Grundriss unter diesem Schwellwert liegt. Bewusst kein
# echtes Meter-Maß (Grundrisse sind nicht kalibriert) — grobe Heuristik, die für
# typische Büro-/Gebäude-Grundrisse brauchbare Ergebnisse liefert.
NEARBY_PIXEL_THRESHOLD = 150.0


def push_wifi_config_to_device(db: Session, device: Device) -> list[str]:
    """Konfiguriert alle aktiven Radios + zugewiesenen SSIDs eines Geräts live
    über die RouterOS-API. Gibt eine Liste von Fehlermeldungen zurück (leer =
    alles ok); ein Fehler auf einem Radio bricht die anderen nicht ab."""
    client = _client_for(device)
    all_errors: list[str] = []

    radios = db.query(ApRadioConfig).filter(ApRadioConfig.device_id == device.id, ApRadioConfig.enabled.is_(True)).all()
    assignments = (
        db.query(ApSsidAssignment)
        .join(WifiNetwork, ApSsidAssignment.wifi_network_id == WifiNetwork.id)
        .filter(ApSsidAssignment.device_id == device.id, WifiNetwork.enabled.is_(True))
        .all()
    )

    for radio in radios:
        radio_errors: list[str] = []
        if not radio.radio_interface_name:
            radio_errors.append("Kein RouterOS-Interface-Name hinterlegt (radio_interface_name) — übersprungen.")
            all_errors.extend(radio_errors)
            radio.last_push_error = "; ".join(radio_errors)
            continue

        try:
            client.configure_wifi_channel(
                interface_name=radio.radio_interface_name,
                band=radio.channel_band_string or radio.band.value,
                channel_mhz=radio.channel,
                width_mhz=radio.channel_width_mhz,
                tx_power_dbm=radio.tx_power_dbm,
            )
        except Exception as exc:  # noqa: BLE001
            radio_errors.append(f"Kanal-Konfiguration fehlgeschlagen: {exc}")

        matching_networks = [
            a.wifi_network for a in assignments if a.wifi_network.band in (WifiBand.both, radio.band)
        ]
        for idx, network in enumerate(matching_networks):
            interface_name = radio.radio_interface_name if idx == 0 else f"{radio.radio_interface_name}-vap{idx}"
            master = None if idx == 0 else radio.radio_interface_name
            try:
                client.configure_wifi_interface(
                    interface_name=interface_name,
                    ssid=network.ssid,
                    security_mode=network.security_mode.value,
                    passphrase=decrypt_secret(network.passphrase_encrypted) if network.passphrase_encrypted else "",
                    hidden_ssid=network.hidden_ssid,
                    client_isolation=network.client_isolation,
                    vlan_id=_vlan_numeric(db, network.vlan_id),
                    master_interface=master,
                )
            except Exception as exc:  # noqa: BLE001
                radio_errors.append(f"SSID '{network.ssid}' auf {interface_name} fehlgeschlagen: {exc}")

        radio.last_pushed_at = datetime.now(timezone.utc).isoformat()
        radio.last_push_error = "; ".join(radio_errors)
        all_errors.extend(radio_errors)

    db.commit()
    return all_errors


def _vlan_numeric(db: Session, vlan_uuid) -> int | None:
    if not vlan_uuid:
        return None
    vlan = db.get(Vlan, vlan_uuid)
    return vlan.vlan_id if vlan else None


# --- Kanalplanung -------------------------------------------------------------


@dataclass
class ChannelAssignment:
    device_id: str
    band: str
    channel: int


def _distance(a: ApMapPosition, b: ApMapPosition) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def plan_channels_for_site(db: Session, site_id) -> list[ChannelAssignment]:
    """Greedy-Kanalplanung: APs werden nach Anzahl 'naher' Nachbarn absteigend
    sortiert und bekommen jeweils den ersten Kanal aus dem Standort-Kanal-Pool,
    der bei keinem bereits zugewiesenen nahen Nachbarn verwendet wird. Kein
    vollständiger Graph-Färbungs-Optimierer, aber ohne Kalibrierung/Scan-Daten
    ein vernünftiger Kompromiss. Nur Geräte mit einer Grundriss-Position werden
    berücksichtigt — ohne Position gibt es keine Abstandsinformation."""
    settings = db.query(SiteWifiSettings).filter(SiteWifiSettings.site_id == site_id).first()
    pool_2g = list(settings.channel_pool_2ghz) if settings else [1, 6, 11]
    pool_5g = list(settings.channel_pool_5ghz) if settings else [36, 40, 44, 48]

    site_device_ids = [
        d.id for d in db.query(Device).join(Placement, Device.placement_id == Placement.id).filter(Placement.site_id == site_id)
    ]
    if not site_device_ids:
        return []

    assignments: list[ChannelAssignment] = []

    for band, pool in ((WifiBand.band_2ghz, pool_2g), (WifiBand.band_5ghz, pool_5g)):
        if not pool:
            continue
        radios = (
            db.query(ApRadioConfig)
            .filter(
                ApRadioConfig.band == band,
                ApRadioConfig.enabled.is_(True),
                ApRadioConfig.device_id.in_(site_device_ids),
            )
            .all()
        )
        if not radios:
            continue

        positions = {
            p.device_id: p
            for p in db.query(ApMapPosition).filter(ApMapPosition.device_id.in_([r.device_id for r in radios]))
        }
        placed = [r for r in radios if r.device_id in positions]
        if not placed:
            continue

        placed.sort(
            key=lambda r: -sum(
                1
                for o in placed
                if o.device_id != r.device_id
                and _distance(positions[r.device_id], positions[o.device_id]) < NEARBY_PIXEL_THRESHOLD
            )
        )

        chosen: dict = {}
        for radio in placed:
            neighbor_channels = {
                chosen[o.device_id]
                for o in placed
                if o.device_id in chosen
                and _distance(positions[radio.device_id], positions[o.device_id]) < NEARBY_PIXEL_THRESHOLD
            }
            candidates = [c for c in pool if c not in neighbor_channels] or pool
            channel = candidates[0]
            chosen[radio.device_id] = channel
            radio.channel = channel
            assignments.append(ChannelAssignment(device_id=str(radio.device_id), band=band.value, channel=channel))

    db.commit()
    return assignments
