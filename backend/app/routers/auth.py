from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.org import OrgMembership, User
from app.schemas.auth import (
    ChangePasswordRequest,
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
    memberships = db.query(OrgMembership).filter(OrgMembership.user_id == user.id).all()
    out = UserOut.model_validate(user)
    out.memberships = [
        MembershipOut(
            organization_id=m.organization_id,
            organization_name=m.organization.name,
            role=m.role.value,
        )
        for m in memberships
    ]
    return out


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
    db.commit()
    return {"ok": True}
