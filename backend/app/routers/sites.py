import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.org import OrgRole
from app.models.site import Placement, Site
from app.schemas.site import PlacementCreate, PlacementOut, SiteCreate, SiteOut

router = APIRouter(prefix="/api/sites", tags=["sites"])


@router.get("", response_model=list[SiteOut])
def list_sites(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    return db.query(Site).filter(Site.organization_id == org_id).all()


@router.post("", response_model=SiteOut)
def create_site(
    payload: SiteCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    site = Site(organization_id=org_id, **payload.model_dump())
    db.add(site)
    db.commit()
    db.refresh(site)
    return site


@router.get("/{site_id}/placements", response_model=list[PlacementOut])
def list_placements(site_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    site = db.get(Site, site_id)
    if not site or site.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Standort nicht gefunden")
    return db.query(Placement).filter(Placement.site_id == site_id).all()


@router.post("/placements", response_model=PlacementOut)
def create_placement(
    payload: PlacementCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    site = db.get(Site, payload.site_id)
    if not site or site.organization_id != org_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiger Standort")
    placement = Placement(**payload.model_dump())
    db.add(placement)
    db.commit()
    db.refresh(placement)
    return placement
