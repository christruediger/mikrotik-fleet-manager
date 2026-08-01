import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device
from app.models.network import TopologyLink
from app.models.org import OrgRole
from app.schemas.network import TopologyEdge, TopologyGraph, TopologyNode

router = APIRouter(prefix="/api/topology", tags=["topology"])


@router.get("", response_model=TopologyGraph)
def get_topology(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    devices = db.query(Device).filter(Device.organization_id == org_id).all()
    links = db.query(TopologyLink).filter(TopologyLink.organization_id == org_id).all()

    nodes = [
        TopologyNode(
            device_id=d.id,
            identity=d.identity,
            model=d.model,
            status=d.status.value if hasattr(d.status, "value") else d.status,
            site_id=d.placement.site_id if d.placement else None,
            placement_label=d.placement.label if d.placement else None,
        )
        for d in devices
    ]
    edges = [
        TopologyEdge(
            id=link.id,
            device_a_id=link.device_a_id,
            device_a_port=link.device_a_port,
            device_b_id=link.device_b_id,
            device_b_port=link.device_b_port,
            source=link.source,
            manually_fixed=link.manually_fixed,
        )
        for link in links
    ]
    return TopologyGraph(nodes=nodes, edges=edges)


@router.post("/refresh")
def refresh_topology(
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
):
    from app.tasks import refresh_topology_task

    refresh_topology_task.delay(str(org_id))
    return {"ok": True, "status": "queued"}


@router.put("/links/{link_id}/fix")
def fix_link(
    link_id: uuid.UUID,
    device_a_port: str,
    device_b_port: str,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    link = db.get(TopologyLink, link_id)
    if not link or link.organization_id != org_id:
        return {"ok": False, "error": "not found"}
    link.device_a_port = device_a_port
    link.device_b_port = device_b_port
    link.manually_fixed = True
    db.commit()
    return {"ok": True}
