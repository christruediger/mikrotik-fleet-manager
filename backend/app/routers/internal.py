"""Interne Service-zu-Service-Endpunkte — NICHT für den öffentlichen Zugriff
gedacht (kein JWT, sondern ein gemeinsamer Token im internen Docker-Netz).
Aktuell nur für den cloudflared-Sidecar (siehe deployment/cloudflared/).

Sicherheitshinweis: dieser Router liefert bei Erfolg den entschlüsselten
Cloudflare-Tunnel-Token aus — er darf niemals über eine öffentlich erreichbare
Route eingebunden werden. Im Compose-Stack ist `backend` nur im internen
Docker-Netz + auf dem LXC-Host erreichbar, nicht direkt vom Internet."""

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.schemas.settings import CloudflaredDesiredState, CloudflaredStatusReport
from app.security import decrypt_secret
from app.services.settings_service import get_or_create_cloudflared_settings

router = APIRouter(prefix="/api/internal", tags=["internal"])
settings = get_settings()


def _check_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if not x_internal_token or x_internal_token != settings.internal_api_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ungültiger interner Token")


@router.get("/cloudflared/desired-state", response_model=CloudflaredDesiredState, dependencies=[Depends(_check_internal_token)])
def cloudflared_desired_state(db: Session = Depends(get_db)):
    row = get_or_create_cloudflared_settings(db)
    token = decrypt_secret(row.tunnel_token_encrypted) if row.tunnel_token_encrypted else None
    return CloudflaredDesiredState(enabled=row.enabled and bool(token), tunnel_token=token)


@router.post("/cloudflared/status", dependencies=[Depends(_check_internal_token)])
def cloudflared_report_status(payload: CloudflaredStatusReport, db: Session = Depends(get_db)):
    row = get_or_create_cloudflared_settings(db)
    row.connector_running = payload.running
    row.last_error = payload.last_error
    db.commit()
    return {"ok": True}
