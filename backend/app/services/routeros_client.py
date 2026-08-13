"""Kapselt die Kommunikation mit einem einzelnen RouterOS-Gerät.

Primärer Kanal: RouterOS-API über librouteros (bevorzugt API-SSL, Port 8729).
Fallback/Dateitransfer: SSH + SFTP über paramiko (für Backup-/.npk-Datei-Handling,
das über die reine API umständlicher ist).

Diese Klasse ist bewusst synchron gehalten — sie wird ausschließlich aus
Celery-Tasks heraus benutzt (nie direkt aus dem async FastAPI-Request-Pfad),
damit langsame/blockierende Netzwerk-Operationen den API-Server nicht blockieren.
"""

from __future__ import annotations

import logging
import ssl
from contextlib import contextmanager
from dataclasses import dataclass

import librouteros
import paramiko
from librouteros.query import Key
from tenacity import retry, stop_after_attempt, wait_fixed

logger = logging.getLogger(__name__)


@dataclass
class DeviceCredentials:
    host: str
    username: str
    password: str
    port: int = 8729
    use_ssl: bool = True
    ssh_port: int = 22


class RouterOSClient:
    def __init__(self, creds: DeviceCredentials):
        self.creds = creds

    @contextmanager
    def _api(self):
        kwargs = dict(host=self.creds.host, username=self.creds.username, password=self.creds.password, port=self.creds.port)
        if self.creds.use_ssl:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE  # Geräte nutzen i.d.R. selbstsignierte Zertifikate
            kwargs["ssl_wrapper"] = ctx.wrap_socket
        connection = librouteros.connect(**kwargs)
        try:
            yield connection
        finally:
            connection.close()

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
    def get_identity(self) -> str:
        with self._api() as api:
            rows = list(api(cmd="/system/identity/print"))
            return rows[0]["name"] if rows else ""

    def set_identity(self, name: str) -> None:
        with self._api() as api:
            api(cmd="/system/identity/set", name=name)

    def get_resource_info(self) -> dict:
        """/system resource print — liefert u.a. RouterOS-Version, Architektur, Board-Name."""
        with self._api() as api:
            rows = list(api(cmd="/system/resource/print"))
            return rows[0] if rows else {}

    def get_routerboard_info(self) -> dict:
        with self._api() as api:
            rows = list(api(cmd="/system/routerboard/print"))
            return rows[0] if rows else {}

    def list_interfaces(self) -> list[dict]:
        with self._api() as api:
            return list(api(cmd="/interface/print"))

    def list_neighbors(self) -> list[dict]:
        """/ip/neighbor/print — kombinierte MNDP/LLDP/CDP-Nachbarschaftsliste,
        die RouterOS selbst pflegt. Ergänzt die aktive MNDP-Discovery des Servers
        (siehe mndp.py) um bereits konfigurierte Geräte."""
        with self._api() as api:
            return list(api(cmd="/ip/neighbor/print"))

    def list_bridge_hosts(self) -> list[dict]:
        """/interface/bridge/host/print — MAC-zu-Port-Zuordnungstabelle der
        Bridge, Basis der Port-Nachverfolgung (welcher Client hängt wo)."""
        with self._api() as api:
            return list(api(cmd="/interface/bridge/host/print"))

    def list_arp(self) -> list[dict]:
        """/ip/arp/print — für die IP-Zuordnung zu den in list_bridge_hosts()
        gesehenen MAC-Adressen."""
        with self._api() as api:
            return list(api(cmd="/ip/arp/print"))

    def set_vlan_on_port(self, port_name: str, vlan_id: int, tag_mode: str, bridge_name: str = "bridge") -> None:
        """Setzt eine VLAN-Zuordnung auf einem Bridge-Port (Standard-MikroTik-VLAN-Filtering-Setup).
        Erwartet, dass `bridge_name` bereits existiert und VLAN-Filtering aktiv ist."""
        with self._api() as api:
            existing = list(
                api(cmd="/interface/bridge/vlan/print", QUERY=[Key("vlan-ids") == str(vlan_id)])
            )
            if tag_mode == "untagged" or tag_mode == "pvid":
                if existing:
                    api(cmd="/interface/bridge/vlan/set", **{".id": existing[0][".id"], "untagged": port_name})
                else:
                    api(cmd="/interface/bridge/vlan/add", bridge=bridge_name, **{"vlan-ids": str(vlan_id), "untagged": port_name})
                if tag_mode == "pvid":
                    api(cmd="/interface/bridge/port/set", **{"numbers": port_name, "pvid": str(vlan_id)})
            else:  # tagged
                if existing:
                    api(cmd="/interface/bridge/vlan/set", **{".id": existing[0][".id"], "tagged": port_name})
                else:
                    api(cmd="/interface/bridge/vlan/add", bridge=bridge_name, **{"vlan-ids": str(vlan_id), "tagged": port_name})

    def create_backup(self, name: str) -> str:
        """Erzeugt ein Binär-Backup auf dem Gerät und gibt den Dateinamen zurück."""
        with self._api() as api:
            api(cmd="/system/backup/save", name=name)
        return f"{name}.backup"

    def export_config(self) -> str:
        """Führt /export aus und gibt das RouterOS-Script als Text zurück."""
        with self._api() as api:
            rows = list(api(cmd="/export"))
            return "\n".join(r.get("ret", "") for r in rows if "ret" in r)

    def configure_wireguard(
        self,
        interface_name: str,
        private_key: str,
        overlay_address_cidr: str,
        hub_public_key: str,
        hub_endpoint_host: str,
        hub_endpoint_port: int,
        hub_allowed_ips: str,
        keepalive_seconds: int,
    ) -> None:
        """Richtet ein WireGuard-Interface fürs Dial-Home zum zentralen Hub ein
        (siehe app/services/wireguard_hub.py). RouterOS 7+ erforderlich."""
        with self._api() as api:
            existing_if = list(api(cmd="/interface/wireguard/print", QUERY=[Key("name") == interface_name]))
            if not existing_if:
                api(cmd="/interface/wireguard/add", name=interface_name, **{"private-key": private_key})
            else:
                api(cmd="/interface/wireguard/set", **{".id": existing_if[0][".id"], "private-key": private_key})

            existing_addr = list(api(cmd="/ip/address/print", QUERY=[Key("interface") == interface_name]))
            if not existing_addr:
                api(cmd="/ip/address/add", address=overlay_address_cidr, interface=interface_name)

            existing_peer = list(
                api(cmd="/interface/wireguard/peers/print", QUERY=[Key("interface") == interface_name])
            )
            peer_kwargs = {
                "interface": interface_name,
                "public-key": hub_public_key,
                "endpoint-address": hub_endpoint_host,
                "endpoint-port": str(hub_endpoint_port),
                "allowed-address": hub_allowed_ips,
                "persistent-keepalive": f"{keepalive_seconds}s",
            }
            if existing_peer:
                api(cmd="/interface/wireguard/peers/set", **{".id": existing_peer[0][".id"], **peer_kwargs})
            else:
                api(cmd="/interface/wireguard/peers/add", **peer_kwargs)

    # --- WLAN (wifiwave2, RouterOS 7) -----------------------------------------------
    # HINWEIS: Die Property-Pfade der wifiwave2-API (/interface/wifi) haben sich
    # zwischen RouterOS-7-Minor-Versionen mehrfach geändert (u.a. Umbenennung von
    # /interface/wifiwave2 zu /interface/wifi, Verschachtelung von
    # configuration./security./channel./datapath.-Properties). Die untenstehenden
    # Property-Namen entsprechen dem Stand RouterOS 7.15/7.16 (stable) — bei
    # abweichenden Versionen vor dem produktiven Rollout einmal gegen ein reales
    # Gerät verifizieren (`/interface/wifi print detail` in der RouterOS-Konsole,
    # ggf. Property-Namen hier anpassen). Betrifft NUR wifiwave2-fähige Geräte
    # (RouterOS 7 mit neueren WLAN-Chipsätzen, z.B. hAP ax) — das alte, legacy
    # `/interface/wireless`-Paket wird hier bewusst nicht unterstützt.

    def list_wifi_radios(self) -> list[dict]:
        """Alle WLAN-Interfaces des Geräts (physische Radios + virtuelle
        Multi-SSID-Interfaces, letztere erkennbar an gesetztem 'master-interface')."""
        with self._api() as api:
            return list(api(cmd="/interface/wifi/print"))

    def configure_wifi_interface(
        self,
        interface_name: str,
        ssid: str,
        security_mode: str,  # open|wpa2_psk|wpa3_psk|wpa2_wpa3_psk
        passphrase: str,
        hidden_ssid: bool,
        client_isolation: bool,
        bridge_name: str = "bridge",
        vlan_id: int | None = None,
        master_interface: str | None = None,
        disabled: bool = False,
    ) -> None:
        """Erstellt/aktualisiert ein WLAN-Interface mit SSID+Security+Datapath.
        `master_interface` gesetzt = virtuelles Multi-SSID-Interface auf einem
        bereits vorhandenen physischen Radio (Mehrfach-SSID pro Band); None =
        physisches Radio wird direkt konfiguriert."""
        auth_types = {
            "open": "",
            "wpa2_psk": "wpa2-psk",
            "wpa3_psk": "wpa3-psk",
            "wpa2_wpa3_psk": "wpa2-psk,wpa3-psk",
        }.get(security_mode, "wpa2-psk")

        set_kwargs: dict[str, str] = {
            "configuration.mode": "ap",
            "configuration.ssid": ssid,
            "configuration.hide-ssid": "yes" if hidden_ssid else "no",
            "security.authentication-types": auth_types,
            "datapath.bridge": bridge_name,
            "datapath.client-isolation": "yes" if client_isolation else "no",
            "disabled": "yes" if disabled else "no",
        }
        if auth_types:
            set_kwargs["security.passphrase"] = passphrase
        if vlan_id:
            set_kwargs["datapath.vlan-id"] = str(vlan_id)

        with self._api() as api:
            existing = list(api(cmd="/interface/wifi/print", QUERY=[Key("name") == interface_name]))
            if existing:
                api(cmd="/interface/wifi/set", **{".id": existing[0][".id"], **set_kwargs})
            else:
                add_kwargs: dict[str, str] = {"name": interface_name, **set_kwargs}
                if master_interface:
                    add_kwargs["master-interface"] = master_interface
                api(cmd="/interface/wifi/add", **add_kwargs)

    def configure_wifi_channel(
        self,
        interface_name: str,
        band: str,  # roher RouterOS-Bandstring, z.B. "5ghz-ax" — abhängig vom Chipsatz
        channel_mhz: int | None,
        width_mhz: int = 20,
        tx_power_dbm: int | None = None,
    ) -> None:
        """Setzt Kanal/Breite/Sendeleistung auf dem PHYSISCHEN Radio-Interface
        (auf virtuellen Multi-SSID-Interfaces wirkungslos/nicht vorgesehen)."""
        set_kwargs: dict[str, str] = {
            "channel.band": band,
            "channel.width": f"{width_mhz}mhz",
            "channel.frequency": str(channel_mhz) if channel_mhz else "auto",
        }
        if tx_power_dbm is not None:
            set_kwargs["channel.tx-power"] = str(tx_power_dbm)

        with self._api() as api:
            existing = list(api(cmd="/interface/wifi/print", QUERY=[Key("name") == interface_name]))
            if not existing:
                raise ValueError(f"WLAN-Interface {interface_name} existiert nicht auf dem Gerät")
            api(cmd="/interface/wifi/set", **{".id": existing[0][".id"], **set_kwargs})

    def disable_wifi_interface(self, interface_name: str) -> None:
        with self._api() as api:
            existing = list(api(cmd="/interface/wifi/print", QUERY=[Key("name") == interface_name]))
            if existing:
                api(cmd="/interface/wifi/set", **{".id": existing[0][".id"], "disabled": "yes"})

    def remove_wifi_interface(self, interface_name: str) -> None:
        """Entfernt ein virtuelles Multi-SSID-Interface komplett (physische
        Radios sollten nie entfernt, nur deaktiviert werden)."""
        with self._api() as api:
            existing = list(api(cmd="/interface/wifi/print", QUERY=[Key("name") == interface_name]))
            if existing:
                api(cmd="/interface/wifi/remove", **{".id": existing[0][".id"]})

    def download_file_via_sftp(self, remote_filename: str, local_path: str) -> None:
        transport = paramiko.Transport((self.creds.host, self.creds.ssh_port))
        try:
            transport.connect(username=self.creds.username, password=self.creds.password)
            sftp = paramiko.SFTPClient.from_transport(transport)
            sftp.get(remote_filename, local_path)
            sftp.close()
        finally:
            transport.close()

    def upload_file_via_sftp(self, local_path: str, remote_filename: str) -> None:
        transport = paramiko.Transport((self.creds.host, self.creds.ssh_port))
        try:
            transport.connect(username=self.creds.username, password=self.creds.password)
            sftp = paramiko.SFTPClient.from_transport(transport)
            sftp.put(local_path, remote_filename)
            sftp.close()
        finally:
            transport.close()

    def upgrade_firmware(self, npk_local_path: str, npk_remote_name: str) -> None:
        """Lädt ein .npk-Paket per SFTP auf das Gerät (RouterOS installiert Pakete im
        Root-Verzeichnis automatisch nach dem nächsten Reboot) und stößt den Reboot an."""
        self.upload_file_via_sftp(npk_local_path, npk_remote_name)
        self.reboot()

    def restore_backup(self, backup_filename: str) -> None:
        """Rollback: lädt ein zuvor erzeugtes Backup und startet neu."""
        with self._api() as api:
            api(cmd="/system/backup/load", name=backup_filename)

    def reboot(self) -> None:
        with self._api() as api:
            api(cmd="/system/reboot")

    def ping(self) -> bool:
        try:
            self.get_identity()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Health-Check fehlgeschlagen für %s: %s", self.creds.host, exc)
            return False
