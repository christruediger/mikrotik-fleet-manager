"""MikroTik Neighbor Discovery Protocol (MNDP) — Listener.

MikroTik-Geräte senden im Werkszustand (und optional dauerhaft) periodische
UDP-Broadcasts auf Port 5678, die Winbox/WinBox-Discovery und die
"Neighbors"-Liste im Tool speisen. Das Format ist nicht offiziell dokumentiert,
basiert aber auf öffentlich reverse-engineerten TLV-Strukturen (u. a. genutzt
im Wireshark-Dissector "MikroTik Discovery Protocol"). Die Type-IDs unten
entsprechen diesem Reverse-Engineering-Stand; bei Abweichungen an einem
konkreten RouterOS-Release empfiehlt sich ein Abgleich per Paketmitschnitt
(`tcpdump -i <mgmt-iface> udp port 5678 -X`).

Dieser Listener läuft NICHT im FastAPI-Prozess, sondern als eigener
Celery-Task (`run_mndp_discovery_cycle`, siehe app/tasks.py), der periodisch
für ein paar Sekunden lauscht und gefundene Nachbarn als DiscoveryEvent
persistiert.
"""

from __future__ import annotations

import logging
import socket
import struct
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

MNDP_PORT = 5678

TLV_TYPE_MAC_ADDRESS = 1
TLV_TYPE_IDENTITY = 5
TLV_TYPE_VERSION = 7
TLV_TYPE_PLATFORM = 8
TLV_TYPE_UPTIME = 10
TLV_TYPE_SOFTWARE_ID = 11
TLV_TYPE_BOARD = 12
TLV_TYPE_UNPACK = 14
TLV_TYPE_IPV6_ADDRESS = 15
TLV_TYPE_INTERFACE_NAME = 16
TLV_TYPE_IPV4_ADDRESS = 17


@dataclass
class MndpNeighbor:
    mac_address: str | None = None
    identity: str = ""
    version: str = ""
    platform: str = ""
    board: str = ""
    interface_name: str = ""
    ipv4_address: str | None = None
    raw_types_seen: list[int] = field(default_factory=list)


def _format_mac(raw: bytes) -> str:
    return ":".join(f"{b:02X}" for b in raw)


def parse_mndp_packet(data: bytes) -> MndpNeighbor | None:
    """Parst ein einzelnes MNDP-UDP-Payload in ein MndpNeighbor-Objekt.
    Gibt None zurück, wenn das Paket zu kurz/kein gültiges MNDP-TLV-Set ist."""
    if len(data) < 4:
        return None

    # Die ersten 4 Byte sind Header (2 Byte Typ/Flags, 2 Byte Sequenznummer) — wird ignoriert.
    offset = 4
    neighbor = MndpNeighbor()

    while offset + 4 <= len(data):
        tlv_type, tlv_len = struct.unpack_from(">HH", data, offset)
        offset += 4
        if offset + tlv_len > len(data):
            break
        value = data[offset : offset + tlv_len]
        offset += tlv_len
        neighbor.raw_types_seen.append(tlv_type)

        try:
            if tlv_type == TLV_TYPE_MAC_ADDRESS and tlv_len == 6:
                neighbor.mac_address = _format_mac(value)
            elif tlv_type == TLV_TYPE_IDENTITY:
                neighbor.identity = value.decode("utf-8", errors="replace")
            elif tlv_type == TLV_TYPE_VERSION:
                neighbor.version = value.decode("utf-8", errors="replace")
            elif tlv_type == TLV_TYPE_PLATFORM:
                neighbor.platform = value.decode("utf-8", errors="replace")
            elif tlv_type == TLV_TYPE_BOARD:
                neighbor.board = value.decode("utf-8", errors="replace")
            elif tlv_type == TLV_TYPE_INTERFACE_NAME:
                neighbor.interface_name = value.decode("utf-8", errors="replace")
            elif tlv_type == TLV_TYPE_IPV4_ADDRESS and tlv_len == 4:
                neighbor.ipv4_address = socket.inet_ntoa(value)
        except Exception:  # noqa: BLE001 — einzelnes fehlerhaftes TLV soll das Paket nicht verwerfen
            logger.debug("Konnte TLV Typ %s nicht parsen", tlv_type, exc_info=True)

    if neighbor.mac_address is None:
        return None
    return neighbor


def listen_for_neighbors(timeout_seconds: float = 5.0, bind_addr: str = "0.0.0.0") -> list[MndpNeighbor]:
    """Öffnet einen UDP-Socket, lauscht `timeout_seconds` lang auf Broadcasts und
    gibt alle eindeutig (per MAC) gefundenen Nachbarn zurück. Muss im
    Management-VLAN/-Broadcast-Segment der MikroTik-Geräte laufen."""
    found: dict[str, MndpNeighbor] = {}

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.5)

    try:
        sock.bind((bind_addr, MNDP_PORT))
    except OSError as exc:
        logger.error("Konnte nicht an UDP %s:%s binden (%s) — läuft der Container mit Netzwerkzugriff im Mgmt-VLAN?", bind_addr, MNDP_PORT, exc)
        sock.close()
        return []

    import time

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            data, _addr = sock.recvfrom(2048)
        except socket.timeout:
            continue
        except OSError:
            break
        neighbor = parse_mndp_packet(data)
        if neighbor and neighbor.mac_address:
            found[neighbor.mac_address] = neighbor

    sock.close()
    return list(found.values())


def send_discovery_probe(broadcast_addr: str = "255.255.255.255") -> None:
    """Sendet ein leeres MNDP-Anfragepaket, um Geräte zu einer sofortigen Antwort
    zu bewegen (manche RouterOS-Versionen antworten nur periodisch von selbst,
    ein aktiver Probe beschleunigt die Discovery-Zyklen)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        header = struct.pack(">HH", 0, 0)
        sock.sendto(header, (broadcast_addr, MNDP_PORT))
    except OSError as exc:
        logger.debug("MNDP-Probe konnte nicht gesendet werden: %s", exc)
    finally:
        sock.close()
