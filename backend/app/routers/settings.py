"""Plattformweite Einstellungen (aktuell: Cloudflare-Tunnel). Nur für
Plattform-Admins, nicht an eine Organisation gebunden — daher kein
X-Organization-Id-Header nötig (anders als der Rest der API)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_platform_admin
from app.models.org import User
from app.schemas.settings import CloudflaredSettingsOut, CloudflaredSettingsUpdate
from app.security import encrypt_secret
from app.services.settings_service import get_or_create_cloudflared_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/cloudflared", response_model=CloudflaredSettingsOut)
def get_cloudflared_settings(user: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    row = get_or_create_cloudflared_settings(db)
    return CloudflaredSettingsOut(
        enabled=row.enabled,
        token_configured=bool(row.tunnel_token_encrypted),
        connector_running=row.connector_running,
        last_error=row.last_error,
    )


@router.put("/cloudflared", response_model=CloudflaredSettingsOut)
def update_cloudflared_settings(
    payload: CloudflaredSettingsUpdate,
    user: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    row = get_or_create_cloudflared_settings(db)
    row.enabled = payload.enabled
    if payload.tunnel_token is not None:
        row.tunnel_token_encrypted = encrypt_secret(payload.tunnel_token) if payload.tunnel_token else ""
    db.commit()
    db.refresh(row)
    return CloudflaredSettingsOut(
        enabled=row.enabled,
        token_configured=bool(row.tunnel_token_encrypted),
        connector_running=row.connector_running,
        last_error=row.last_error,
    )
