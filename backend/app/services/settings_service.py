from sqlalchemy.orm import Session

from app.models.settings import CloudflaredSettings


def get_or_create_cloudflared_settings(db: Session) -> CloudflaredSettings:
    """Singleton-Zeile — bei Bedarf einmalig anlegen."""
    row = db.query(CloudflaredSettings).first()
    if not row:
        row = CloudflaredSettings()
        db.add(row)
        db.commit()
        db.refresh(row)
    return row
