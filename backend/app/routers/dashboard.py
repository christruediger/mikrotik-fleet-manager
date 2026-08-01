"""Multi-Site-Dashboard (siehe ARCHITECTURE.md Abschnitt 13) — Statusaggregation
je Standort im Stil des bestehenden "Mächtigen Monitoring"."""

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id
from app.models.device import Device, DeviceStatus
from app.models.site import Site

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


class SiteOverview(BaseModel):
    site_id: uuid.UUID
    site_name: str
    device_count: int
    ok_count: int
    warn_count: int
    down_count: int
    pending_count: int


class DashboardOverview(BaseModel):
    sites: list[SiteOverview]
    total_devices: int
    total_ok: int
    total_warn: int
    total_down: int
    total_pending: int


@router.get("/overview", response_model=DashboardOverview)
def get_overview(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    sites = db.query(Site).filter(Site.organization_id == org_id).all()
    devices = db.query(Device).filter(Device.organization_id == org_id).all()

    by_site: dict[uuid.UUID, list[Device]] = {s.id: [] for s in sites}
    for d in devices:
        site_id = d.placement.site_id if d.placement else None
        if site_id in by_site:
            by_site[site_id].append(d)

    site_overviews: list[SiteOverview] = []
    for site in sites:
        site_devices = by_site.get(site.id, [])
        ok = sum(1 for d in site_devices if d.status == DeviceStatus.active)
        warn = sum(1 for d in site_devices if d.status == DeviceStatus.degraded)
        down = sum(1 for d in site_devices if d.status == DeviceStatus.offline)
        pending = sum(1 for d in site_devices if d.status in (DeviceStatus.pending, DeviceStatus.provisioning))
        site_overviews.append(
            SiteOverview(
                site_id=site.id, site_name=site.name, device_count=len(site_devices),
                ok_count=ok, warn_count=warn, down_count=down, pending_count=pending,
            )
        )

    return DashboardOverview(
        sites=site_overviews,
        total_devices=len(devices),
        total_ok=sum(s.ok_count for s in site_overviews),
        total_warn=sum(s.warn_count for s in site_overviews),
        total_down=sum(s.down_count for s in site_overviews),
        total_pending=sum(s.pending_count for s in site_overviews),
    )
