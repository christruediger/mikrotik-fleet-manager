import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.org import OrgMembership, OrgRole, Organization, User
from app.schemas.org import (
    InviteUserRequest,
    InviteUserResponse,
    MemberOut,
    OrganizationCreate,
    OrganizationOut,
    ResetMemberPasswordResponse,
    UpdateMemberRoleRequest,
)
from app.security import generate_temp_password, hash_password
from app.services.audit import log_action

router = APIRouter(prefix="/api/organizations", tags=["organizations"])


def _require_org_admin(org_id: uuid.UUID, user: User, db: Session) -> OrgMembership | None:
    """Gibt die Mitgliedschaft des Requesters zurück, wenn er org_admin oder
    Plattform-Admin ist, sonst 403. Platform-Admins haben ggf. keine eigene
    Mitgliedschaft (None ist dann ok)."""
    if user.is_platform_admin:
        return db.query(OrgMembership).filter(
            OrgMembership.user_id == user.id, OrgMembership.organization_id == org_id
        ).first()
    membership = (
        db.query(OrgMembership).filter(OrgMembership.user_id == user.id, OrgMembership.organization_id == org_id).first()
    )
    if not membership or membership.role != OrgRole.org_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nur Org-Admins dürfen Mitglieder verwalten")
    return membership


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


@router.post("/{org_id}/invite", response_model=InviteUserResponse)
def invite_user(org_id: uuid.UUID, payload: InviteUserRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_org_admin(org_id, user, db)

    try:
        role = OrgRole(payload.role)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültige Rolle")

    target = db.query(User).filter(User.email == payload.email).first()
    already_existing_user = target is not None
    temp_password: str | None = None
    if not target:
        temp_password = generate_temp_password()
        target = User(
            email=payload.email,
            full_name=payload.full_name,
            hashed_password=hash_password(temp_password),
            must_change_password=True,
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

    db.add(OrgMembership(user_id=target.id, organization_id=org_id, role=role))
    log_action(db, org_id, user.id, "member.invited", "user", str(target.id), {"email": payload.email, "role": role.value})
    db.commit()
    return InviteUserResponse(temporary_password=temp_password, already_existing_user=already_existing_user)


@router.get("/{org_id}/members", response_model=list[MemberOut])
def list_members(org_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_org_admin(org_id, user, db)
    memberships = db.query(OrgMembership).filter(OrgMembership.organization_id == org_id).all()
    return [
        MemberOut(
            membership_id=m.id,
            user_id=m.user.id,
            email=m.user.email,
            full_name=m.user.full_name,
            role=m.role.value,
            is_active=m.user.is_active,
            totp_enabled=m.user.totp_enabled,
        )
        for m in memberships
    ]


def _count_org_admins(org_id: uuid.UUID, db: Session) -> int:
    return (
        db.query(OrgMembership)
        .filter(OrgMembership.organization_id == org_id, OrgMembership.role == OrgRole.org_admin)
        .count()
    )


@router.patch("/{org_id}/members/{membership_id}", response_model=MemberOut)
def update_member_role(
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_org_admin(org_id, user, db)
    membership = (
        db.query(OrgMembership)
        .filter(OrgMembership.id == membership_id, OrgMembership.organization_id == org_id)
        .first()
    )
    if not membership:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mitgliedschaft nicht gefunden")
    try:
        new_role = OrgRole(payload.role)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültige Rolle")

    if membership.role == OrgRole.org_admin and new_role != OrgRole.org_admin and _count_org_admins(org_id, db) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Letzter Org-Admin kann nicht degradiert werden")

    membership.role = new_role
    log_action(db, org_id, user.id, "member.role_changed", "user", str(membership.user_id), {"new_role": new_role.value})
    db.commit()
    return MemberOut(
        membership_id=membership.id,
        user_id=membership.user.id,
        email=membership.user.email,
        full_name=membership.user.full_name,
        role=membership.role.value,
        is_active=membership.user.is_active,
        totp_enabled=membership.user.totp_enabled,
    )


@router.delete("/{org_id}/members/{membership_id}")
def remove_member(
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_org_admin(org_id, user, db)
    membership = (
        db.query(OrgMembership)
        .filter(OrgMembership.id == membership_id, OrgMembership.organization_id == org_id)
        .first()
    )
    if not membership:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mitgliedschaft nicht gefunden")
    if membership.role == OrgRole.org_admin and _count_org_admins(org_id, db) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Letzter Org-Admin kann nicht entfernt werden")

    log_action(db, org_id, user.id, "member.removed", "user", str(membership.user_id), {"email": membership.user.email})
    db.delete(membership)
    db.commit()
    return {"ok": True}


@router.post("/{org_id}/members/{membership_id}/reset-password", response_model=ResetMemberPasswordResponse)
def reset_member_password(
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_org_admin(org_id, user, db)
    membership = (
        db.query(OrgMembership)
        .filter(OrgMembership.id == membership_id, OrgMembership.organization_id == org_id)
        .first()
    )
    if not membership:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mitgliedschaft nicht gefunden")

    temp_password = generate_temp_password()
    membership.user.hashed_password = hash_password(temp_password)
    membership.user.must_change_password = True
    log_action(db, org_id, user.id, "member.password_reset", "user", str(membership.user_id), {"email": membership.user.email})
    db.commit()
    return ResetMemberPasswordResponse(temporary_password=temp_password)
