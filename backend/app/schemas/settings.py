from pydantic import BaseModel


class CloudflaredSettingsOut(BaseModel):
    enabled: bool
    token_configured: bool
    connector_running: bool
    last_error: str


class CloudflaredSettingsUpdate(BaseModel):
    enabled: bool
    # None = bestehenden (verschlüsselten) Token unverändert lassen — so kann
    # man den Tunnel an/aus schalten, ohne den Token erneut einzugeben.
    tunnel_token: str | None = None


class CloudflaredDesiredState(BaseModel):
    """Antwort an den cloudflared-Sidecar: was soll gerade laufen."""

    enabled: bool
    tunnel_token: str | None
    tunnel_target: str = "http://frontend:80"


class CloudflaredStatusReport(BaseModel):
    running: bool
    last_error: str = ""
