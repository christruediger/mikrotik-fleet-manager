import mimetypes
import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_org_id, require_role
from app.models.device import Device
from app.models.org import OrgRole
from app.models.site import Site
from app.models.wifi import (
    ApMapPosition,
    ApRadioConfig,
    ApSsidAssignment,
    FloorPlan,
    SiteWifiSettings,
    WifiBand,
    WifiNetwork,
    WifiSecurityMode,
)
from app.schemas.wifi import (
    ApMapPositionOut,
    ApMapPositionUpsert,
    ApRadioConfigOut,
    ApRadioConfigUpdate,
    ApSsidAssignmentOut,
    ChannelAssignmentOut,
    FloorPlanOut,
    SiteWifiSettingsOut,
    SiteWifiSettingsUpdate,
    WifiNetworkCreate,
    WifiNetworkOut,
    WifiNetworkUpdate,
)
from app.security import encrypt_secret
from app.services.audit import log_action
from app.services.wifi_service import plan_channels_for_site

router = APIRouter(prefix="/api/wifi", tags=["wifi"])
settings = get_settings()


def _network_out(n: WifiNetwork) -> WifiNetworkOut:
    return WifiNetworkOut(
        id=n.id,
        name=n.name,
        ssid=n.ssid,
        security_mode=n.security_mode.value,
        passphrase_configured=bool(n.passphrase_encrypted),
        vlan_id=n.vlan_id,
        band=n.band.value,
        hidden_ssid=n.hidden_ssid,
        client_isolation=n.client_isolation,
        enabled=n.enabled,
    )


def _get_device_or_404(db: Session, device_id: uuid.UUID, org_id: uuid.UUID) -> Device:
    device = db.get(Device, device_id)
    if not device or device.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gerät nicht gefunden")
    return device


def _get_site_or_404(db: Session, site_id: uuid.UUID, org_id: uuid.UUID) -> Site:
    site = db.get(Site, site_id)
    if not site or site.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Standort nicht gefunden")
    return site


# --- SSID-Vorlagen (WifiNetwork) -----------------------------------------------


