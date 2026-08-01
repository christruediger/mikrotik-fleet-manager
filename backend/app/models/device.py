import enum
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class DeviceStatus(str, enum.Enum):
    pending = "pending"          # vorregistriert, wartet auf Discovery
    provisioning = "provisioning"
    active = "active"
    offline = "offline"
    degraded = "degraded"
    decommissioned = "decommissioned"


class ConnectionMethod(str, enum.Enum):
    api_ssl = "api_ssl"
    api = "api"
    ssh = "ssh"


class ConnectivityMode(str, enum.Enum):
    lan_direct = "lan_direct"           # klassisch: Server und Gerät im selben L2-Segment
    wireguard_overlay = "wireguard_overlay"  # Fernzugriff über den VPN-Hub (siehe wireguard_hub.py)


class Device(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "devices"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    placement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("placements.id"))

    identity: Mapped[str] = mapped_column(String(255), nullable=False)  # RouterOS "/system identity"
    mac_address: Mapped[str] = mapped_column(String(17), unique=True, nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(100), default="")
    serial_number: Mapped[str] = mapped_column(String(100), default="")
    routeros_version: Mapped[str] = mapped_column(String(50), default="")
    architecture: Mapped[str] = mapped_column(String(50), default="")  # arm, mipsbe, tile, x86 ...

    management_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    connection_method: Mapped[ConnectionMethod] = mapped_column(Enum(ConnectionMethod), default=ConnectionMethod.api_ssl)
    port: Mapped[int] = mapped_column(default=8729)
    username: Mapped[str] = mapped_column(String(100), default="admin")
    encrypted_password: Mapped[str] = mapped_column(Text, default="")  # Fernet-verschlüsselt, siehe security.py

    # Fernzugriff über WireGuard-Overlay (siehe app/services/wireguard_hub.py)
    connectivity_mode: Mapped[ConnectivityMode] = mapped_column(Enum(ConnectivityMode), default=ConnectivityMode.lan_direct)
    wg_public_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    wg_private_key_encrypted: Mapped[str] = mapped_column(Text, default="")  # Fernet-verschlüsselt
    wg_overlay_ip: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    wg_last_handshake_at: Mapped[str | None] = mapped_column(String(64), nullable=True)

    status: Mapped[DeviceStatus] = mapped_column(Enum(DeviceStatus), default=DeviceStatus.pending)
    last_seen_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)  # z.B. rohe /system resource Daten

    replaced_by_device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"), nullable=True)

    placement: Mapped["Placement"] = relationship(back_populates="devices")  # noqa: F821
    ports: Mapped[list["DevicePort"]] = relationship(back_populates="device", cascade="all, delete-orphan")
    group_memberships: Mapped[list["DeviceGroupMembership"]] = relationship(back_populates="device")


class DevicePort(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "device_ports"

    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))
    name: Mapped[str] = mapped_column(String(100), nullable=False)  # z.B. ether1, wlan1, bridge-local
    kind: Mapped[str] = mapped_column(String(50), default="ethernet")  # ethernet|wireless|bridge|vlan
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    device: Mapped["Device"] = relationship(back_populates="ports")
    vlan_assignments: Mapped[list["VlanAssignment"]] = relationship(back_populates="port")  # noqa: F821


class PortClientObservation(Base, UUIDPKMixin, TimestampMixin):
    """Port-Nachverfolgung: welche MAC/IP wurde wann zuletzt auf welchem Port
    gesehen (gespeist aus /interface/bridge/host + /ip/arp beim Polling)."""

    __tablename__ = "port_client_observations"

    port_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("device_ports.id"), index=True)
    client_mac: Mapped[str] = mapped_column(String(17), index=True, nullable=False)
    client_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    first_seen_at: Mapped[str] = mapped_column(String(64), default="")
    last_seen_at: Mapped[str] = mapped_column(String(64), default="")
    still_present: Mapped[bool] = mapped_column(Boolean, default=True)


class DeviceGroup(Base, UUIDPKMixin, TimestampMixin):
    """Freie Gruppierung für Bulk-Aktionen (VLAN-Rollout, Firmware-Rollout)."""

    __tablename__ = "device_groups"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")

    memberships: Mapped[list["DeviceGroupMembership"]] = relationship(back_populates="group")


class DeviceGroupMembership(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "device_group_memberships"

    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("device_groups.id"))
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))

    group: Mapped["DeviceGroup"] = relationship(back_populates="memberships")
    device: Mapped["Device"] = relationship(back_populates="group_memberships")


class DeviceSnapshot(Base, UUIDPKMixin, TimestampMixin):
    """Backup/Export vor jeder Änderung — Basis für Rollback."""

    __tablename__ = "device_snapshots"

    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))
    reason: Mapped[str] = mapped_column(String(100), default="pre_update")  # pre_update|pre_vlan_change|manual
    routeros_version_at_snapshot: Mapped[str] = mapped_column(String(50), default="")
    backup_blob_path: Mapped[str] = mapped_column(Text, default="")  # Pfad zu /system backup .backup Datei
    export_text: Mapped[str] = mapped_column(Text, default="")  # Ausgabe von /export

    device: Mapped["Device"] = relationship()


class DiscoveryEvent(Base, UUIDPKMixin, TimestampMixin):
    """Rohes MNDP/Boot-Callback-Event, bevor es final einem Device zugeordnet ist."""

    __tablename__ = "discovery_events"

    mac_address: Mapped[str] = mapped_column(String(17), index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(50), default="mndp")  # mndp|boot_callback|manual
    identity_seen: Mapped[str] = mapped_column(String(255), default="")
    ip_seen: Mapped[str] = mapped_column(String(64), default="")
    platform_seen: Mapped[str] = mapped_column(String(100), default="")
    matched_device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"), nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
