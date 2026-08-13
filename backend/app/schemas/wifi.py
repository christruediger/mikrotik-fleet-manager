import uuid

from pydantic import BaseModel


class WifiNetworkCreate(BaseModel):
    name: str
    ssid: str
    security_mode: str = "wpa2_psk"  # open|wpa2_psk|wpa3_psk|wpa2_wpa3_psk
    passphrase: str | None = None
    vlan_id: uuid.UUID | None = None
    band: str = "both"  # 2ghz|5ghz|both
    hidden_ssid: bool = False
    client_isolation: bool = False
    enabled: bool = True


class WifiNetworkUpdate(BaseModel):
    name: str | None = None
    ssid: str | None = None
    security_mode: str | None = None
    passphrase: str | None = None  # None = unverändert lassen
    vlan_id: uuid.UUID | None = None
    band: str | None = None
    hidden_ssid: bool | None = None
    client_isolation: bool | None = None
    enabled: bool | None = None


class WifiNetworkOut(BaseModel):
    id: uuid.UUID
    name: str
    ssid: str
    security_mode: str
    passphrase_configured: bool
    vlan_id: uuid.UUID | None
    band: str
    hidden_ssid: bool
    client_isolation: bool
    enabled: bool

    model_config = {"from_attributes": True}


class ApRadioConfigUpdate(BaseModel):
    radio_interface_name: str | None = None
    channel_band_string: str | None = None
    channel: int | None = None
    channel_width_mhz: int | None = None
    tx_power_dbm: int | None = None
    enabled: bool | None = None


class ApRadioConfigOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    band: str
    radio_interface_name: str
    channel_band_string: str
    channel: int | None
    channel_width_mhz: int
    tx_power_dbm: int | None
    enabled: bool
    last_pushed_at: str | None
    last_push_error: str

    model_config = {"from_attributes": True}


class ApSsidAssignmentOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    wifi_network_id: uuid.UUID
    wifi_network_name: str
    ssid: str

    model_config = {"from_attributes": True}


class FloorPlanOut(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    name: str
    width_px: int
    height_px: int

    model_config = {"from_attributes": True}


class ApMapPositionUpsert(BaseModel):
    floor_plan_id: uuid.UUID
    x: float
    y: float


class ApMapPositionOut(BaseModel):
    device_id: uuid.UUID
    floor_plan_id: uuid.UUID
    x: float
    y: float

    model_config = {"from_attributes": True}


class SiteWifiSettingsOut(BaseModel):
    site_id: uuid.UUID
    channel_pool_2ghz: list[int]
    channel_pool_5ghz: list[int]

    model_config = {"from_attributes": True}


class SiteWifiSettingsUpdate(BaseModel):
    channel_pool_2ghz: list[int] | None = None
    channel_pool_5ghz: list[int] | None = None


class ChannelAssignmentOut(BaseModel):
    device_id: str
    band: str
    channel: int