@router.get("/networks", response_model=list[WifiNetworkOut])
def list_wifi_networks(org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    return [_network_out(n) for n in db.query(WifiNetwork).filter(WifiNetwork.organization_id == org_id).all()]


@router.post("/networks", response_model=WifiNetworkOut)
def create_wifi_network(
    payload: WifiNetworkCreate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    try:
        security_mode = WifiSecurityMode(payload.security_mode)
        band = WifiBand(payload.band)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiger security_mode oder band")

    network = WifiNetwork(
        organization_id=org_id,
        name=payload.name,
        ssid=payload.ssid,
        security_mode=security_mode,
        passphrase_encrypted=encrypt_secret(payload.passphrase) if payload.passphrase else "",
        vlan_id=payload.vlan_id,
        band=band,
        hidden_ssid=payload.hidden_ssid,
        client_isolation=payload.client_isolation,
        enabled=payload.enabled,
    )
    db.add(network)
    db.commit()
    db.refresh(network)
    log_action(db, org_id, user.id, "wifi_network.created", "wifi_network", str(network.id), {"ssid": network.ssid})
    return _network_out(network)


@router.patch("/networks/{network_id}", response_model=WifiNetworkOut)
def update_wifi_network(
    network_id: uuid.UUID,
    payload: WifiNetworkUpdate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    network = db.get(WifiNetwork, network_id)
    if not network or network.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WLAN-Netz nicht gefunden")

    data = payload.model_dump(exclude_unset=True)
    if "security_mode" in data:
        try:
            network.security_mode = WifiSecurityMode(data.pop("security_mode"))
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiger security_mode")
    if "band" in data:
        try:
            network.band = WifiBand(data.pop("band"))
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiges band")
    if "passphrase" in data:
        passphrase = data.pop("passphrase")
        if passphrase:
            network.passphrase_encrypted = encrypt_secret(passphrase)
    for key, value in data.items():
        setattr(network, key, value)

    db.commit()
    db.refresh(network)
    log_action(db, org_id, user.id, "wifi_network.updated", "wifi_network", str(network.id), {})
    return _network_out(network)


@router.delete("/networks/{network_id}")
def delete_wifi_network(
    network_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    network = db.get(WifiNetwork, network_id)
    if not network or network.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WLAN-Netz nicht gefunden")
    db.query(ApSsidAssignment).filter(ApSsidAssignment.wifi_network_id == network_id).delete()
    db.delete(network)
    db.commit()
    log_action(db, org_id, user.id, "wifi_network.deleted", "wifi_network", str(network_id), {})
    return {"ok": True}


# --- Radio-Konfiguration je Gerät ----------------------------------------------


@router.get("/devices/{device_id}/radios", response_model=list[ApRadioConfigOut])
def list_radios(device_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    _get_device_or_404(db, device_id, org_id)
    return db.query(ApRadioConfig).filter(ApRadioConfig.device_id == device_id).all()


@router.put("/devices/{device_id}/radios/{band}", response_model=ApRadioConfigOut)
def upsert_radio(
    device_id: uuid.UUID,
    band: str,
    payload: ApRadioConfigUpdate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_device_or_404(db, device_id, org_id)
    try:
        band_enum = WifiBand(band)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ungültiges Band")
    if band_enum == WifiBand.both:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Radio-Konfiguration muss 2ghz oder 5ghz sein, nicht 'both'")

    radio = (
        db.query(ApRadioConfig).filter(ApRadioConfig.device_id == device_id, ApRadioConfig.band == band_enum).first()
    )
    if not radio:
        radio = ApRadioConfig(device_id=device_id, band=band_enum)
        db.add(radio)

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(radio, key, value)

    db.commit()
    db.refresh(radio)
    return radio


# --- SSID-Zuweisungen je Gerät --------------------------------------------------


@router.get("/devices/{device_id}/ssid-assignments", response_model=list[ApSsidAssignmentOut])
def list_ssid_assignments(device_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    _get_device_or_404(db, device_id, org_id)
    rows = db.query(ApSsidAssignment).filter(ApSsidAssignment.device_id == device_id).all()
    return [
        ApSsidAssignmentOut(
            id=r.id, device_id=r.device_id, wifi_network_id=r.wifi_network_id,
            wifi_network_name=r.wifi_network.name, ssid=r.wifi_network.ssid,
        )
        for r in rows
    ]


@router.post("/devices/{device_id}/ssid-assignments", response_model=ApSsidAssignmentOut)
def assign_ssid(
    device_id: uuid.UUID,
    wifi_network_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_device_or_404(db, device_id, org_id)
    network = db.get(WifiNetwork, wifi_network_id)
    if not network or network.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WLAN-Netz nicht gefunden")

    existing = (
        db.query(ApSsidAssignment)
        .filter(ApSsidAssignment.device_id == device_id, ApSsidAssignment.wifi_network_id == wifi_network_id)
        .first()
    )
    if existing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "SSID ist diesem Gerät bereits zugewiesen")

    assignment = ApSsidAssignment(device_id=device_id, wifi_network_id=wifi_network_id)
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return ApSsidAssignmentOut(
        id=assignment.id, device_id=device_id, wifi_network_id=wifi_network_id,
        wifi_network_name=network.name, ssid=network.ssid,
    )


@router.delete("/devices/{device_id}/ssid-assignments/{assignment_id}")
def unassign_ssid(
    device_id: uuid.UUID,
    assignment_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_device_or_404(db, device_id, org_id)
    assignment = db.get(ApSsidAssignment, assignment_id)
    if not assignment or assignment.device_id != device_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zuweisung nicht gefunden")
    db.delete(assignment)
    db.commit()
    return {"ok": True}


# --- Konfiguration ausrollen ----------------------------------------------------


@router.post("/devices/{device_id}/push")
def push_wifi_config(
    device_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    device = _get_device_or_404(db, device_id, org_id)
    from app.tasks import push_wifi_config_task

    push_wifi_config_task.delay(str(device.id))
    log_action(db, org_id, user.id, "wifi.push_queued", "device", str(device.id), {})
    return {"ok": True, "status": "queued"}


# --- Grundriss + AP-Karte -------------------------------------------------------


@router.get("/sites/{site_id}/floor-plans", response_model=list[FloorPlanOut])
def list_floor_plans(site_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    _get_site_or_404(db, site_id, org_id)
    return db.query(FloorPlan).filter(FloorPlan.site_id == site_id).all()


@router.post("/sites/{site_id}/floor-plans", response_model=FloorPlanOut)
async def upload_floor_plan(
    site_id: uuid.UUID,
    name: str = Form("Grundriss"),
    width_px: int = Form(...),
    height_px: int = Form(...),
    file: UploadFile = File(...),
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_site_or_404(db, site_id, org_id)
    os.makedirs(settings.floorplan_storage_dir, exist_ok=True)

    ext = os.path.splitext(file.filename or "")[1].lower() or ".png"
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nur PNG/JPG/WEBP-Bilder unterstützt")

    plan = FloorPlan(site_id=site_id, name=name, image_path="", width_px=width_px, height_px=height_px)
    db.add(plan)
    db.flush()

    filename = f"{plan.id}{ext}"
    dest_path = os.path.join(settings.floorplan_storage_dir, filename)
    content = await file.read()
    with open(dest_path, "wb") as f:
        f.write(content)

    plan.image_path = filename
    db.commit()
    db.refresh(plan)
    log_action(db, org_id, user.id, "floor_plan.uploaded", "floor_plan", str(plan.id), {"site_id": str(site_id)})
    return plan


@router.get("/floor-plans/{floor_plan_id}/image")
def get_floor_plan_image(floor_plan_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    plan = db.get(FloorPlan, floor_plan_id)
    if not plan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grundriss nicht gefunden")
    site = db.get(Site, plan.site_id)
    if not site or site.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grundriss nicht gefunden")

    path = os.path.join(settings.floorplan_storage_dir, plan.image_path)
    if not os.path.isfile(path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bilddatei fehlt auf dem Server")
    content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        return Response(content=f.read(), media_type=content_type)


@router.delete("/floor-plans/{floor_plan_id}")
def delete_floor_plan(
    floor_plan_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    plan = db.get(FloorPlan, floor_plan_id)
    if not plan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grundriss nicht gefunden")
    site = db.get(Site, plan.site_id)
    if not site or site.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grundriss nicht gefunden")

    path = os.path.join(settings.floorplan_storage_dir, plan.image_path)
    if os.path.isfile(path):
        os.remove(path)
    db.query(ApMapPosition).filter(ApMapPosition.floor_plan_id == floor_plan_id).delete()
    db.delete(plan)
    db.commit()
    return {"ok": True}


@router.put("/devices/{device_id}/map-position", response_model=ApMapPositionOut)
def set_map_position(
    device_id: uuid.UUID,
    payload: ApMapPositionUpsert,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_device_or_404(db, device_id, org_id)
    plan = db.get(FloorPlan, payload.floor_plan_id)
    if not plan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grundriss nicht gefunden")
    site = db.get(Site, plan.site_id)
    if not site or site.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Grundriss nicht gefunden")

    position = db.query(ApMapPosition).filter(ApMapPosition.device_id == device_id).first()
    if not position:
        position = ApMapPosition(device_id=device_id, floor_plan_id=payload.floor_plan_id, x=payload.x, y=payload.y)
        db.add(position)
    else:
        position.floor_plan_id = payload.floor_plan_id
        position.x = payload.x
        position.y = payload.y

    db.commit()
    db.refresh(position)
    return position


@router.get("/sites/{site_id}/map-positions", response_model=list[ApMapPositionOut])
def list_map_positions(site_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    _get_site_or_404(db, site_id, org_id)
    floor_plan_ids = [fp.id for fp in db.query(FloorPlan).filter(FloorPlan.site_id == site_id)]
    if not floor_plan_ids:
        return []
    return db.query(ApMapPosition).filter(ApMapPosition.floor_plan_id.in_(floor_plan_ids)).all()


@router.delete("/devices/{device_id}/map-position")
def delete_map_position(
    device_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_device_or_404(db, device_id, org_id)
    db.query(ApMapPosition).filter(ApMapPosition.device_id == device_id).delete()
    db.commit()
    return {"ok": True}


# --- Standort-Einstellungen + Kanalplanung --------------------------------------


@router.get("/sites/{site_id}/settings", response_model=SiteWifiSettingsOut)
def get_site_wifi_settings(site_id: uuid.UUID, org_id: uuid.UUID = Depends(get_current_org_id), db: Session = Depends(get_db)):
    _get_site_or_404(db, site_id, org_id)
    row = db.query(SiteWifiSettings).filter(SiteWifiSettings.site_id == site_id).first()
    if not row:
        row = SiteWifiSettings(site_id=site_id)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.put("/sites/{site_id}/settings", response_model=SiteWifiSettingsOut)
def update_site_wifi_settings(
    site_id: uuid.UUID,
    payload: SiteWifiSettingsUpdate,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    _get_site_or_404(db, site_id, org_id)
    row = db.query(SiteWifiSettings).filter(SiteWifiSettings.site_id == site_id).first()
    if not row:
        row = SiteWifiSettings(site_id=site_id)
        db.add(row)

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)

    db.commit()
    db.refresh(row)
    return row


@router.post("/sites/{site_id}/plan-channels", response_model=list[ChannelAssignmentOut])
def trigger_channel_planning(
    site_id: uuid.UUID,
    org_id: uuid.UUID = Depends(get_current_org_id),
    user=Depends(require_role(OrgRole.org_admin, OrgRole.netadmin)),
    db: Session = Depends(get_db),
):
    """Berechnet und speichert neue Kanal-Zuweisungen (siehe wifi_service.py).
    Pusht NICHT automatisch aufs Gerät — dafür separat POST .../push aufrufen,
    damit der Admin die vorgeschlagenen Kanäle vorher sehen kann."""
    _get_site_or_404(db, site_id, org_id)
    assignments = plan_channels_for_site(db, site_id)
    log_action(db, org_id, user.id, "wifi.channels_planned", "site", str(site_id), {"count": len(assignments)})
    return [ChannelAssignmentOut(device_id=a.device_id, band=a.band, channel=a.channel) for a in assignments]
