"""Kleine, synchrone Live-Operationen auf einem einzelnen Gerät, die direkt aus
einem API-Request heraus ausgeführt werden (schnell genug, um nicht über
Celery geplant werden zu müssen). Größere/riskante Operationen (Firmware,
Bulk-VLAN) laufen dagegen immer als Celery-Task, siehe app/tasks.py."""

from app.models.device import Device
from app.security import decrypt_secret
from app.services.routeros_client import DeviceCredentials, RouterOSClient


def _client_for(device: Device) -> RouterOSClient:
    creds = DeviceCredentials(
        host=device.management_ip,
        username=device.username,
        password=decrypt_secret(device.encrypted_password) if device.encrypted_password else "",
        port=device.port,
        use_ssl=device.connection_method == "api_ssl",
    )
    return RouterOSClient(creds)


def push_identity_to_device(device: Device, new_identity: str) -> None:
    """Schreibt den Gerätenamen direkt via RouterOS-API aufs Gerät (/system identity set)."""
    client = _client_for(device)
    client.set_identity(new_identity)
