import enum
import uuid

from sqlalchemy import Enum, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class FirmwareChannel(str, enum.Enum):
    stable = "stable"
    long_term = "long-term"
    testing = "testing"


class FirmwareVersion(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "firmware_versions"

    version: Mapped[str] = mapped_column(String(50), nullable=False)
    channel: Mapped[FirmwareChannel] = mapped_column(Enum(FirmwareChannel), default=FirmwareChannel.stable)
    architecture: Mapped[str] = mapped_column(String(50), nullable=False)  # arm, mipsbe, tile, x86, arm64 ...
    file_path: Mapped[str] = mapped_column(Text, default="")  # lokaler Cache-Pfad zur .npk
    sha256: Mapped[str] = mapped_column(String(64), default="")
    source: Mapped[str] = mapped_column(String(50), default="auto_download")  # auto_download|manual_upload


class RolloutType(str, enum.Enum):
    firmware = "firmware"
    vlan_config = "vlan_config"


class RolloutStatus(str, enum.Enum):
    draft = "draft"
    running = "running"
    paused_on_failure = "paused_on_failure"
    completed = "completed"
    rolled_back = "rolled_back"
    cancelled = "cancelled"


class RolloutJob(Base, UUIDPKMixin, TimestampMixin):
    """Gemeinsamer Rollout (Firmware oder VLAN-Config) auf eine Device-Group,
    mit Canary-Strategie und automatischem Rollback."""

    __tablename__ = "rollout_jobs"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    # Nullable: bei "Push auf alle passenden Geräte" (Firmware-Filter nach
    # Version/Architektur statt fester Gruppe) gibt es keine persistente
    # DeviceGroup — die betroffenen Geräte stecken direkt in RolloutJobDevice.
    device_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("device_groups.id"), nullable=True)
    job_type: Mapped[RolloutType] = mapped_column(Enum(RolloutType), nullable=False)
    status: Mapped[RolloutStatus] = mapped_column(Enum(RolloutStatus), default=RolloutStatus.draft)

    # Firmware-spezifisch
    target_firmware_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("firmware_versions.id"), nullable=True
    )
    # VLAN-Config-spezifisch: Liste von {port_name, vlan_id, tag_mode}
    vlan_change_plan: Mapped[dict] = mapped_column(JSON, default=dict)

    canary_count: Mapped[int] = mapped_column(Integer, default=2)
    canary_wait_seconds: Mapped[int] = mapped_column(Integer, default=600)
    health_check_timeout_seconds: Mapped[int] = mapped_column(Integer, default=300)

    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))

    device_results: Mapped[list["RolloutJobDevice"]] = relationship(back_populates="job")


class RolloutDeviceStatus(str, enum.Enum):
    queued = "queued"
    snapshotting = "snapshotting"
    applying = "applying"
    health_check = "health_check"
    success = "success"
    failed = "failed"
    rolled_back = "rolled_back"
    skipped = "skipped"


class RolloutJobDevice(Base, UUIDPKMixin, TimestampMixin):
    """Fortschritt/Status eines Rollout-Jobs pro einzelnem Gerät."""

    __tablename__ = "rollout_job_devices"

    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("rollout_jobs.id"))
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"))
    wave: Mapped[int] = mapped_column(Integer, default=1)  # 1 = Canary-Welle, 2 = Rest
    status: Mapped[RolloutDeviceStatus] = mapped_column(Enum(RolloutDeviceStatus), default=RolloutDeviceStatus.queued)
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("device_snapshots.id"), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")

    job: Mapped["RolloutJob"] = relationship(back_populates="device_results")
