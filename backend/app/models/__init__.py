"""Zentrale Import-Stelle: stellt sicher, dass alle Modelle bei Base.metadata
registriert sind (wichtig für Alembic-Autogenerate und für zirkuläre
Relationship-Auflösung über String-Referenzen)."""

from app.models.org import Organization, OrgMembership, OrgRole, User  # noqa: F401
from app.models.site import Placement, Site  # noqa: F401
from app.models.device import (  # noqa: F401
    ConnectionMethod,
    ConnectivityMode,
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    DevicePort,
    DeviceSnapshot,
    DeviceStatus,
    DiscoveryEvent,
    PortClientObservation,
)
from app.models.network import Vlan, VlanAssignment, VlanTagMode, TopologyLink  # noqa: F401
from app.models.firmware import (  # noqa: F401
    FirmwareChannel,
    FirmwareVersion,
    RolloutDeviceStatus,
    RolloutJob,
    RolloutJobDevice,
    RolloutStatus,
    RolloutType,
)
from app.models.audit import AuditLog  # noqa: F401
from app.models.settings import CloudflaredSettings  # noqa: F401
from app.models.wifi import (  # noqa: F401
    ApMapPosition,
    ApRadioConfig,
    ApSsidAssignment,
    FloorPlan,
    SiteWifiSettings,
    WifiBand,
    WifiNetwork,
    WifiSecurityMode,
)
