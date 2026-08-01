import enum
import uuid

from sqlalchemy import Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class Vlan(Base, UUIDPKMixin, TimestampMixin):
    """VLAN-Katalog pro Organisation (optional auf eine Site eingeschränkt)."""

    __tablename__ = "vlans"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=True)
    vlan_id: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-4094
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str] = mapped_column(String(255), default="")
    color: Mapped[str] = mapped_column(String(20), default="#3b82f6")

    assignments: Mapped[list["VlanAssignment"]] = relationship(back_populates="vlan")


class VlanTagMode(str, enum.Enum):
    tagged = "tagged"
    untagged = "untagged"
    pvid = "pvid"


class VlanAssignment(Base, UUIDPKMixin, TimestampMixin):
    """Verknüpft einen Geräte-Port mit einem VLAN. Historisiert für Audit/Rollback:
    alte Zeilen werden bei Änderung nicht gelöscht, sondern `active=False` gesetzt."""

    __tablename__ = "vlan_assignments"

    port_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("device_ports.id"))
    vlan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("vlans.id"))
    tag_mode: Mapped[VlanTagMode] = mapped_column(Enum(VlanTagMode), default=VlanTagMode.tagged)
    active: Mapped[bool] = mapped_column(default=True)
    applied_via_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rollout_jobs.id"), nullable=True
    )

    port: Mapped["DevicePort"] = relationship(back_populates="vlan_assignments")  # noqa: F821
    vlan: Mapped["Vlan"] = relationship(back_populates="assignments")


class TopologyLink(Base, UUIDPKMixin, TimestampMixin):
    """Kante zwischen zwei Geräten (Uplink-Beziehung) für die Topology-Map.
    Quelle: MNDP/LLDP/CDP-Discovery oder manuell fixiert."""

    __tablename__ = "topology_links"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    device_a_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))
    device_a_port: Mapped[str] = mapped_column(String(100), default="")
    device_b_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))
    device_b_port: Mapped[str] = mapped_column(String(100), default="")
    source: Mapped[str] = mapped_column(String(50), default="mndp")  # mndp|lldp|cdp|manual
    manually_fixed: Mapped[bool] = mapped_column(default=False)
