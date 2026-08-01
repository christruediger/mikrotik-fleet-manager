from sqlalchemy import Boolean, Text

from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class CloudflaredSettings(Base, UUIDPKMixin, TimestampMixin):
    """Plattformweite Einstellung (Singleton, eine Zeile) für den optionalen
    Cloudflare-Tunnel-Zugriff — analog zur bestehenden Funktion im Mächtigen
    Monitoring. Wird vom cloudflared-Sidecar periodisch abgefragt (siehe
    app/routers/internal.py) und dort selbst gestartet/gestoppt/überwacht."""

    __tablename__ = "cloudflared_settings"

    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    tunnel_token_encrypted: Mapped[str] = mapped_column(Text, default="")

    # Vom Sidecar zurückgemeldeter Live-Status (siehe internal.py :: report_status)
    connector_running: Mapped[bool] = mapped_column(Boolean, default=False)
    last_error: Mapped[str] = mapped_column(Text, default="")
