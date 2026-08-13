from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.org import OrgMembership, User
from app.schemas.auth import (
    ChangePasswordRequest,
    CompleteSetupRequest,
    Confirm2FARequest,
    Enable2FAResponse,
    LoginRequest,
    MembershipOut,
    RefreshRequest,
    TokenResponse,
    UserOut,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_totp_secret,
    hash_password,
    totp_provisioning_uri,
    verify_password,
    verify_totp,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_out(user: User, db: Session) -> UserOut:
    """Baut UserOut manuell statt über UserOut.model_validate(user) — die
    ORM-Relationship User.memberships liefert rohe OrgMembership-Objekte
    (organization_id/role, kein geflachtes organization_name), deren
    automatische from_attributes-Konvertierung in ein MembershipOut sonst
    mit einem ValidationError fehlschlägt."""
    memberships = db.query(OrgMembership).filter(OrgMembership.user_id == user.id).all()
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_platform_admin=user.is_platform_admin,
        totp_enabled=user.totp_enabled,
        must_change_password=user.must_change_password,
        memberships=[
            MembershipOut(organization_id=m.organization_id, organization_name=m.organization.name, role=m.role.value)
            for m in memberships
        ],
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-Mail oder Passwort falsch")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account deaktiviert")

    if user.totp_enabled:
        if not payload.totp_code or not verify_totp(user.totp_secret, payload.totp_code):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "2FA-Code fehlt oder ungültig")

    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
        must_change_password=user.must_change_password,
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest):
    data = decode_token(payload.refresh_token)
    if not data or data.get("type") != "refresh":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh-Token ungültig")
    return TokenResponse(
        access_token=create_access_token(data["sub"]),
        refresh_token=create_refresh_token(data["sub"]),
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_out(user, db)


@router.post("/2fa/enable", response_model=Enable2FAResponse)
def enable_2fa(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    secret = generate_totp_secret()
    user.totp_secret = secret
    db.commit()
    return Enable2FAResponse(secret=secret, provisioning_uri=totp_provisioning_uri(secret, user.email))


@router.post("/2fa/confirm")
def confirm_2fa(payload: Confirm2FARequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.totp_secret or not verify_totp(user.totp_secret, payload.totp_code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code ungültig")
    user.totp_enabled = True
    db.commit()
    return {"ok": True}


@router.post("/change-password")
def change_password(payload: ChangePasswordRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Aktuelles Passwort ist falsch")
    if len(payload.new_password) < 8:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Neues Passwort muss mindestens 8 Zeichen haben")
    user.hashed_password = hash_password(payload.new_password)
    user.must_change_password = False
    db.commit()
    return {"ok": True}


@router.post("/complete-setup", response_model=UserOut)
def complete_setup(payload: CompleteSetupRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Pflicht-Setup nach dem ersten Login mit einem Einmal-Passwort (initialer
    Admin-Bootstrap, Einladung, Admin-Passwort-Reset — siehe User.must_change_password).
    Braucht bewusst KEIN aktuelles Passwort, da der Nutzer sich gerade erst per
    Login damit authentifiziert hat; nur nutzbar, solange das Flag gesetzt ist,
    damit dieser Weg nicht als Umgehung des normalen change-password missbraucht
    werden kann."""
    if not user.must_change_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Setup ist bereits abgeschlossen")
    if len(payload.new_password) < 8:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Neues Passwort muss mindestens 8 Zeichen haben")

    user.hashed_password = hash_password(payload.new_password)
    if payload.full_name is not None and payload.full_name.strip():
        user.full_name = payload.full_name.strip()
    user.must_change_password = False
    db.commit()
    db.refresh(user)

    return _user_out(user, db)
