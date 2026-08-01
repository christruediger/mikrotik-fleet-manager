import uuid

from pydantic import BaseModel


class SiteCreate(BaseModel):
    name: str
    address: str = ""
    latitude: float | None = None
    longitude: float | None = None


class SiteOut(BaseModel):
    id: uuid.UUID
    name: str
    address: str
    latitude: float | None
    longitude: float | None

    model_config = {"from_attributes": True}


class PlacementCreate(BaseModel):
    site_id: uuid.UUID
    label: str
    kind: str = "rack"
    notes: str = ""


class PlacementOut(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    label: str
    kind: str
    notes: str

    model_config = {"from_attributes": True}
