import uuid

from pydantic import BaseModel, Field


class VlanCreate(BaseModel):
    vlan_id: int = Field(ge=1, le=4094)
    name: str
    site_id: uuid.UUID | None = None
    purpose: str = ""
    color: str = "#3b82f6"


class VlanOut(BaseModel):
    id: uuid.UUID
    vlan_id: int
    name: str
    site_id: uuid.UUID | None
    purpose: str
    color: str

    model_config = {"from_attributes": True}


class PortVlanPlanItem(BaseModel):
    """Ein Eintrag im Bulk-VLAN-Rollout-Plan: welches Port-Muster bekommt welches VLAN."""

    port_pattern: str  # z.B. "ether2-ether8" oder "wlan1"
    vlan_id: uuid.UUID
    tag_mode: str = "tagged"  # tagged|untagged|pvid


class VlanRolloutCreate(BaseModel):
    device_group_id: uuid.UUID
    plan: list[PortVlanPlanItem]
    canary_count: int = 2
    canary_wait_seconds: int = 300
    dry_run: bool = True


class TopologyNode(BaseModel):
    device_id: uuid.UUID
    identity: str
    model: str
    status: str
    site_id: uuid.UUID | None
    placement_label: str | None


class TopologyEdge(BaseModel):
    id: uuid.UUID
    device_a_id: uuid.UUID
    device_a_port: str
    device_b_id: uuid.UUID
    device_b_port: str
    source: str
    manually_fixed: bool


class TopologyGraph(BaseModel):
    nodes: list[TopologyNode]
    edges: list[TopologyEdge]
