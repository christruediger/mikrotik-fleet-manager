import uuid

from pydantic import BaseModel, field_validator


class DevicePreRegister(BaseModel):
    """Manuelle Vorregistrierung eines Geräts per MAC vor dem ersten Boot."""

    mac_address: str
    identity: str
    placement_id: uuid.UUID
    device_group_id: uuid.UUID | None = None
    connection_method: str = "api_ssl"
    # Default: Fernzugriff über WireGuard-Overlay (funktioniert an jedem Internetanschluss).
    # "lan_direct" nur setzen, wenn Server und Gerät dauerhaft im selben Netz bleiben.
    connectivity_mode: str = "wireguard_overlay"
    notes: str = ""

    @field_validator("mac_address")
    @classmethod
    def normalize_mac(cls, v: str) -> str:
        v = v.strip().upper().replace("-", ":")
        parts = v.split(":")
        if len(parts) != 6 or not all(len(p) == 2 for p in parts):
            raise ValueError("MAC-Adresse muss im Format AA:BB:CC:DD:EE:FF vorliegen")
        return v


class DeviceOut(BaseModel):
    id: uuid.UUID
    identity: str
    mac_address: str
    model: str
    serial_number: str
    routeros_version: str
    management_ip: str | None
    status: str
    placement_id: uuid.UUID | None
    last_seen_at: str | None
    connectivity_mode: str
    wg_overlay_ip: str | None
    wg_last_handshake_at: str | None

    model_config = {"from_attributes": True}


class DeviceUpdate(BaseModel):
    identity: str | None = None
    placement_id: uuid.UUID | None = None
    notes: str | None = None


class DeviceGroupCreate(BaseModel):
    name: str
    description: str = ""


class DeviceGroupOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str

    model_config = {"from_attributes": True}


class DeviceGroupMembershipUpdate(BaseModel):
    device_ids: list[uuid.UUID]


class CurrentVlanOut(BaseModel):
    vlan_id: uuid.UUID
    vlan_numeric_id: int
    vlan_name: str
    vlan_color: str
    tag_mode: str


class DevicePortOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    enabled: bool
    current_vlan: CurrentVlanOut | None = None

    model_config = {"from_attributes": True}


class PortVlanAssignRequest(BaseModel):
    vlan_id: uuid.UUID
    tag_mode: str = "tagged"  # tagged|untagged|pvid


class PortClientOut(BaseModel):
    client_mac: str
    client_ip: str | None
    first_seen_at: str
    last_seen_at: str
    still_present: bool

    model_config = {"from_attributes": True}
