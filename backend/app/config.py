from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core
    environment: str = "production"
    secret_key: str = "change-me-in-.env"  # used for JWT signing
    fernet_key: str = "change-me-32byte-urlsafe-base64-key="  # used to encrypt device credentials
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14

    # Database
    database_url: str = "postgresql+psycopg2://mfm:mfm@postgres:5432/mfm"

    # Redis / Celery
    redis_url: str = "redis://redis:6379/0"

    # Initial admin bootstrap
    initial_admin_email: str = "admin@example.com"
    initial_admin_password: str = "change-me"

    # MikroTik / networking
    mndp_listen_port: int = 5678
    mndp_enabled: bool = True
    firmware_download_base_url: str = "https://upgrade.mikrotik.com"
    firmware_cache_dir: str = "/data/firmware"
    floorplan_storage_dir: str = "/data/floorplans"

    # Rollout defaults
    default_canary_count: int = 2
    default_canary_wait_seconds: int = 600
    default_health_check_timeout_seconds: int = 300

    # WireGuard-Fernzugriffs-Hub (siehe app/services/wireguard_hub.py)
    wg_enabled: bool = True
    wg_interface: str = "wg0"
    wg_server_private_key: str = ""  # generieren mit: wg genkey
    wg_server_public_key: str = ""   # dazu passend: echo <privkey> | wg pubkey
    wg_listen_port: int = 51820
    wg_subnet_cidr: str = "10.77.0.0/16"  # Overlay-Netz für alle Fernzugriffs-Geräte
    wg_hub_address: str = "10.77.0.1"     # Adresse des Hubs selbst im Overlay-Netz
    wg_public_endpoint: str = ""          # z.B. "vpn.meinefirma.de:51820" — öffentlich erreichbar
    wg_persistent_keepalive: int = 25

    # Zero-Touch-Boot-Callback (Abschnitt 4/12): gemeinsamer Bootstrap-Token,
    # den Werksgeräte ohne vorheriges Staging beim ersten Boot mitschicken müssen.
    boot_bootstrap_token: str = "change-me-shared-bootstrap-token"

    # Interne Service-zu-Service-Authentifizierung (aktuell: cloudflared-Sidecar
    # ↔ Backend, siehe app/routers/internal.py). NICHT von außen erreichbar,
    # da der Endpunkt nur im internen Docker-Netz gebraucht wird.
    internal_api_token: str = "change-me-internal-token"


@lru_cache
def get_settings() -> Settings:
    return Settings()
