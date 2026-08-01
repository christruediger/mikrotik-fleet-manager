import logging

from celery import Celery
from celery.signals import worker_process_init

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery(
    "mfm",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "poll-devices-every-2-minutes": {
            "task": "app.tasks.poll_all_devices",
            "schedule": 120.0,
        },
        "discover-mndp-continuous": {
            "task": "app.tasks.run_mndp_discovery_cycle",
            "schedule": 30.0,
        },
        "sync-wireguard-peers": {
            "task": "app.tasks.sync_wireguard_peers",
            "schedule": 60.0,
        },
    },
)


@worker_process_init.connect
def _bring_up_wireguard_hub(**kwargs):  # noqa: ANN001
    """Stellt beim Start jedes Worker-Prozesses sicher, dass das wg0-Interface
    existiert — NUR im `worker`-Container relevant (network_mode: host +
    NET_ADMIN, siehe docker-compose.yml). Im API-Container (`backend`) läuft
    kein Celery-Worker, dieser Hook wird dort also nie ausgeführt."""
    if not settings.wg_enabled:
        return
    try:
        from app.services.wireguard_hub import ensure_hub_interface

        ensure_hub_interface()
    except Exception:  # noqa: BLE001
        logger.exception("WireGuard-Hub-Interface konnte beim Worker-Start nicht initialisiert werden")
