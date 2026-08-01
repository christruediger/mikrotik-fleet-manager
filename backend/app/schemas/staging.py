import uuid

from pydantic import BaseModel, field_validator


def _normalize_mac(v: str) -> str:
    v = v.strip().upper().replace("-", ":")
    parts = v.split(":")
    if len(parts) != 6 or not all(len(p) == 2 for p in parts):
        raise ValueError(f"Ungültige MAC-Adresse: {v}")
    return v


class BulkPreRegisterItem(BaseModel):
    mac_address: str
    identity: str | None = None  # falls leer: wird aus naming_pattern generiert

    @field_validator("mac_address")
    @classmethod
    def normalize(cls, v: str) -> str:
        return _normalize_mac(v)


class BulkPreRegisterRequest(BaseModel):
    """Für den Staging/Rollout-Manager: viele Geräte auf einen Schlag
    vorregistrieren (z.B. 300 HAP AX für einen Krankenhaus-Rollout)."""

    items: list[BulkPreRegisterItem]
    placement_id: uuid.UUID
    device_group_id: uuid.UUID | None = None
    connectivity_mode: str = "wireguard_overlay"
    naming_pattern: str = "device-{seq:03d}"  # z.B. "HAP-AX-{seq:03d}"
    naming_start_seq: int = 1


class BulkPreRegisterResultItem(BaseModel):
    mac_address: str
    identity: str
    device_id: uuid.UUID | None
    status: str  # created | skipped_duplicate | error
    error: str = ""


class BulkPreRegisterResponse(BaseModel):
    results: list[BulkPreRegisterResultItem]
    created_count: int
    skipped_count: int


class StagingRolloutRequest(BaseModel):
    """Löst das eigentliche Provisioning für bereits vorregistrierte,
    im Staging-Netz erkannte Geräte aus ("Alle jetzt ausrollen")."""

    device_ids: list[uuid.UUID] | None = None  # None = alle pending Geräte der Org/Gruppe
    device_group_id: uuid.UUID | None = None


class StagingRolloutResponse(BaseModel):
    queued_count: int
    skipped_no_ip: list[str]  # MACs ohne bekannte IP (noch nicht im Staging-Netz gesehen)
