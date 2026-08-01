import uuid

from sqlalchemy import Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class Site(Base, UUIDPKMixin, TimestampMixin):
    """Physischer Kundenstandort, z. B. Filiale, Rechenzentrum, Campus-Gebäude."""

    __tablename__ = "sites"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(Text, default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="sites")  # noqa: F821
    placements: Mapped[list["Placement"]] = relationship(back_populates="site")


class Placement(Base, UUIDPKMixin, TimestampMixin):
    """Konkreter Einbauort innerhalb eines Standorts: Rack/Raum/Etage/Mast usw.
    Jedes Gerät MUSS einer Placement zugeordnet sein (Pflichtfeld bei Geräteanlage)."""

    __tablename__ = "placements"

    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sites.id"))
    label: Mapped[str] = mapped_column(String(255), nullable=False)  # z.B. "Serverraum, Rack 2, HE 12"
    kind: Mapped[str] = mapped_column(String(50), default="rack")  # rack|room|pole|wall|outdoor|other
    notes: Mapped[str] = mapped_column(Text, default="")

    site: Mapped["Site"] = relationship(back_populates="placements")
    devices: Mapped[list["Device"]] = relationship(back_populates="placement")  # noqa: F821
