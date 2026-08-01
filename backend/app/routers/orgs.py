import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.org import OrgMembership, OrgRole, Organization, User
from app.schemas.org import InviteUserRequest, OrganizationCreate, OrganizationOut
from app.security import hash_password

router = APIRouter(prefix="/api/organizations", tags=["organizations"])


@router.get("", response_model=list[OrganizationOut])
def list_my_organizations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.is_platform_admin:
        return db.query(Organization).all()
    org_ids = [m.organization_id for m in db.query(OrgMembership).filter(OrgMembership.user_id == user.id)]
    return db.query(Organization).filter(Organization.id.in_(org_ids)).all()


@router.post("", response_model=OrganizationOut)
def create_organization(payload: OrganizationCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nur Plattform-Admins dürfen Organisationen anlegen")
    org = Organization(name=payload.name, slug=payload.slug)
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


@router.post("/{org_id}/invite")
def invite_user(org_id: uuid.UUID, payload: InviteUserRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    requester_membership = (
        db.query(OrgMembership).filter(OrgMembership.user_id == user.id, OrgMembership.organization_id == org_id).first()
    )
    if not user.is_platform_admin and (not requester_membership or requester_membership.role != OrgRole.org_admin):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nur Org-Admins dürfen Nutzer einladen")

    target = db.query(User).filter(User.email == payload.email).first()
    if not target:
        import secrets

        target = User(
            email=payload.email,
            full_name=payload.full_name,
            hashed_password=hash_password(secrets.token_urlsafe(16)),
        )
        db.add(target)
        db.flush()

    exists = (
        db.query(OrgMembership)
        .filter(OrgMembership.user_id == target.id, OrgMembership.organization_id == org_id)
        .first()
    )
    if exists:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nutzer ist bereits Mitglied")

    db.add(OrgMembership(user_id=target.id, organization_id=org_id, role=OrgRole(payload.role)))
    db.commit()
    return {"ok": True}
