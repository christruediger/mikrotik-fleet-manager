import enum
import uuid

from sqlalchemy import Boolean, Enum, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# WLAN-Verwaltung: direkte Einzelkonfiguration je AP (kein CAPsMAN, siehe
# ARCHITECTURE.md) über die RouterOS-7-wifiwave2-API (/interface/wifi).
# Jede WifiNetwork (SSID-Vorlage) kann auf beliebig vielen APs ausgerollt
# werden; welcher Kanal/welche Sendeleistung ein einzelner AP je Band fährt,
# steht separat in ApRadioConfig.


class WifiBand(str, enum.Enum):
    band_2ghz = "2ghz"
    band_5ghz = "5ghz"
    both = "both"


class WifiSecurityMode(str, enum.Enum):
    open = "open"
    wpa2_psk = "wpa2_psk"
    wpa3_psk = "wpa3_psk"
    wpa2_wpa3_psk = "wpa2_wpa3_psk"


class WifiNetwork(Base, UUIDPKMixin, TimestampMixin):
    """SSID-Vorlage pro Organisation."""

    __tablename__ = "wifi_networks"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)  # interner Name, z.B. "Mitarbeiter-WLAN"
    ssid: Mapped[str] = mapped_column(String(32), nullable=False)  # RouterOS-Limit: 32 Zeichen
    security_mode: Mapped[WifiSecurityMode] = mapped_column(Enum(WifiSecurityMode), default=WifiSecurityMode.wpa2_psk)
    passphrase_encrypted: Mapped[str] = mapped_column(Text, default="")  # Fernet-verschlüsselt, siehe security.py
    vlan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("vlans.id"), nullable=True)
    band: Mapped[WifiBand] = mapped_column(Enum(WifiBand), default=WifiBand.both)
    hidden_ssid: Mapped[bool] = mapped_column(Boolean, default=False)
    client_isolation: Mapped[bool] = mapped_column(Boolean, default=False)  # z.B. für Gäste-WLAN
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    assignments: Mapped[list["ApSsidAssignment"]] = relationship(back_populates="wifi_network")


class ApRadioConfig(Base, UUIDPKMixin, TimestampMixin):
    """Physische Funkeinstellungen eines APs pro Band (Kanal/Breite/Sendeleistung).
    channel=None bedeutet 'automatisch/noch nicht zugewiesen'."""

    __tablename__ = "ap_radio_configs"

    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"), index=True)
    band: Mapped[WifiBand] = mapped_column(Enum(WifiBand), nullable=False)  # band_2ghz oder band_5ghz
    # Physischer RouterOS-Interface-Name (z.B. "wifi1") und Chipsatz-Bandstring
    # (z.B. "5ghz-ax") sind je Gerätemodell unterschiedlich und werden bewusst
    # NICHT automatisch geraten (Fehlerrisiko) — einmalig beim Ersteinrichten
    # eines AP-Modells eintragen (Werte per `/interface/wifi print detail` in
    # Winbox/RouterOS-Konsole ablesen), gilt dann für alle Geräte desselben Modells.
    radio_interface_name: Mapped[str] = mapped_column(String(50), default="")
    channel_band_string: Mapped[str] = mapped_column(String(50), default="")
    channel: Mapped[int | None] = mapped_column(Integer, nullable=True)
    channel_width_mhz: Mapped[int] = mapped_column(Integer, default=20)
    tx_power_dbm: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = Geräte-Standard
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_pushed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_push_error: Mapped[str] = mapped_column(Text, default="")

    device: Mapped["Device"] = relationship()  # noqa: F821


class ApSsidAssignment(Base, UUIDPKMixin, TimestampMixin):
    """Welche SSID auf welchem AP ausgerollt werden soll (bandunabhängig —
    beim Push wird die SSID auf allen passenden Radios des Geräts aktiviert,
    die zum WifiNetwork.band passen)."""

    __tablename__ = "ap_ssid_assignments"

    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"), index=True)
    wifi_network_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("wifi_networks.id"), index=True)

    wifi_network: Mapped["WifiNetwork"] = relationship(back_populates="assignments")
    device: Mapped["Device"] = relationship()  # noqa: F821


class FloorPlan(Base, UUIDPKMixin, TimestampMixin):
    """Grundriss-Bild eines Standorts für die AP-Karte."""

    __tablename__ = "floor_plans"

    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), default="Grundriss")
    image_path: Mapped[str] = mapped_column(Text, nullable=False)  # relativer Pfad im Storage-Volume
    width_px: Mapped[int] = mapped_column(Integer, default=0)
    height_px: Mapped[int] = mapped_column(Integer, default=0)

    positions: Mapped[list["ApMapPosition"]] = relationship(back_populates="floor_plan", cascade="all, delete-orphan")


class ApMapPosition(Base, UUIDPKMixin, TimestampMixin):
    """Position eines APs auf einem Grundriss (Pixel-Koordinaten, relativ zur
    Originalbildgröße von FloorPlan.width_px/height_px). Ein Gerät hat maximal
    eine Position (unique)."""

    __tablename__ = "ap_map_positions"

    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("devices.id"), unique=True)
    floor_plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("floor_plans.id"), index=True)
    x: Mapped[float] = mapped_column(Float, nullable=False)
    y: Mapped[float] = mapped_column(Float, nullable=False)

    floor_plan: Mapped["FloorPlan"] = relationship(back_populates="positions")
    device: Mapped["Device"] = relationship()  # noqa: F821


class SiteWifiSettings(Base, UUIDPKMixin, TimestampMixin):
    """Kanal-Pools pro Standort/Band für die automatische Kanalplanung. Bewusst
    kein hartkodiertes regulatorisches Kanal-Set (Ländervorschriften und
    DFS-Regeln unterscheiden sich) — der Admin trägt die für seine Region und
    seine Geräte zulässigen Kanäle einmal pro Standort ein, Default ist eine
    verbreitete, meist unkritische Auswahl."""

    __tablename__ = "site_wifi_settings"

    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"), unique=True)
    channel_pool_2ghz: Mapped[list] = mapped_column(JSON, default=lambda: [1, 6, 11])
    channel_pool_5ghz: Mapped[list] = mapped_column(JSON, default=lambda: [36, 40, 44, 48, 100, 104, 108, 112])
