import uuid

from pydantic import BaseModel


class FirmwareVersionOut(BaseModel):
    id: uuid.UUID
    version: str
    channel: str
    architecture: str
    source: str

    model_config = {"from_attributes": True}


class FirmwareDownloadRequest(BaseModel):
    version: str
    channel: str = "stable"
    architecture: str


class FirmwareRolloutCreate(BaseModel):
    """Entweder `device_group_id` ODER `all_devices=True` angeben. Bei
    `all_devices` (UniFi-artiger "Push für alle passenden Geräte"-Modus) wird
    optional per `architecture_filter` eingeschränkt und per `only_outdated`
    nur auf Geräte losgelassen, die noch nicht auf der Zielversion sind."""

    device_group_id: uuid.UUID | None = None
    all_devices: bool = False
    architecture_filter: str | None = None
    only_outdated: bool = True

    target_firmware_version_id: uuid.UUID
    canary_count: int = 2
    canary_wait_seconds: int = 600
    health_check_timeout_seconds: int = 300


class RolloutJobDeviceOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    wave: int
    status: str
    error_message: str

    model_config = {"from_attributes": True}


class RolloutJobOut(BaseModel):
    id: uuid.UUID
    job_type: str
    status: str
    device_group_id: uuid.UUID | None
    canary_count: int
    canary_wait_seconds: int
    device_results: list[RolloutJobDeviceOut] = []

    model_config = {"from_attributes": True}
