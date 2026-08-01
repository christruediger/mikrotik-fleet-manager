import uuid

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.org import OrgMembership, OrgRole, User
from app.security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet")
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token ungültig oder abgelaufen")
    user = db.get(User, uuid.UUID(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nutzer nicht gefunden oder deaktiviert")
    return user


def get_current_org_id(
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> uuid.UUID:
    """Tenant-Scoping: jede Anfrage muss eine Organisation angeben (Header
    X-Organization-Id), gegen die geprüft wird, dass der Nutzer Mitglied ist
    (außer platform_admin, der darf jede Organisation adressieren)."""
    if not x_organization_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Organization-Id Header fehlt")
    try:
        org_id = uuid.UUID(x_organization_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Organization-Id ungültig")

    if user.is_platform_admin:
        return org_id

    membership = (
        db.query(OrgMembership)
        .filter(OrgMembership.user_id == user.id, OrgMembership.organization_id == org_id)
        .first()
    )
    if not membership:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Kein Zugriff auf diese Organisation")
    return org_id


def require_role(*roles: OrgRole):
    """Dependency-Factory: erzwingt eine Mindestrolle des Nutzers in der aktuellen Org."""

    def _check(
        user: User = Depends(get_current_user),
        org_id: uuid.UUID = Depends(get_current_org_id),
        db: Session = Depends(get_db),
    ) -> User:
        if user.is_platform_admin:
            return user
        membership = (
            db.query(OrgMembership)
            .filter(OrgMembership.user_id == user.id, OrgMembership.organization_id == org_id)
            .first()
        )
        if not membership or membership.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Unzureichende Berechtigung")
        return user

    return _check


def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    """Für plattformweite Einstellungen (z.B. Cloudflare-Tunnel), die nicht an
    eine einzelne Organisation gebunden sind — kein X-Organization-Id nötig."""
    if not user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nur für Plattform-Admins")
    return user
